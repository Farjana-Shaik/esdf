import os
from datetime import date, timedelta
import psycopg
from dotenv import load_dotenv

load_dotenv()


def get_conn(db_url: str | None = None):
    url = (db_url or os.environ["DATABASE_URL"]).replace("+psycopg", "")
    return psycopg.connect(url)


def run_expansion(conn):
    with conn.cursor() as cur:
        # 1. Extra Departments
        departments = [
            ("DEPT_IT", "Information Technology"),
            ("DEPT_ME", "Mechanical Engineering"),
        ]
        for dept_id, name in departments:
            cur.execute(
                """INSERT INTO departments (id, name, hod_user_id)
                   VALUES (%s, %s, NULL)
                   ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name""",
                (dept_id, name),
            )

        # 2. Additional Actors (Students, Faculty, Parents, Admin)
        extra_users = [
            ("S11", "Aditya Verma", "s11@esdf.edu", "DEPT_IT", None),
            ("S12", "Sneha Patel", "s12@esdf.edu", "DEPT_IT", None),
            ("S13", "Arjun Nair", "s13@esdf.edu", "DEPT_ME", None),
            ("S14", "Kavya Menon", "s14@esdf.edu", "DEPT_ME", None),
            ("F4", "Dr. Deepika Joshi", "f4@esdf.edu", "DEPT_IT", None),
            ("F5", "Prof. Manoj Kulkarni", "f5@esdf.edu", "DEPT_ME", None),
            ("PA4", "Suresh Patel", "pa4@esdf.edu", None, None),
            ("PA5", "Anitha Nair", "pa5@esdf.edu", None, None),
            ("A2", "Security Auditor", "a2@esdf.edu", None, None),
        ]
        for u_id, name, email, dept_id, adv_id in extra_users:
            cur.execute(
                """INSERT INTO users (id, name, email, department_id, advisor_id)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET
                     name = EXCLUDED.name,
                     email = EXCLUDED.email,
                     department_id = EXCLUDED.department_id""",
                (u_id, name, email, dept_id, adv_id),
            )

        # Link advisors for new students
        for s_id, adv_id in [
            ("S11", "F4"),
            ("S12", "F4"),
            ("S13", "F5"),
            ("S14", "F5"),
        ]:
            cur.execute(
                "UPDATE users SET advisor_id = %s WHERE id = %s",
                (adv_id, s_id),
            )

        # 3. Assign HODs to Departments (including newly added departments)
        hod_mappings = [
            ("DEPT_CS", "F1"),
            ("DEPT_EE", "F3"),
            ("DEPT_IT", "F4"),
            ("DEPT_ME", "F5"),
        ]
        for dept_id, hod_id in hod_mappings:
            cur.execute(
                "UPDATE departments SET hod_user_id = %s WHERE id = %s",
                (hod_id, dept_id),
            )

        # 4. User Roles
        extra_roles = [
            ("S11", "student"),
            ("S12", "student"),
            ("S13", "student"),
            ("S14", "student"),
            ("F4", "faculty"),
            ("F4", "hod"),
            ("F5", "faculty"),
            ("F5", "hod"),
            ("PA4", "parent"),
            ("PA5", "parent"),
            ("A2", "admin"),
        ]
        for user_id, role in extra_roles:
            cur.execute(
                """INSERT INTO user_roles (user_id, role)
                   VALUES (%s, %s)
                   ON CONFLICT (user_id, role) DO NOTHING""",
                (user_id, role),
            )

        # 5. Courses (including extra CS/EE + IT/ME courses)
        courses = [
            ("CS102", "Data Structures & Algorithms", "DEPT_CS"),
            ("CS201", "Database Management Systems", "DEPT_CS"),
            ("EE102", "Digital Logic Design", "DEPT_EE"),
            ("IT101", "Web & Cloud Systems", "DEPT_IT"),
            ("IT102", "Network Security Fundamentals", "DEPT_IT"),
            ("ME101", "Thermodynamics & CAD", "DEPT_ME"),
            ("ME102", "Industrial Robotics", "DEPT_ME"),
        ]
        for course_id, name, dept_id in courses:
            cur.execute(
                """INSERT INTO courses (id, name, department_id)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET
                     name = EXCLUDED.name,
                     department_id = EXCLUDED.department_id""",
                (course_id, name, dept_id),
            )

        # 6. Faculty-to-Subject (Course) Mappings
        course_faculty = [
            ("CS102", "F1"),
            ("CS201", "F2"),
            ("EE102", "F3"),
            ("IT101", "F4"),
            ("IT102", "F4"),
            ("ME101", "F5"),
            ("ME102", "F5"),
        ]
        for course_id, faculty_id in course_faculty:
            cur.execute(
                """INSERT INTO course_faculty (course_id, faculty_user_id)
                   VALUES (%s, %s)
                   ON CONFLICT (course_id, faculty_user_id) DO NOTHING""",
                (course_id, faculty_id),
            )

        # 7. Parent-to-Ward Mappings
        parent_wards = [
            ("PA1", "S1"),
            ("PA2", "S2"),
            ("PA3", "S6"),
            ("PA4", "S11"),
            ("PA4", "S12"),
            ("PA5", "S13"),
            ("PA5", "S14"),
        ]
        for parent_id, student_id in parent_wards:
            cur.execute(
                """INSERT INTO parent_ward (parent_user_id, student_id)
                   VALUES (%s, %s)
                   ON CONFLICT (parent_user_id, student_id) DO NOTHING""",
                (parent_id, student_id),
            )

        # 8. Student Enrollments
        enrollments = [
            ("S1", "CS102"),
            ("S1", "CS201"),
            ("S2", "CS102"),
            ("S3", "CS201"),
            ("S4", "CS201"),
            ("S5", "CS102"),
            ("S6", "EE102"),
            ("S7", "EE102"),
            ("S8", "EE102"),
            ("S9", "EE102"),
            ("S10", "CS102"),
            ("S11", "IT101"),
            ("S11", "IT102"),
            ("S12", "IT101"),
            ("S13", "ME101"),
            ("S13", "ME102"),
            ("S14", "ME101"),
        ]
        for student_id, course_id in enrollments:
            cur.execute(
                """INSERT INTO enrollments (student_id, course_id)
                   VALUES (%s, %s)
                   ON CONFLICT (student_id, course_id) DO NOTHING""",
                (student_id, course_id),
            )

        # 9. Attendance Records (multiple days per student/course)
        base_day = date(2026, 9, 1)
        attendance_rows = [
            ("S1", "CS102", base_day, True),
            ("S1", "CS102", base_day + timedelta(days=2), True),
            ("S1", "CS102", base_day + timedelta(days=4), False),
            ("S2", "CS102", base_day, True),
            ("S2", "CS102", base_day + timedelta(days=2), False),
            ("S3", "CS201", base_day + timedelta(days=1), True),
            ("S4", "CS201", base_day + timedelta(days=1), True),
            ("S6", "EE102", base_day + timedelta(days=1), True),
            ("S6", "EE102", base_day + timedelta(days=3), True),
            ("S11", "IT101", base_day + timedelta(days=2), True),
            ("S11", "IT101", base_day + timedelta(days=4), True),
            ("S12", "IT101", base_day + timedelta(days=2), False),
            ("S13", "ME101", base_day + timedelta(days=3), True),
            ("S14", "ME101", base_day + timedelta(days=3), True),
        ]
        for student_id, course_id, class_date, present in attendance_rows:
            cur.execute(
                """INSERT INTO attendance (student_id, course_id, class_date, present)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (student_id, course_id, class_date)
                   DO UPDATE SET present = EXCLUDED.present""",
                (student_id, course_id, class_date, present),
            )

        # 10. Exam Results / Marks (avoid duplicates if re-run)
        cur.execute("DELETE FROM exam_results WHERE student_id IN ('S1','S2','S3','S4','S6','S11','S12','S13','S14')")
        exam_rows = [
            ("S1", "CS102", "midterm", 42.0, 50.0, "Strong problem solving"),
            ("S1", "CS102", "quiz1", 18.0, 20.0, "Good pace"),
            ("S2", "CS102", "midterm", 36.5, 50.0, "Needs more practice on trees"),
            ("S3", "CS201", "midterm", 44.0, 50.0, "Solid SQL queries"),
            ("S4", "CS201", "midterm", 39.0, 50.0, "Good normalization work"),
            ("S6", "EE102", "midterm", 41.0, 50.0, "Clean circuit analysis"),
            ("S11", "IT101", "midterm", 45.0, 50.0, "Great API design"),
            ("S11", "IT102", "lab1", 23.0, 25.0, "Accurate packet capture"),
            ("S12", "IT101", "midterm", 37.0, 50.0, "Good effort"),
            ("S13", "ME101", "midterm", 40.5, 50.0, "Clear diagrams"),
            ("S14", "ME101", "midterm", 43.0, 50.0, "Consistent lab notes"),
        ]
        for student_id, course_id, exam_name, marks, max_marks, remarks in exam_rows:
            cur.execute(
                """INSERT INTO exam_results (student_id, course_id, exam_name, marks, max_marks, remarks)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (student_id, course_id, exam_name, marks, max_marks, remarks),
            )

        # 11. Fee Records
        fee_rows = [
            ("S1", "SEM1", 60000.0, 60000.0),
            ("S2", "SEM1", 60000.0, 45000.0),
            ("S3", "SEM1", 60000.0, 60000.0),
            ("S6", "SEM1", 55000.0, 55000.0),
            ("S11", "SEM1", 62000.0, 62000.0),
            ("S12", "SEM1", 62000.0, 31000.0),
            ("S13", "SEM1", 58000.0, 58000.0),
            ("S14", "SEM1", 58000.0, 29000.0),
        ]
        for student_id, semester, total_fee, paid_amount in fee_rows:
            cur.execute(
                """INSERT INTO fees (student_id, semester, total_fee, paid_amount)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (student_id, semester)
                   DO UPDATE SET total_fee = EXCLUDED.total_fee, paid_amount = EXCLUDED.paid_amount""",
                (student_id, semester, total_fee, paid_amount),
            )

    conn.commit()


if __name__ == "__main__":
    with get_conn() as conn:
        run_expansion(conn)
    test_url = os.environ.get("TEST_DATABASE_URL")
    if test_url:
        with get_conn(test_url) as tconn:
            run_expansion(tconn)
    print("Expanded seed data successfully.")