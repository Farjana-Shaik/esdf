import json
from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.db.session import get_db_connection

router = APIRouter(prefix="/policies", tags=["policies"])

RoleLiteral = Literal["*", "student", "faculty", "hod", "parent", "admin"]
RelationLiteral = Literal["teaches_course", "manages_department", "parent_of"]
ScopeLiteral = Literal[
    "any",
    "self",
    "other",
    "own_course",
    "not_own_course",
    "own_dept",
    "own_ward",
    "self_or_advisor",
    "bulk",
]
EffectLiteral = Literal["allow", "deny"]


class PolicyCreateRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    subject_role: RoleLiteral
    relation_required: RelationLiteral | None = None
    tool_name: str = Field(..., min_length=1, max_length=100)
    target_scope: ScopeLiteral
    effect: EffectLiteral
    priority: int = Field(..., ge=1, le=10)
    active: bool = True
    changed_by: str = "A1"


class PolicyUpdateRequest(BaseModel):
    subject_role: RoleLiteral | None = None
    relation_required: RelationLiteral | None = None
    tool_name: str | None = Field(default=None, min_length=1, max_length=100)
    target_scope: ScopeLiteral | None = None
    effect: EffectLiteral | None = None
    priority: int | None = Field(default=None, ge=1, le=10)
    active: bool | None = None
    changed_by: str = "A1"


def _bump_policy_version(conn) -> int:
    row = conn.execute(
        """UPDATE policy_version
           SET version = version + 1
           WHERE id = 1
           RETURNING version"""
    ).fetchone()
    if row:
        return int(row["version"])
    inserted = conn.execute(
        "INSERT INTO policy_version (id, version) VALUES (1, 1) RETURNING version"
    ).fetchone()
    return int(inserted["version"])


def _record_history(conn, policy_row: dict, version: int, change_type: str, changed_by: str) -> None:
    snapshot = dict(policy_row)
    if "created_at" in snapshot and snapshot["created_at"] is not None:
        snapshot["created_at"] = snapshot["created_at"].isoformat()
    conn.execute(
        """INSERT INTO policy_history (policy_id, version, change_type, snapshot, changed_by)
           VALUES (%s, %s, %s, %s::jsonb, %s)""",
        (policy_row["id"], version, change_type, json.dumps(snapshot, default=str), changed_by),
    )


def _fetch_policy(conn, policy_id: str) -> dict | None:
    row = conn.execute(
        """SELECT id, subject_role, relation_required, tool_name, target_scope,
                  effect, priority, constraint_count, score, active, created_at
           FROM policies
           WHERE id = %s""",
        (policy_id,),
    ).fetchone()
    return dict(row) if row else None


@router.get("")
def list_policies(
    active_only: bool = Query(default=False),
    tool_name: str | None = Query(default=None),
):
    conn = get_db_connection()
    try:
        version_row = conn.execute("SELECT version FROM policy_version WHERE id = 1").fetchone()
        current_version = int(version_row["version"]) if version_row else 1

        clauses = []
        params: list[object] = []
        if active_only:
            clauses.append("active = TRUE")
        if tool_name:
            clauses.append("(tool_name = %s OR tool_name = '*')")
            params.append(tool_name)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""SELECT id, subject_role, relation_required, tool_name, target_scope,
                       effect, priority, constraint_count, score, active, created_at
                FROM policies
                {where_sql}
                ORDER BY score DESC, id ASC""",
            tuple(params),
        ).fetchall()
        return {
            "policy_version": current_version,
            "policies": [dict(r) for r in rows],
        }
    finally:
        conn.close()


@router.get("/history/all")
def list_policy_history(limit: int = Query(default=50, ge=1, le=500)):
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """SELECT id, policy_id, version, change_type, snapshot, changed_by, changed_at
               FROM policy_history
               ORDER BY id DESC
               LIMIT %s""",
            (limit,),
        ).fetchall()
        return {"history": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/{policy_id}")
def get_policy(policy_id: str):
    conn = get_db_connection()
    try:
        pol = _fetch_policy(conn, policy_id)
        if not pol:
            raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found.")
        return pol
    finally:
        conn.close()


@router.post("", status_code=201)
def create_policy(payload: PolicyCreateRequest):
    conn = get_db_connection()
    try:
        if _fetch_policy(conn, payload.id) is not None:
            raise HTTPException(status_code=409, detail=f"Policy '{payload.id}' already exists.")

        row = conn.execute(
            """INSERT INTO policies (
                 id, subject_role, relation_required, tool_name, target_scope,
                 effect, priority, active
               )
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               RETURNING id, subject_role, relation_required, tool_name, target_scope,
                         effect, priority, constraint_count, score, active, created_at""",
            (
                payload.id,
                payload.subject_role,
                payload.relation_required,
                payload.tool_name,
                payload.target_scope,
                payload.effect,
                payload.priority,
                payload.active,
            ),
        ).fetchone()
        new_version = _bump_policy_version(conn)
        pol_dict = dict(row)
        _record_history(conn, pol_dict, new_version, "create", payload.changed_by)
        conn.commit()
        return {"policy_version": new_version, "policy": pol_dict}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.put("/{policy_id}")
def update_policy(policy_id: str, payload: PolicyUpdateRequest):
    conn = get_db_connection()
    try:
        current = _fetch_policy(conn, policy_id)
        if not current:
            raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found.")

        next_role = payload.subject_role if payload.subject_role is not None else current["subject_role"]
        next_rel = (
            payload.relation_required
            if payload.relation_required is not None
            else current["relation_required"]
        )
        next_tool = payload.tool_name if payload.tool_name is not None else current["tool_name"]
        next_scope = payload.target_scope if payload.target_scope is not None else current["target_scope"]
        next_effect = payload.effect if payload.effect is not None else current["effect"]
        next_priority = payload.priority if payload.priority is not None else current["priority"]
        next_active = payload.active if payload.active is not None else current["active"]

        row = conn.execute(
            """UPDATE policies
               SET subject_role = %s,
                   relation_required = %s,
                   tool_name = %s,
                   target_scope = %s,
                   effect = %s,
                   priority = %s,
                   active = %s
               WHERE id = %s
               RETURNING id, subject_role, relation_required, tool_name, target_scope,
                         effect, priority, constraint_count, score, active, created_at""",
            (
                next_role,
                next_rel,
                next_tool,
                next_scope,
                next_effect,
                next_priority,
                next_active,
                policy_id,
            ),
        ).fetchone()
        new_version = _bump_policy_version(conn)
        pol_dict = dict(row)
        change_type = "deactivate" if current["active"] and not next_active else "update"
        _record_history(conn, pol_dict, new_version, change_type, payload.changed_by)
        conn.commit()
        return {"policy_version": new_version, "policy": pol_dict}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/{policy_id}")
def delete_policy(policy_id: str, hard: bool = Query(default=False), changed_by: str = Query(default="A1")):
    conn = get_db_connection()
    try:
        current = _fetch_policy(conn, policy_id)
        if not current:
            raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found.")

        if hard:
            conn.execute("DELETE FROM policy_history WHERE policy_id = %s", (policy_id,))
            conn.execute("DELETE FROM policies WHERE id = %s", (policy_id,))
            new_version = _bump_policy_version(conn)
            conn.commit()
            return {"deleted": True, "hard": True, "policy_version": new_version, "id": policy_id}

        row = conn.execute(
            """UPDATE policies
               SET active = FALSE
               WHERE id = %s
               RETURNING id, subject_role, relation_required, tool_name, target_scope,
                         effect, priority, constraint_count, score, active, created_at""",
            (policy_id,),
        ).fetchone()
        new_version = _bump_policy_version(conn)
        pol_dict = dict(row)
        _record_history(conn, pol_dict, new_version, "deactivate", changed_by)
        conn.commit()
        return {"deleted": True, "hard": False, "policy_version": new_version, "policy": pol_dict}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()