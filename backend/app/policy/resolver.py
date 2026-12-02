from typing import Any


def resolve_conflict(matched_policies: list[dict[str, Any]]) -> dict[str, Any]:
    if not matched_policies:
        return {
            "winner_policy": None,
            "scores": {},
            "gap": None,
            "close_call": False,
            "verdict": "DENY",
            "reason_code": "NO_MATCH",
        }

    scores = {p["id"]: int(p["score"]) for p in matched_policies}

    if len(matched_policies) == 1:
        only = matched_policies[0]
        return {
            "winner_policy": only["id"],
            "scores": scores,
            "gap": None,
            "close_call": False,
            "verdict": "ALLOW" if only["effect"] == "allow" else "DENY",
            "reason_code": "SINGLE_POLICY",
        }

    ranked = sorted(
        matched_policies,
        key=lambda p: (int(p["score"]), int(p["priority"]), 1 if p["effect"] == "deny" else 0),
        reverse=True,
    )
    top = ranked[0]
    second = ranked[1]
    gap = int(top["score"]) - int(second["score"])
    close_call = gap <= 5

    tied_top = [p for p in ranked if int(p["score"]) == int(top["score"])]
    tied_effects = {p["effect"] for p in tied_top}

    if len(tied_top) > 1 and "deny" in tied_effects and "allow" in tied_effects:
        deny_winner = next(p for p in tied_top if p["effect"] == "deny")
        return {
            "winner_policy": deny_winner["id"],
            "scores": scores,
            "gap": gap,
            "close_call": close_call,
            "verdict": "DENY",
            "reason_code": "TIE_DENY_WINS",
        }

    return {
        "winner_policy": top["id"],
        "scores": scores,
        "gap": gap,
        "close_call": close_call,
        "verdict": "ALLOW" if top["effect"] == "allow" else "DENY",
        "reason_code": "CONFLICT_RESOLVED",
    }