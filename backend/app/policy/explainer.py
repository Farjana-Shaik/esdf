import json
import os
import urllib.request
import urllib.error
from typing import Any


def _call_ollama(prompt: str) -> str | None:
    base_url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("response") or "").strip()
            return text or None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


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
    reason = resolution["reason_code"]
    winner = resolution.get("winner_policy")
    scores = resolution.get("scores") or {}
    gap = resolution.get("gap")
    close_call = resolution.get("close_call", False)

    target_str = target_id or "none"
    if verdict == "ALLOW":
        user_exp = (
            f"Access allowed for '{tool}' on target '{target_str}' "
            f"(matched policy {winner} under policy v{policy_version})."
        )
    else:
        if reason == "NO_MATCH":
            user_exp = (
                f"Access denied for '{tool}' on target '{target_str}' "
                f"because no active policy matched your request (policy v{policy_version})."
            )
        elif reason == "TIE_DENY_WINS":
            user_exp = (
                f"Access denied for '{tool}' on target '{target_str}' "
                f"due to a policy tie where denial takes precedence ({winner}, policy v{policy_version})."
            )
        else:
            user_exp = (
                f"Access denied for '{tool}' on target '{target_str}' "
                f"by policy {winner} (reason: {reason}, policy v{policy_version})."
            )

    matched_ids = [p["id"] for p in matched_policies]
    admin_exp = (
        f"Requester={requester_id} roles={roles} tool={tool} target={target_str} | "
        f"v{policy_version} | matched={matched_ids} | scores={scores} | "
        f"winner={winner} | gap={gap} | close_call={close_call} | "
        f"verdict={verdict} ({reason})."
    )

    if use_llm:
        prompt = (
            f"Summarize this policy decision in 1 short plain sentence for a user: "
            f"verdict={verdict}, tool={tool}, target={target_str}, winner={winner}, reason={reason}."
        )
        llm_text = _call_ollama(prompt)
        if llm_text:
            user_exp = llm_text

    return {
        "user_explanation": user_exp,
        "admin_explanation": admin_exp,
    }