from datetime import date
from typing import Any


def execute_tool(
    conn,
    requester_id: str,
    tool: str,
    target_id: str | None,
    params: dict[str, Any] | None,
    verdict: str,
    decision_id: int | None = None,
) -> dict[str, Any]:
    params = params or {}

    if verdict != "ALLOW":
        user_exists = conn.execute(
            "SELECT 1 FROM users WHERE id = %s",
            (requester_id,),
        ).fetchone()
        if not user_exists:
            return {
                "outcome": "ERROR",
                "result": None,
                "error": f"Unknown requester_id '{requester_id}'; failing closed with DENY.",
            }
        return {
            "outcome": "BLOCKED",
            "result": None,
            "error": f"Execution blocked because policy verdict is {verdict}.",
        }

    tool_row = conn.execute(
        "SELECT name, action_type, sensitivity FROM tools WHERE name = %s",
        (tool,),
    ).fetchone()
    if not tool_row:
        return {
            "outcome": "ERROR",
            "result": None,
            "error": f"Unknown tool '{tool}'.",
        }

    try:
        if tool == "view_attendance":
            course_id = params.get("course_id")
            if course_id:
                rows = conn.execute(
                    """SELECT id, student_id, course_id, class_date, present
                       FROM attendance
                       WHERE student_id = %s AND course_id = %s
                       ORDER BY class_date""",
                    (target_id, course_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT id, student_id, course_id, class_date, present
                       FROM attendance
                       WHERE student_id = %s
                       ORDER BY class_date""",
                    (target_id,),
                ).fetchall()
            return {"outcome": "EXECUTED", "result": [dict(r) for r in rows], "error": None}

        if tool == "mark_attendance":
            course_id = params.get("course_id")
            class_date = params.get("class_date") or date.today().isoformat()
            present = bool(params.get("present", True))
            if not target_id or not course_id:
                return {
                    "outcome": "ERROR",
                    "result": None,
                    "error": "mark_attendance requires target_id (student_id) and params.course_id.",
                }
            row = conn.execute(
                """INSERT INTO attendance (student_id, course_id, class_date, present)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (student_id, course_id, class_date)
                   DO UPDATE SET present = EXCLUDED.present
                   RETURNING id, student_id, course_id, class_date, present""",
                (target_id, course_id, class_date, present),
            ).fetchone()
            return {"outcome": "EXECUTED", "result": dict(row), "error": None}

        if tool == "view_exam_results":
            course_id = params.get("course_id")
            if course_id:
                rows = conn.execute(
                    """SELECT id, student_id, course_id, exam_name, marks, max_marks, remarks
                       FROM exam_results
                       WHERE student_id = %s AND course_id = %s""",
                    (target_id, course_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT id, student_id, course_id, exam_name, marks, max_marks, remarks
                       FROM exam_results
                       WHERE student_id = %s""",
                    (target_id,),
                ).fetchall()
            return {"outcome": "EXECUTED", "result": [dict(r) for r in rows], "error": None}

        if tool == "update_exam_results":
            course_id = params.get("course_id")
            exam_name = params.get("exam_name")
            marks = params.get("marks")
            max_marks = params.get("max_marks", 50.0)
            remarks = params.get("remarks")
            if not target_id or not course_id or not exam_name or marks is None:
                return {
                    "outcome": "ERROR",
                    "result": None,
                    "error": "update_exam_results requires target_id, course_id, exam_name, and marks.",
                }
            existing = conn.execute(
                """SELECT id FROM exam_results
                   WHERE student_id = %s AND course_id = %s AND exam_name = %s""",
                (target_id, course_id, exam_name),
            ).fetchone()
            if existing:
                row = conn.execute(
                    """UPDATE exam_results
                       SET marks = %s, max_marks = %s, remarks = COALESCE(%s, remarks)
                       WHERE id = %s
                       RETURNING id, student_id, course_id, exam_name, marks, max_marks, remarks""",
                    (marks, max_marks, remarks, existing["id"]),
                ).fetchone()
            else:
                row = conn.execute(
                    """INSERT INTO exam_results (student_id, course_id, exam_name, marks, max_marks, remarks)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       RETURNING id, student_id, course_id, exam_name, marks, max_marks, remarks""",
                    (target_id, course_id, exam_name, marks, max_marks, remarks),
                ).fetchone()
            return {"outcome": "EXECUTED", "result": dict(row), "error": None}

        if tool == "view_fees":
            rows = conn.execute(
                """SELECT id, student_id, semester, total_fee, paid_amount
                   FROM fees
                   WHERE student_id = %s""",
                (target_id,),
            ).fetchall()
            return {"outcome": "EXECUTED", "result": [dict(r) for r in rows], "error": None}

        if tool == "update_fees":
            semester = params.get("semester")
            paid_amount = params.get("paid_amount")
            total_fee = params.get("total_fee")
            if not target_id or not semester or paid_amount is None:
                return {
                    "outcome": "ERROR",
                    "result": None,
                    "error": "update_fees requires target_id, semester, and paid_amount.",
                }
            existing = conn.execute(
                "SELECT id, total_fee FROM fees WHERE student_id = %s AND semester = %s",
                (target_id, semester),
            ).fetchone()
            if existing:
                new_total = total_fee if total_fee is not None else existing["total_fee"]
                row = conn.execute(
                    """UPDATE fees
                       SET paid_amount = %s, total_fee = %s
                       WHERE id = %s
                       RETURNING id, student_id, semester, total_fee, paid_amount""",
                    (paid_amount, new_total, existing["id"]),
                ).fetchone()
            else:
                if total_fee is None:
                    return {
                        "outcome": "ERROR",
                        "result": None,
                        "error": "total_fee is required when creating a new fee record.",
                    }
                row = conn.execute(
                    """INSERT INTO fees (student_id, semester, total_fee, paid_amount)
                       VALUES (%s, %s, %s, %s)
                       RETURNING id, student_id, semester, total_fee, paid_amount""",
                    (target_id, semester, total_fee, paid_amount),
                ).fetchone()
            return {"outcome": "EXECUTED", "result": dict(row), "error": None}

        if tool == "send_email":
            recipient_scope = params.get("recipient_scope", "self")
            recipient_ref = str(params.get("recipient_ref") or target_id or requester_id)
            subject = str(params.get("subject") or "ESDF Notification")
            body = str(params.get("body") or "")
            row = conn.execute(
                """INSERT INTO sent_emails
                     (sender_id, recipient_scope, recipient_ref, subject, body, decision_id)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, sender_id, recipient_scope, recipient_ref, subject, sent_at, decision_id""",
                (requester_id, recipient_scope, recipient_ref, subject, body, decision_id),
            ).fetchone()
            return {"outcome": "EXECUTED", "result": dict(row), "error": None}

        return {
            "outcome": "ERROR",
            "result": None,
            "error": f"Tool '{tool}' has no execution handler.",
        }
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        return {
            "outcome": "ERROR",
            "result": None,
            "error": str(exc),
        }
