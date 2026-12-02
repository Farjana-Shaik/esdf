import hashlib
import json
from typing import Any


GENESIS_HASH = "0" * 64


def canonical_entry_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def compute_entry_hash(prev_hash: str, entry_json: str) -> str:
    data = f"{prev_hash}:{entry_json}".encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def record_decision_and_audit(
    conn,
    requester_id: str,
    roles: list[str],
    tool: str,
    target_id: str | None,
    params: dict[str, Any] | None,
    matched_policies: list[dict[str, Any]],
    resolution: dict[str, Any],
    explanations: dict[str, str],
    execution: dict[str, Any],
    policy_version: int,
    latency_ms: float | None = None,
) -> dict[str, Any]:
    params = params or {}
    matched_ids = [p["id"] for p in matched_policies]
    outcome = execution["outcome"]

    user_row = conn.execute(
        "SELECT 1 FROM users WHERE id = %s",
        (requester_id,),
    ).fetchone()

    decision_id = None
    if user_row:
        decision_row = conn.execute(
            """INSERT INTO decisions (
                 requester_id, roles, tool, target_id, params,
                 matched_policies, winner_policy, scores, gap, close_call,
                 verdict, reason_code, user_explanation, admin_explanation,
                 outcome, policy_version, latency_ms, audit_seq
               )
               VALUES (
                 %s, %s::jsonb, %s, %s, %s::jsonb,
                 %s::jsonb, %s, %s::jsonb, %s, %s,
                 %s, %s, %s, %s,
                 %s, %s, %s, NULL
               )
               RETURNING id, created_at""",
            (
                requester_id,
                json.dumps(roles),
                tool,
                target_id,
                json.dumps(params, default=str),
                json.dumps(matched_ids),
                resolution.get("winner_policy"),
                json.dumps(resolution.get("scores") or {}),
                resolution.get("gap"),
                bool(resolution.get("close_call", False)),
                resolution["verdict"],
                resolution["reason_code"],
                explanations["user_explanation"],
                explanations["admin_explanation"],
                outcome,
                policy_version,
                latency_ms,
            ),
        ).fetchone()
        decision_id = decision_row["id"]

        if tool == "send_email" and outcome == "EXECUTED" and isinstance(execution.get("result"), dict):
            email_id = execution["result"].get("id")
            if email_id is not None:
                conn.execute(
                    "UPDATE sent_emails SET decision_id = %s WHERE id = %s",
                    (decision_id, email_id),
                )

    last_audit = conn.execute(
        "SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    prev_hash = last_audit["hash"].strip() if last_audit and last_audit["hash"] else GENESIS_HASH

    payload = {
        "decision_id": decision_id,
        "requester_id": requester_id,
        "roles": roles,
        "tool": tool,
        "target_id": target_id,
        "verdict": resolution["verdict"],
        "reason_code": resolution["reason_code"],
        "winner_policy": resolution.get("winner_policy"),
        "matched_policies": matched_ids,
        "outcome": outcome,
        "policy_version": policy_version,
    }
    entry_json = canonical_entry_json(payload)
    entry_hash = compute_entry_hash(prev_hash, entry_json)

    audit_row = conn.execute(
        """INSERT INTO audit_log (entry_json, prev_hash, hash)
           VALUES (%s, %s, %s)
           RETURNING seq, prev_hash, hash""",
        (entry_json, prev_hash, entry_hash),
    ).fetchone()

    audit_seq = audit_row["seq"]
    if decision_id is not None:
        conn.execute(
            "UPDATE decisions SET audit_seq = %s WHERE id = %s",
            (audit_seq, decision_id),
        )

    return {
        "decision_id": decision_id,
        "audit_seq": audit_seq,
        "prev_hash": prev_hash,
        "hash": entry_hash,
        "outcome": outcome,
    }

def verify_audit_chain(conn) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT seq, entry_json, prev_hash, hash FROM audit_log ORDER BY seq ASC"
    ).fetchall()
    expected_prev = GENESIS_HASH
    for idx, r in enumerate(rows):
        actual_prev = (r["prev_hash"] or "").strip()
        actual_hash = (r["hash"] or "").strip()
        if actual_prev != expected_prev:
            return {
                "valid": False,
                "checked": len(rows),
                "broken_seq": r["seq"],
                "reason": "prev_hash mismatch",
            }
        recomputed = compute_entry_hash(actual_prev, r["entry_json"])
        if recomputed != actual_hash:
            return {
                "valid": False,
                "checked": len(rows),
                "broken_seq": r["seq"],
                "reason": "hash mismatch (tampered entry_json or hash)",
            }
        expected_prev = actual_hash

    return {
        "valid": True,
        "checked": len(rows),
        "broken_seq": None,
        "reason": None,
    }