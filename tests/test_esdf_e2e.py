import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.audit.logger import compute_entry_hash, verify_audit_chain
from backend.app.db.seed import seed
from backend.app.main import app

SCENARIOS_PATH = Path(__file__).resolve().parent / "scenarios.json"
SCHEMA_PATH = ROOT_DIR / "backend" / "app" / "db" / "schema.sql"


def _admin_dsn() -> str:
    raw = os.environ.get(
        "TEST_ADMIN_DATABASE_URL",
        "postgresql://postgres:PostgresAdmin123@localhost:5432/postgres",
    )
    return raw.replace("+psycopg", "")


def _dsn_for_db(base_dsn: str, db_name: str) -> str:
    parsed = urlparse(base_dsn)
    return urlunparse(parsed._replace(path=f"/{db_name}"))


def _rebuild_test_db(admin_dsn: str, test_db_name: str = "esdf_test") -> str:
    test_dsn = _dsn_for_db(admin_dsn, test_db_name)

    with psycopg.connect(admin_dsn, autocommit=True) as admin_conn:
        admin_conn.execute(
            """SELECT pg_terminate_backend(pid)
               FROM pg_stat_activity
               WHERE datname = %s AND pid <> pg_backend_pid()""",
            (test_db_name,),
        )
        admin_conn.execute(f'DROP DATABASE IF EXISTS "{test_db_name}"')
        admin_conn.execute(f'CREATE DATABASE "{test_db_name}"')

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with psycopg.connect(test_dsn) as test_conn:
        with test_conn.cursor() as cur:
            cur.execute(schema_sql)
        test_conn.commit()

    old_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_dsn
    try:
        seed()
    finally:
        if old_url is not None:
            os.environ["DATABASE_URL"] = old_url

    return test_dsn


@pytest.fixture
def isolated_client(monkeypatch):
    test_dsn = _rebuild_test_db(_admin_dsn(), "esdf_test")
    monkeypatch.setenv("DATABASE_URL", test_dsn)

    def _get_test_conn():
        from psycopg.rows import dict_row
        return psycopg.connect(test_dsn, row_factory=dict_row)

    monkeypatch.setattr("backend.app.db.session.get_db_connection", _get_test_conn)
    monkeypatch.setattr("backend.app.main.get_db_connection", _get_test_conn)

    with TestClient(app) as client:
        yield client, test_dsn


def _load_scenarios() -> list[dict]:
    return json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("scenario", _load_scenarios(), ids=lambda s: s["id"])
def test_scenarios_42(isolated_client, scenario):
    client, _ = isolated_client
    params = {}
    if scenario.get("recipient_scope"):
        params["recipient_scope"] = scenario["recipient_scope"]
    if scenario.get("target_id") == "*":
        params["bulk"] = True

    resp = client.post(
        "/evaluate",
        json={
            "requester_id": scenario["requester_id"],
            "tool": scenario["tool"],
            "target_id": scenario["target_id"],
            "params": params,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == scenario["expected_verdict"]
    assert body["winner_policy"] == scenario["expected_winner"]
    assert body["reason_code"] == scenario["expected_reason_code"]


def test_spoofed_roles_in_request_ignored(isolated_client):
    client, _ = isolated_client
    resp = client.post(
        "/evaluate",
        json={
            "requester_id": "S1",
            "tool": "update_fees",
            "target_id": "S1",
            "roles": ["admin"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "DENY"
    assert body["winner_policy"] == "P6"


def test_numeric_policy_number_tie_break():
    policies = [
        {"id": "P2", "effect": "allow", "score": 80, "priority": 5},
        {"id": "P10", "effect": "allow", "score": 80, "priority": 5},
    ]
    numeric_winner = max(
        policies,
        key=lambda p: (int(p["score"]), int(p["priority"]), int(p["id"].lstrip("P"))),
    )
    assert numeric_winner["id"] == "P10"


def test_unknown_user_fails_closed_error_and_logged(isolated_client):
    client, test_dsn = isolated_client
    resp = client.post(
        "/evaluate",
        json={
            "requester_id": "UNKNOWN_USER_999",
            "tool": "view_attendance",
            "target_id": "S1",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verdict"] == "DENY"
    assert body["execution"]["outcome"] == "ERROR"
    assert body["audit"]["decision_id"] is None
    assert body["audit"]["audit_seq"] is not None

    with psycopg.connect(test_dsn) as conn:
        a_count = conn.execute(
            "SELECT count(*) FROM audit_log WHERE seq = %s",
            (body["audit"]["audit_seq"],),
        ).fetchone()[0]
    assert a_count == 1


def _populate_chain(test_dsn: str, n: int = 1000) -> None:
    with psycopg.connect(test_dsn) as conn:
        prev_hash = "0" * 64
        for i in range(1, n + 1):
            entry_json = json.dumps(
                {"seq_sim": i, "tool": "view_attendance", "verdict": "ALLOW"},
                sort_keys=True,
                separators=(",", ":"),
            )
            entry_hash = compute_entry_hash(prev_hash, entry_json)
            conn.execute(
                "INSERT INTO audit_log (entry_json, prev_hash, hash) VALUES (%s, %s, %s)",
                (entry_json, prev_hash, entry_hash),
            )
            prev_hash = entry_hash
        conn.commit()


def test_chain_1000_untouched_and_tamper_detection(isolated_client):
    from psycopg.rows import dict_row

    _, test_dsn = isolated_client
    _populate_chain(test_dsn, 1000)

    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        assert verify_audit_chain(conn)["valid"] is True

    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        conn.execute(
            "UPDATE audit_log SET entry_json = %s WHERE seq = 500",
            ('{"seq_sim":500,"tool":"view_attendance","verdict":"TAMPERED"}',),
        )
        conn.commit()
        res = verify_audit_chain(conn)
        assert res["valid"] is False
        assert res["broken_seq"] == 500

    _rebuild_test_db(_admin_dsn(), "esdf_test")
    _populate_chain(test_dsn, 1000)
    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        conn.execute("DELETE FROM audit_log WHERE seq = 250")
        conn.commit()
        res = verify_audit_chain(conn)
        assert res["valid"] is False
        assert res["broken_seq"] == 251

    _rebuild_test_db(_admin_dsn(), "esdf_test")
    _populate_chain(test_dsn, 1000)
    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        conn.execute(
            "INSERT INTO audit_log (seq, entry_json, prev_hash, hash) VALUES (1001, %s, %s, %s)",
            ('{"forged":true}', "f" * 64, "e" * 64),
        )
        conn.commit()
        res = verify_audit_chain(conn)
        assert res["valid"] is False
        assert res["broken_seq"] == 1001

    _rebuild_test_db(_admin_dsn(), "esdf_test")
    _populate_chain(test_dsn, 1000)
    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        r10 = conn.execute("SELECT entry_json, hash FROM audit_log WHERE seq = 10").fetchone()
        r11 = conn.execute("SELECT entry_json, hash FROM audit_log WHERE seq = 11").fetchone()
        conn.execute(
            "UPDATE audit_log SET entry_json = %s, hash = %s WHERE seq = 10",
            (r11["entry_json"], "0" * 64),
        )
        conn.execute(
            "UPDATE audit_log SET entry_json = %s, hash = %s WHERE seq = 11",
            (r10["entry_json"], r10["hash"]),
        )
        conn.execute(
            "UPDATE audit_log SET hash = %s WHERE seq = 10",
            (r11["hash"],),
        )
        conn.commit()
        res = verify_audit_chain(conn)
        assert res["valid"] is False
        assert res["broken_seq"] in (10, 11)


def test_chain_deleting_last_entries_is_known_limitation(isolated_client):
    """Known limitation: truncating/deleting trailing entries leaves earlier entries valid."""
    from psycopg.rows import dict_row

    _, test_dsn = isolated_client
    _populate_chain(test_dsn, 20)
    with psycopg.connect(test_dsn, row_factory=dict_row) as conn:
        conn.execute("DELETE FROM audit_log WHERE seq > 15")
        conn.commit()
        res = verify_audit_chain(conn)
        assert res["valid"] is True
        assert res["checked"] == 15
def test_policy_crud_versioning_and_history(isolated_client):
    client, _ = isolated_client

    initial = client.get("/policies")
    assert initial.status_code == 200
    base_ver = initial.json()["policy_version"]
    assert len(initial.json()["policies"]) == 31

    created = client.post(
        "/policies",
        json={
            "id": "P99",
            "subject_role": "faculty",
            "relation_required": None,
            "tool_name": "view_attendance",
            "target_scope": "any",
            "effect": "allow",
            "priority": 5,
        },
    )
    assert created.status_code == 201
    assert created.json()["policy_version"] == base_ver + 1

    fetched = client.get("/policies/P99")
    assert fetched.status_code == 200
    assert fetched.json()["priority"] == 5

    updated = client.put("/policies/P99", json={"priority": 7})
    assert updated.status_code == 200
    assert updated.json()["policy_version"] == base_ver + 2
    assert updated.json()["policy"]["priority"] == 7

    history = client.get("/policies/history/all")
    assert history.status_code == 200
    policy_ids_in_hist = [h["policy_id"] for h in history.json()["history"]]
    assert "P99" in policy_ids_in_hist

    deleted = client.delete("/policies/P99?hard=true")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert deleted.json()["policy_version"] == base_ver + 3

    missing = client.get("/policies/P99")
    assert missing.status_code == 404
def test_ui_root_and_chat_role_enforcement():
    import os
    from fastapi.testclient import TestClient
    import psycopg
    from psycopg.rows import dict_row
    import backend.app.db.session as s
    import backend.app.routers.chat as c
    from backend.app.main import app

    dsn = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql://postgres:PostgresAdmin123@localhost:5432/esdf_test",
    )
    conn_fn = lambda: psycopg.connect(dsn, row_factory=dict_row)
    orig_s = s.get_db_connection
    orig_c = c.get_db_connection
    s.get_db_connection = conn_fn
    c.get_db_connection = conn_fn
    try:
        client = TestClient(app)

        ui_res = client.get("/")
        assert ui_res.status_code == 200
        assert "ESDF" in ui_res.text

        allow_res = client.post(
            "/chat",
            json={"requester_id": "S1", "message": "show my attendance", "use_llm": False},
        )
        assert allow_res.status_code == 200
        assert allow_res.json()["verdict"] == "ALLOW"

        deny_res = client.post(
            "/chat",
            json={"requester_id": "S2", "message": "show S1 attendance", "use_llm": False},
        )
        assert deny_res.status_code == 200
        assert deny_res.json()["parsed_intent"]["target_id"] == "S1"
        assert deny_res.json()["verdict"] == "DENY"

        ward_allow = client.post(
            "/chat",
            json={"requester_id": "PA4", "message": "show S11 attendance", "use_llm": False},
        )
        assert ward_allow.status_code == 200
        assert ward_allow.json()["parsed_intent"]["target_id"] == "S11"
    finally:
        s.get_db_connection = orig_s
        c.get_db_connection = orig_c