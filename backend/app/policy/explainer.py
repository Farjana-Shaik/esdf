import json
import os
import urllib.error
import urllib.request
from typing import Any


TOOL_LABELS = {
    "get_timetable": "view the timetable",
    "view_timetable": "view the timetable",
    "get_attendance": "view attendance records",
    "view_attendance": "view attendance records",
    "get_exam_results": "view exam results",
    "view_exam_results": "view exam results",
    "get_fee_status": "view fee status",
    "view_fees": "view fee details",
    "send_email": "send an email",
    "update_student_record": "update a student record",
    "update_fee_payment": "update a fee payment",
}

SCOPE_LABELS = {
    "self": "your own record",
    "own_ward": "your linked ward",
    "own_course": "a student in your course",
    "not_own_course": "a student outside your course",
    "own_dept": "a student in your department",
    "other": "another user's record",
    "bulk": "a bulk/class-wide recipient list",
    "any": "the requested target",
}


def _call_ollama(prompt: str, timeout: float = 2.0) -> str | None:
    base_url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("response") or "").strip().strip('"')
            return text or None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def _build_dynamic_user_explanation(
    requester_id: str,
    roles: list[str],
    tool: str,
    target_id: str | None,
    matched_policies: list[dict[str, Any]],
    resolution: dict[str, Any],
    policy_version: int,
) -> str:
    verdict = resolution["verdict"]
    reason_code = resolution["reason_code"]
    winner = resolution.get("winner_policy")

    role_text = ", ".join(roles) if roles else "user"
    action_text = TOOL_LABELS.get(tool, tool.replace("_", " "))
    target_text = target_id if target_id else "the target"

    winner_policy = next((p for p in matched_policies if p.get("id") == winner), None)
    scope = (winner_policy or {}).get("target_scope", "any")

    if verdict == "ALLOW":
        if scope == "own_ward":
            return (
                f"Allowed under Policy {winner} (v{policy_version}): As a {role_text} ({requester_id}), "
                f"you can {action_text} for {target_text} because {target_text} is linked as your ward."
            )
        if scope == "own_course":
            return (
                f"Allowed under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
                f"you can {action_text} for {target_text} within a course you teach."
            )
        if scope == "own_dept":
            return (
                f"Allowed under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
                f"you can {action_text} for {target_text} within your department."
            )
        if scope == "self":
            return (
                f"Allowed under Policy {winner} (v{policy_version}): As a {role_text} ({requester_id}), "
                f"you can {action_text} for your own account ({target_text})."
            )
        return (
            f"Allowed under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
            f"your request to {action_text} for {target_text} meets policy requirements."
        )

    if reason_code == "NO_MATCH":
        return (
            f"Denied (Policy v{policy_version}): No active rule allows {role_text} ({requester_id}) "
            f"to {action_text} for {target_text}."
        )
    if reason_code == "TIE_DENY_WINS":
        return (
            f"Denied under Policy {winner} (v{policy_version}): Conflicting rules tied for {role_text} "
            f"({requester_id}) attempting to {action_text} for {target_text}, so access defaults to deny."
        )
    if scope == "own_ward":
        return (
            f"Denied under Policy {winner} (v{policy_version}): As a {role_text} ({requester_id}), "
            f"you may only {action_text} for your own linked ward, and {target_text} is not mapped to you."
        )
    if scope == "own_course":
        return (
            f"Denied under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
            f"you do not have course-level permission to {action_text} for {target_text}."
        )
    if scope == "own_dept":
        return (
            f"Denied under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
            f"{target_text} is outside your permitted department scope to {action_text}."
        )
    if scope == "other":
        return (
            f"Denied under Policy {winner} (v{policy_version}): As a {role_text} ({requester_id}), "
            f"you cannot {action_text} for another student ({target_text})."
        )
    if winner:
        return (
            f"Denied under Policy {winner} (v{policy_version}): As {role_text} ({requester_id}), "
            f"you are not permitted to {action_text} for {target_text}."
        )
    return (
        f"Denied (Policy v{policy_version}): As {role_text} ({requester_id}), "
        f"you are not permitted to {action_text} for {target_text}."
    )


def generate_explanations(
    requester_id: str,
    roles: list[str],
    tool: str,
    target_id: str | None,
    matched_policies: list[dict[str, Any]],
    resolution: dict[str, Any],
    policy_version: int,
    use_llm: bool = False,
) -> dict[str, str]:
    verdict = resolution["verdict"]
    winner = resolution.get("winner_policy")
    matched_ids = [p["id"] for p in matched_policies]
    target_str = target_id or "none"

    user_exp = _build_dynamic_user_explanation(
        requester_id=requester_id,
        roles=roles,
        tool=tool,
        target_id=target_id,
        matched_policies=matched_policies,
        resolution=resolution,
        policy_version=policy_version,
    )

    admin_exp = (
        f"Verdict {verdict} for {requester_id} ({', '.join(roles) or 'no-role'}) "
        f"on {tool} -> {target_str} | Winning policy: {winner or 'none'} | "
        f"Matched: {', '.join(matched_ids) or 'none'} | Policy v{policy_version}."
    )

    auto_llm = os.environ.get("AUTO_LLM_EXPLAIN", "").lower() in {"1", "true", "yes"}
    if use_llm or auto_llm:
        prompt = (
            "Rewrite this access-control decision into one clear, polite, human-readable sentence "
            "for a university user. Keep the exact policy ID, verdict, user ID, and target ID accurate; "
            "do not use code syntax or invent extra rules.\n"
            f"Facts: {user_exp}"
        )
        llm_text = _call_ollama(prompt)
        if llm_text and len(llm_text) < 280:
            user_exp = llm_text

    return {
        "user_explanation": user_exp,
        "admin_explanation": admin_exp,
    }