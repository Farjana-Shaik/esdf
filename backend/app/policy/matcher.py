from typing import Any


def _get_user_roles(conn, user_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT role FROM user_roles WHERE user_id = %s",
        (user_id,),
    ).fetchall()
    return [r["role"] for r in rows]


def _get_user(conn, user_id: str) -> dict[str, Any] | None:
    return conn.execute(
        "SELECT id, name, email, department_id, advisor_id FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()


def _teaches_target(conn, requester_id: str, target_id: str | None) -> bool:
    if not target_id:
        return False
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1
             FROM course_faculty cf
             JOIN enrollments e ON e.course_id = cf.course_id
             WHERE cf.faculty_user_id = %s AND e.student_id = %s
           ) AS ok""",
        (requester_id, target_id),
    ).fetchone()
    return bool(row and row["ok"])


def _hod_of_target(conn, requester_id: str, target_id: str | None) -> bool:
    if not target_id:
        return False
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1
             FROM departments d
             JOIN users u ON u.department_id = d.id
             WHERE d.hod_user_id = %s AND u.id = %s
           ) AS ok""",
        (requester_id, target_id),
    ).fetchone()
    return bool(row and row["ok"])


def _parent_of_target(conn, requester_id: str, target_id: str | None) -> bool:
    if not target_id:
        return False
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1
             FROM parent_ward
             WHERE parent_user_id = %s AND student_id = %s
           ) AS ok""",
        (requester_id, target_id),
    ).fetchone()
    return bool(row and row["ok"])


def _teaches_course(conn, requester_id: str, course_id: str | None) -> bool:
    if not course_id:
        return False
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1
             FROM course_faculty
             WHERE faculty_user_id = %s AND course_id = %s
           ) AS ok""",
        (requester_id, course_id),
    ).fetchone()
    return bool(row and row["ok"])


def _manages_department(conn, requester_id: str, dept_id: str | None) -> bool:
    if not dept_id:
        return False
    row = conn.execute(
        """SELECT EXISTS (
             SELECT 1
             FROM departments
             WHERE hod_user_id = %s AND id = %s
           ) AS ok""",
        (requester_id, dept_id),
    ).fetchone()
    return bool(row and row["ok"])


def _relation_satisfied(
    conn,
    relation_required: str | None,
    requester_id: str,
    target_id: str | None,
    params: dict[str, Any],
) -> bool:
    if relation_required is None:
        return True
    course_id = params.get("course_id")
    dept_id = params.get("department_id")

    if relation_required == "teaches_course":
        if course_id:
            return _teaches_course(conn, requester_id, str(course_id))
        return _teaches_target(conn, requester_id, target_id)

    if relation_required == "manages_department":
        if dept_id:
            return _manages_department(conn, requester_id, str(dept_id))
        if _hod_of_target(conn, requester_id, target_id):
            return True
        if target_id:
            target_user = _get_user(conn, target_id)
            if target_user and target_user["department_id"]:
                return _manages_department(conn, requester_id, target_user["department_id"])
        return False

    if relation_required == "parent_of":
        return _parent_of_target(conn, requester_id, target_id)

    return False


def _scope_matches(
    conn,
    target_scope: str,
    requester: dict[str, Any],
    roles: list[str],
    target_id: str | None,
    params: dict[str, Any],
) -> bool:
    requester_id = requester["id"]

    if target_scope == "any":
        return True
    if target_scope == "self":
        return target_id is not None and target_id == requester_id
    if target_scope == "other":
        return target_id is not None and target_id != requester_id
    if target_scope == "own_course":
        course_id = params.get("course_id")
        if course_id:
            return _teaches_course(conn, requester_id, str(course_id))
        return _teaches_target(conn, requester_id, target_id)
    if target_scope == "not_own_course":
        course_id = params.get("course_id")
        if course_id:
            return not _teaches_course(conn, requester_id, str(course_id))
        if target_id and _teaches_target(conn, requester_id, target_id):
            return False
        return target_id is not None or course_id is not None
    if target_scope == "own_dept":
        dept_id = params.get("department_id")
        if dept_id:
            return _manages_department(conn, requester_id, str(dept_id))
        if _hod_of_target(conn, requester_id, target_id):
            return True
        if target_id:
            target_user = _get_user(conn, target_id)
            if target_user and target_user["department_id"]:
                return _manages_department(conn, requester_id, target_user["department_id"])
        return False
    if target_scope == "own_ward":
        return _parent_of_target(conn, requester_id, target_id)
    if target_scope == "self_or_advisor":
        if target_id == requester_id:
            return True
        if target_id:
            target_user = _get_user(conn, target_id)
            if target_user and target_user["advisor_id"] == requester_id:
                return True
        advisor_id = requester.get("advisor_id")
        if advisor_id and target_id == advisor_id:
            return True
        return False
    if target_scope == "bulk":
        return bool(params.get("bulk") is True or target_id == "*")

    return False


def match_policies(
    conn,
    requester_id: str,
    tool: str,
    target_id: str | None = None,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    params = params or {}
    requester = _get_user(conn, requester_id)
    roles = _get_user_roles(conn, requester_id)
    version_row = conn.execute("SELECT version FROM policy_version WHERE id = 1").fetchone()
    policy_version = version_row["version"] if version_row else 1

    if not requester:
        return {
            "policy_version": policy_version,
            "roles": roles,
            "matched_policies": [],
        }

    candidates = conn.execute(
        """SELECT id, subject_role, relation_required, tool_name, target_scope,
                  effect, priority, constraint_count, score
           FROM policies
           WHERE active = TRUE
             AND (tool_name = %s OR tool_name = '*')
             AND (subject_role = '*' OR subject_role = ANY(%s))
           ORDER BY score DESC, id ASC""",
        (tool, roles),
    ).fetchall()

    matched = []
    for pol in candidates:
        if not _relation_satisfied(conn, pol["relation_required"], requester_id, target_id, params):
            continue
        if not _scope_matches(conn, pol["target_scope"], requester, roles, target_id, params):
            continue
        matched.append(dict(pol))

    return {
        "policy_version": policy_version,
        "roles": roles,
        "matched_policies": matched,
    }