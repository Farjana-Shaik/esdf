from pathlib import Path
import time
from typing import Any
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.app.db.session import get_db_connection
from backend.app.policy.matcher import match_policies
from backend.app.policy.resolver import resolve_conflict
from backend.app.policy.explainer import generate_explanations
from backend.app.tools.executor import execute_tool
from backend.app.audit.logger import record_decision_and_audit, verify_audit_chain
from backend.app.routers.policies import router as policies_router
from backend.app.routers.chat import router as chat_router

app = FastAPI(title="ESDF Policy & Audit API")
app.include_router(policies_router)
app.include_router(chat_router)


@app.get("/", include_in_schema=False)
def serve_ui():
    return FileResponse(Path("frontend/index.html"))
class EvaluateRequest(BaseModel):
    requester_id: str
    tool: str
    target_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    use_llm: bool = False


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/evaluate")
def evaluate(req: EvaluateRequest):
    start = time.perf_counter()
    conn = get_db_connection()
    try:
        m = match_policies(conn, req.requester_id, req.tool, req.target_id, req.params)
        r = resolve_conflict(m["matched_policies"])
        exp = generate_explanations(
            requester_id=req.requester_id,
            roles=m["roles"],
            tool=req.tool,
            target_id=req.target_id,
            matched_policies=m["matched_policies"],
            resolution=r,
            policy_version=m["policy_version"],
            use_llm=req.use_llm,
        )
        ex = execute_tool(
            conn=conn,
            requester_id=req.requester_id,
            tool=req.tool,
            target_id=req.target_id,
            params=req.params,
            verdict=r["verdict"],
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logged = record_decision_and_audit(
            conn=conn,
            requester_id=req.requester_id,
            roles=m["roles"],
            tool=req.tool,
            target_id=req.target_id,
            params=req.params,
            matched_policies=m["matched_policies"],
            resolution=r,
            explanations=exp,
            execution=ex,
            policy_version=m["policy_version"],
            latency_ms=latency_ms,
        )
        conn.commit()
        return {
            "verdict": r["verdict"],
            "reason_code": r["reason_code"],
            "winner_policy": r["winner_policy"],
            "matched_policies": [p["id"] for p in m["matched_policies"]],
            "scores": r["scores"],
            "gap": r["gap"],
            "close_call": r["close_call"],
            "user_explanation": exp["user_explanation"],
            "admin_explanation": exp["admin_explanation"],
            "execution": ex,
            "audit": logged,
            "latency_ms": latency_ms,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/audit/verify")
def audit_verify():
    conn = get_db_connection()
    try:
        return verify_audit_chain(conn)
    finally:
        conn.close()


@app.get("/decisions")
def list_decisions(limit: int = 20):
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """SELECT id, created_at, requester_id, tool, target_id,
                      winner_policy, verdict, reason_code, outcome,
                      policy_version, latency_ms, audit_seq
               FROM decisions
               ORDER BY id DESC
               LIMIT %s""",
            (limit,),
        ).fetchall()
        return {"decisions": [dict(r) for r in rows]}
    finally:
        conn.close()