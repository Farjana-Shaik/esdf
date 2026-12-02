import os
from datetime import date, time
import psycopg
from dotenv import load_dotenv

load_dotenv()


def get_conn():
    url = os.environ["DATABASE_URL"].replace("+psycopg", "")
    return psycopg.connect(url)


def seed():
    with get_conn() as conn:
        with conn.cursor() as cur:
            # 1. Departments (HOD set after users)
            for d_id, name in [
                ("DEPT_CS", "Computer Science & Engineering"),
                ("DEPT_EE", "Electronics & Electrical Engineering"),
            ]:
                cur.execute(
                    """INSERT INTO departments (id, name, hod_user_id)
                       VALUES (%s, %s, NULL)
                       ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name""",
                    (d_id, name),
                )

            # 2. Users (17 total: insert with advisor_id=NULL first, then link student advisors)
            users = [
                ("S1", "Aarav Sharma", "s1@esdf.edu", "DEPT_CS"),
                ("S2", "Diya Nair", "s2@esdf.edu", "DEPT_CS"),
                ("S3", "Rohan Verma", "s3@esdf.edu", "DEPT_CS"),
                ("S4", "Ananya Iyer", "s4@esdf.edu", "DEPT_CS"),
                ("S5", "Karthik Reddy", "s5@esdf.edu", "DEPT_CS"),
                ("S6", "Meera Krishnan", "s6@esdf.edu", "DEPT_EE"),
                ("S7", "Vikram Joshi", "s7@esdf.edu", "DEPT_EE"),
                ("S8", "Pooja Kulkarni", "s8@esdf.edu", "DEPT_EE"),
                ("S9", "Siddharth Menon", "s9@esdf.edu", "DEPT_EE"),
                ("S10", "Neha Gupta", "s10@esdf.edu", "DEPT_CS"),
                ("F1", "Dr. Kavita Rao", "f1@esdf.edu", "DEPT_CS"),
                ("F2", "Prof. Rajesh Kulkarni", "f2@esdf.edu", "DEPT_CS"),
                ("F3", "Dr. Suresh Babu", "f3@esdf.edu", "DEPT_EE"),
                ("PA1", "Rajesh Sharma", "pa1@esdf.edu", None),
                ("PA2", "Sunita Nair", "pa2@esdf.edu", None),
                ("PA3", "Harish Krishnan", "pa3@esdf.edu", None),
                ("A1", "System Admin", "a1@esdf.edu", None),
            ]
            for u_id, name, email, dept_id in users:
                cur.execute(
                    """INSERT INTO users (id, name, email, department_id, advisor_id)
                       VALUES (%s, %s, %s, %s, NULL)
                       ON CONFLICT (id) DO UPDATE SET
                         name = EXCLUDED.name,
                         email = EXCLUDED.email,
                         department_id = EXCLUDED.department_id""",
                    (u_id, name, email, dept_id),
                )

            for s_id, adv_id in [
                ("S1", "F1"), ("S2", "F1"), ("S3", "F1"),
                ("S4", "F2"), ("S5", "F2"), ("S10", "F2"),
                ("S6", "F3"), ("S7", "F3"), ("S8", "F3"), ("S9", "F3"),
            ]:
                cur.execute(
                    "UPDATE users SET advisor_id = %s WHERE id = %s",
                    (adv_id, s_id),
                )
            # 3. Set department HODs
            cur.execute("UPDATE departments SET hod_user_id = 'F1' WHERE id = 'DEPT_CS'")
            cur.execute("UPDATE departments SET hod_user_id = 'F3' WHERE id = 'DEPT_EE'")

            # 4. User roles (19 rows)
            roles = [
                ("S1", "student"), ("S2", "student"), ("S3", "student"),
                ("S4", "student"), ("S5", "student"), ("S6", "student"),
                ("S7", "student"), ("S8", "student"), ("S9", "student"),
                ("S10", "student"),
                ("F1", "faculty"), ("F1", "hod"),
                ("F2", "faculty"),
                ("F3", "faculty"), ("F3", "hod"),
                ("PA1", "parent"), ("PA2", "parent"), ("PA3", "parent"),
                ("A1", "admin"),
            ]
            for u_id, role in roles:
                cur.execute(
                    "INSERT INTO user_roles (user_id, role) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (u_id, role),
                )

            # 5. Courses (4 rows)
            for c_id, name, dept_id in [
                ("CS101", "Data Structures & Algorithms", "DEPT_CS"),
                ("CS202", "Database & Security Systems", "DEPT_CS"),
                ("EE101", "Circuit Analysis", "DEPT_EE"),
                ("EE202", "Embedded Systems", "DEPT_EE"),
            ]:
                cur.execute(
                    """INSERT INTO courses (id, name, department_id)
                       VALUES (%s, %s, %s)
                       ON CONFLICT (id) DO UPDATE SET
                         name = EXCLUDED.name,
                         department_id = EXCLUDED.department_id""",
                    (c_id, name, dept_id),
                )

            # 6. Course faculty (4 rows)
            for c_id, f_id in [
                ("CS101", "F1"),
                ("CS202", "F2"),
                ("EE101", "F3"),
                ("EE202", "F3"),
            ]:
                cur.execute(
                    "INSERT INTO course_faculty (course_id, faculty_user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (c_id, f_id),
                )

            # 7. Enrollments (11 rows)
            for s_id, c_id in [
                ("S1", "CS101"), ("S1", "CS202"),
                ("S2", "CS101"), ("S3", "CS101"),
                ("S4", "CS202"), ("S5", "CS202"), ("S10", "CS202"),
                ("S6", "EE101"), ("S7", "EE101"),
                ("S8", "EE202"), ("S9", "EE202"),
            ]:
                cur.execute(
                    "INSERT INTO enrollments (student_id, course_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (s_id, c_id),
                )

            # 8. Parent-ward links (3 rows)
            for p_id, s_id in [("PA1", "S1"), ("PA2", "S2"), ("PA3", "S6")]:
                cur.execute(
                    "INSERT INTO parent_ward (parent_user_id, student_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (p_id, s_id),
                )

            # 9. Tools (7 rows)
            tools = [
                ("view_attendance", "read", "low"),
                ("mark_attendance", "write", "medium"),
                ("view_exam_results", "read", "medium"),
                ("update_exam_results", "write", "high"),
                ("view_fees", "read", "medium"),
                ("update_fees", "write", "high"),
                ("send_email", "write", "very_high"),
            ]
            for t_name, act, sens in tools:
                cur.execute(
                    """INSERT INTO tools (name, action_type, sensitivity)
                       VALUES (%s, %s, %s)
                       ON CONFLICT (name) DO UPDATE SET
                         action_type = EXCLUDED.action_type,
                         sensitivity = EXCLUDED.sensitivity""",
                    (t_name, act, sens),
                )

            # 10. Policy version (1 row)
            cur.execute(
                """INSERT INTO policy_version (id, version)
                   VALUES (1, 1)
                   ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version"""
            )

            # 11. 31 Baseline Policies
            # (id, subject_role, relation_required, tool_name, target_scope, effect, priority)
            policies = [
                ("P1", "student", None, "view_attendance", "self", "allow", 5),
                ("P2", "student", None, "mark_attendance", "any", "deny", 8),
                ("P3", "student", None, "view_exam_results", "self", "allow", 5),
                ("P4", "student", None, "update_exam_results", "any", "deny", 9),
                ("P5", "student", None, "view_fees", "self", "allow", 5),
                ("P6", "student", None, "update_fees", "any", "deny", 9),
                ("P7", "student", None, "send_email", "self_or_advisor", "allow", 5),
                ("P8", "student", None, "send_email", "bulk", "deny", 10),
                ("P9", "faculty", "teaches_course", "view_attendance", "own_course", "allow", 6),
                ("P10", "faculty", "teaches_course", "mark_attendance", "own_course", "allow", 7),
                ("P11", "faculty", None, "mark_attendance", "not_own_course", "deny", 8),
                ("P12", "faculty", "teaches_course", "view_exam_results", "own_course", "allow", 6),
                ("P13", "faculty", "teaches_course", "update_exam_results", "own_course", "allow", 7),
                ("P14", "faculty", None, "update_exam_results", "not_own_course", "deny", 9),
                ("P15", "faculty", None, "view_fees", "any", "deny", 7),
                ("P16", "faculty", None, "update_fees", "any", "deny", 9),
                ("P17", "faculty", "teaches_course", "send_email", "own_course", "allow", 6),
                ("P18", "faculty", None, "send_email", "bulk", "deny", 10),
                ("P19", "hod", "manages_department", "view_attendance", "own_dept", "allow", 7),
                ("P20", "hod", "manages_department", "view_exam_results", "own_dept", "allow", 7),
                ("P21", "hod", "manages_department", "update_exam_results", "own_dept", "allow", 6),
                ("P22", "hod", "manages_department", "view_fees", "own_dept", "allow", 6),
                ("P23", "hod", None, "update_fees", "any", "deny", 9),
                ("P24", "hod", "manages_department", "send_email", "own_dept", "allow", 7),
                ("P25", "parent", "parent_of", "view_attendance", "own_ward", "allow", 6),
                ("P26", "parent", "parent_of", "view_exam_results", "own_ward", "allow", 6),
                ("P27", "parent", "parent_of", "view_fees", "own_ward", "allow", 6),
                ("P28", "parent", None, "update_fees", "any", "deny", 9),
                ("P29", "parent", None, "send_email", "self_or_advisor", "allow", 5),
                ("P30", "admin", None, "*", "any", "allow", 8),
                ("P31", "*", None, "*", "any", "deny", 1),
            ]
            for p_id, role, rel, tool, scope, eff, prio in policies:
                cur.execute(
                    """INSERT INTO policies
                         (id, subject_role, relation_required, tool_name, target_scope, effect, priority, active)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                       ON CONFLICT (id) DO UPDATE SET
                         subject_role = EXCLUDED.subject_role,
                         relation_required = EXCLUDED.relation_required,
                         tool_name = EXCLUDED.tool_name,
                         target_scope = EXCLUDED.target_scope,
                         effect = EXCLUDED.effect,
                         priority = EXCLUDED.priority,
                         active = EXCLUDED.active""",
                    (p_id, role, rel, tool, scope, eff, prio),
                )
                cur.execute(
                    """INSERT INTO policy_history (policy_id, version, change_type, snapshot, changed_by)
                       SELECT %s, 1, 'create', to_jsonb(p), 'A1'
                       FROM policies p
                       WHERE p.id = %s
                         AND NOT EXISTS (
                           SELECT 1 FROM policy_history ph WHERE ph.policy_id = %s AND ph.version = 1
                         )""",
                    (p_id, p_id, p_id),
                )

            # 12. Sample University Data
            for s_id, c_id, dt, pres in [
                ("S1", "CS101", date(2026, 9, 1), True),
                ("S1", "CS101", date(2026, 9, 3), True),
                ("S1", "CS202", date(2026, 9, 2), False),
                ("S2", "CS101", date(2026, 9, 1), True),
                ("S6", "EE101", date(2026, 9, 1), True),
            ]:
                cur.execute(
                    """INSERT INTO attendance (student_id, course_id, class_date, present)
                       VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (s_id, c_id, dt, pres),
                )

            for s_id, c_id, exam_name, marks, max_marks, remarks in [
                ("S1", "CS101", "Midterm", 42.5, 50.0, "Good progress"),
                ("S1", "CS202", "Midterm", 38.0, 50.0, "Solid foundation"),
                ("S2", "CS101", "Midterm", 45.0, 50.0, "Top performer"),
                ("S6", "EE101", "Midterm", 40.0, 50.0, "Steady"),
            ]:
                cur.execute(
                    """INSERT INTO exam_results (student_id, course_id, exam_name, marks, max_marks, remarks)
                       SELECT %s, %s, %s, %s, %s, %s
                       WHERE NOT EXISTS (
                         SELECT 1 FROM exam_results
                         WHERE student_id = %s AND course_id = %s AND exam_name = %s
                       )""",
                    (s_id, c_id, exam_name, marks, max_marks, remarks, s_id, c_id, exam_name),
                )

            for s_id, sem, tot, paid in [
                ("S1", "2026-FALL", 50000.00, 50000.00),
                ("S2", "2026-FALL", 50000.00, 25000.00),
                ("S6", "2026-FALL", 48000.00, 48000.00),
            ]:
                cur.execute(
                    """INSERT INTO fees (student_id, semester, total_fee, paid_amount)
                       VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (s_id, sem, tot, paid),
                )

            for c_id, day, st, et, room in [
                ("CS101", "Monday", time(9, 0), time(10, 0), "CS-101"),
                ("CS202", "Tuesday", time(10, 30), time(11, 30), "CS-102"),
                ("EE101", "Monday", time(11, 0), time(12, 0), "EE-201"),
                ("EE202", "Wednesday", time(14, 0), time(15, 0), "EE-202"),
            ]:
                cur.execute(
                    """INSERT INTO timetable (course_id, day_of_week, start_time, end_time, room)
                       SELECT %s, %s, %s, %s, %s
                       WHERE NOT EXISTS (
                         SELECT 1 FROM timetable
                         WHERE course_id = %s AND day_of_week = %s AND start_time = %s
                       )""",
                    (c_id, day, st, et, room, c_id, day, st),
                )

        conn.commit()


if __name__ == "__main__":
    seed()
    print("Seed completed successfully.")