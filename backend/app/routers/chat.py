import json
import re
import time
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.app.audit.logger import record_decision_and_audit
from backend.app.db.session import get_db_connection
from backend.app.policy.explainer import _call_ollama, generate_explanations
from backend.app.policy.matcher import match_policies
from backend.app.policy.resolver import resolve_conflict
from backend.app.tools.executor import execute_tool

router = APIRouter(prefix="/chat", tags=["chat"])

KNOWN_TOOLS = (
    "view_attendance",
    "mark_attendance",
    "view_exam_results",
    "update_exam_results",
    "view_fees",
    "update_fees",
    "send_email",
)


class ChatRequest(BaseModel):
    requester_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1, max_length=2000)
    target_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    use_llm: bool = False


def _extract_target_id(message: str, requester_id: str, fallback: str | None) -> str | None:
    if fallback:
        return fallback
    lower = message.lower()
    if re.search(r"\b(my|mine|myself|own)\b", lower):
        return requester_id
    id_match = re.search(r"\b((?:PA|[SFPHA])\d{1,4})\b", message)
    if id_match:
        return id_match.group(1)
    match = re.search(r"\b(?:for|of|student|user|ward|target)\s+([A-Za-z0-9_-]{1,24})\b", message)
    if match:
        candidate = match.group(1)
        if candidate.lower() not in {"the", "a", "an", "all", "this", "that", "my"}:
            return candidate
    return requester_id

def _extract_course_id(message: str) -> str | None:
    match = re.search(r"\b(?:course|class|subject)\s+([A-Za-z0-9_-]{2,20})\b", message, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    code_match = re.search(r"\b([A-Z]{2,5}\d{2,4})\b", message)
    return code_match.group(1).upper() if code_match else None


def _parse_intent_rules(message: str, requester_id: str, target_id: str | None, base_params: dict[str, Any]) -> tuple[str, str | None, dict[str, Any]]:
    lower = message.lower()
    params = dict(base_params)
    resolved_target = _extract_target_id(message, requester_id, target_id)

    course_id = params.get("course_id") or _extract_course_id(message)
    if course_id and "course_id" not in params:
        params["course_id"] = course_id

    if any(w in lower for w in ("email", "mail", "notify", "send message")):
        params.setdefault("subject", "ESDF Notification")
        params.setdefault("body", message)
        return "send_email", resolved_target, params

    if "fee" in lower or "tuition" in lower or "payment" in lower or "paid" in lower:
        if any(w in lower for w in ("update", "set", "pay", "record", "change")):
            sem_match = re.search(r"\b(sem(?:ester)?[_\s-]?\d+|20\d{2}-[12])\b", message, re.IGNORECASE)
            amt_match = re.search(r"\b(\d+(?:\.\d+)?)\b", message)
            if sem_match and "semester" not in params:
                params["semester"] = sem_match.group(1)
            if amt_match and "paid_amount" not in params:
                params["paid_amount"] = float(amt_match.group(1))
            return "update_fees", resolved_target, params
        return "view_fees", resolved_target, params

    if any(w in lower for w in ("exam", "result", "marks", "grade", "score")):
        if any(w in lower for w in ("update", "set", "change", "enter", "record", "award")):
            marks_match = re.search(r"\b(?:marks?|score|to)\s+(\d+(?:\.\d+)?)\b", message, re.IGNORECASE)
            if marks_match and "marks" not in params:
                params["marks"] = float(marks_match.group(1))
            exam_match = re.search(r"\b(midterm|final|quiz|assignment|lab|internal)\b", message, re.IGNORECASE)
            if exam_match and "exam_name" not in params:
                params["exam_name"] = exam_match.group(1).lower()
            return "update_exam_results", resolved_target, params
        return "view_exam_results", resolved_target, params

    if "attendance" in lower or "present" in lower or "absent" in lower:
        if any(w in lower for w in ("mark", "record", "set", "log")):
            if "present" not in params:
                params["present"] = "absent" not in lower
            date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", message)
            if date_match and "class_date" not in params:
                params["class_date"] = date_match.group(1)
            return "mark_attendance", resolved_target, params
        return "view_attendance", resolved_target, params

    return "view_attendance", resolved_target, params


def _refine_with_ollama(
    message: str,
    default_tool: str,
    default_target: str | None,
    default_params: dict[str, Any],
) -> tuple[str, str | None, dict[str, Any]]:
    prompt = (
        "Extract JSON only with keys 'tool', 'target_id', and 'params' for an academic assistant.\n"
        f"Allowed tools: {', '.join(KNOWN_TOOLS)}.\n"
        f"Message: {message}\n"
        f"Fallback: {json.dumps({'tool': default_tool, 'target_id': default_target, 'params': default_params})}"
    )
    raw = _call_ollama(prompt)
    if not raw:
        return default_tool, default_target, default_params
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return default_tool, default_target, default_params
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        return default_tool, default_target, default_params

    tool = parsed.get("tool")
    if tool not in KNOWN_TOOLS:
        tool = default_tool
    target_id = parsed.get("target_id") if parsed.get("target_id") is not None else default_target
    extra_params = parsed.get("params") if isinstance(parsed.get("params"), dict) else {}
    merged_params = {**default_params, **extra_params}
    return str(tool), str(target_id) if target_id is not None else None, merged_params


@router.post("")
def chat(req: ChatRequest):
    start = time.perf_counter()
    tool, target_id, params = _parse_intent_rules(
        req.message,
        requester_id=req.requester_id,
        target_id=req.target_id,
        base_params=req.params,
    )
    if req.use_llm:
        tool, target_id, params = _refine_with_ollama(req.message, tool, target_id, params)

    conn = get_db_connection()
    try:
        m = match_policies(conn, req.requester_id, tool, target_id, params)
        r = resolve_conflict(m["matched_policies"])
        exp = generate_explanations(
            requester_id=req.requester_id,
            roles=m["roles"],
            tool=tool,
            target_id=target_id,
            matched_policies=m["matched_policies"],
            resolution=r,
            policy_version=m["policy_version"],
            use_llm=req.use_llm,
        )
        ex = execute_tool(
            conn=conn,
            requester_id=req.requester_id,
            tool=tool,
            target_id=target_id,
            params=params,
            verdict=r["verdict"],
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logged = record_decision_and_audit(
            conn=conn,
            requester_id=req.requester_id,
            roles=m["roles"],
            tool=tool,
            target_id=target_id,
            params=params,
            matched_policies=m["matched_policies"],
            resolution=r,
            explanations=exp,
            execution=ex,
            policy_version=m["policy_version"],
            latency_ms=latency_ms,
        )
        conn.commit()
        return {
            "reply": exp["user_explanation"],
            "parsed_intent": {
                "tool": tool,
                "target_id": target_id,
                "params": params,
            },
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