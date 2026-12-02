-- Group 1: Policies and Users
CREATE TABLE IF NOT EXISTS departments (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  hod_user_id TEXT
);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  department_id TEXT REFERENCES departments(id),
  advisor_id TEXT REFERENCES users(id)
);
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'departments_hod_user_id_fkey') THEN
    ALTER TABLE departments ADD CONSTRAINT departments_hod_user_id_fkey FOREIGN KEY (hod_user_id) REFERENCES users(id);
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS user_roles (
  user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
  role TEXT CHECK (role IN ('student','faculty','hod','parent','admin')),
  PRIMARY KEY (user_id, role)
);
CREATE TABLE IF NOT EXISTS courses (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  department_id TEXT NOT NULL REFERENCES departments(id)
);
CREATE TABLE IF NOT EXISTS course_faculty (
  course_id TEXT REFERENCES courses(id),
  faculty_user_id TEXT REFERENCES users(id),
  PRIMARY KEY (course_id, faculty_user_id)
);
CREATE TABLE IF NOT EXISTS enrollments (
  student_id TEXT REFERENCES users(id),
  course_id TEXT REFERENCES courses(id),
  PRIMARY KEY (student_id, course_id)
);
CREATE TABLE IF NOT EXISTS parent_ward (
  parent_user_id TEXT REFERENCES users(id),
  student_id TEXT REFERENCES users(id),
  PRIMARY KEY (parent_user_id, student_id)
);
CREATE TABLE IF NOT EXISTS tools (
  name TEXT PRIMARY KEY,
  action_type TEXT CHECK (action_type IN ('read','write')),
  sensitivity TEXT CHECK (sensitivity IN ('low','medium','high','very_high'))
);
CREATE TABLE IF NOT EXISTS policies (
  id TEXT PRIMARY KEY,
  subject_role TEXT NOT NULL CHECK (subject_role IN ('*','student','faculty','hod','parent','admin')),
  relation_required TEXT CHECK (relation_required IN ('teaches_course','manages_department','parent_of')),
  tool_name TEXT NOT NULL,
  target_scope TEXT NOT NULL CHECK (target_scope IN ('any','self','other','own_course','not_own_course','own_dept','own_ward','self_or_advisor','bulk')),
  effect TEXT NOT NULL CHECK (effect IN ('allow','deny')),
  priority INT NOT NULL CHECK (priority BETWEEN 1 AND 10),
  constraint_count INT GENERATED ALWAYS AS ((subject_role <> '*')::int + (tool_name <> '*')::int + (relation_required IS NOT NULL)::int + (target_scope <> 'any')::int) STORED,
  score INT GENERATED ALWAYS AS (15 * ((subject_role <> '*')::int + (tool_name <> '*')::int + (relation_required IS NOT NULL)::int + (target_scope <> 'any')::int) + 4 * priority) STORED,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS policy_version (
  id INT PRIMARY KEY CHECK (id = 1),
  version INT NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS policy_history (
  id BIGSERIAL PRIMARY KEY,
  policy_id TEXT NOT NULL REFERENCES policies(id),
  version INT NOT NULL,
  change_type TEXT CHECK (change_type IN ('create','update','deactivate')),
  snapshot JSONB NOT NULL,
  changed_by TEXT REFERENCES users(id),
  changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Group 2: University Data
CREATE TABLE IF NOT EXISTS attendance (
  id BIGSERIAL PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES users(id),
  course_id TEXT NOT NULL REFERENCES courses(id),
  class_date DATE NOT NULL,
  present BOOLEAN NOT NULL,
  UNIQUE (student_id, course_id, class_date)
);
CREATE TABLE IF NOT EXISTS exam_results (
  id BIGSERIAL PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES users(id),
  course_id TEXT NOT NULL REFERENCES courses(id),
  exam_name TEXT NOT NULL,
  marks NUMERIC NOT NULL,
  max_marks NUMERIC NOT NULL CHECK (max_marks > 0),
  remarks TEXT,
  CHECK (marks BETWEEN 0 AND max_marks)
);
CREATE TABLE IF NOT EXISTS fees (
  id BIGSERIAL PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES users(id),
  semester TEXT NOT NULL,
  total_fee NUMERIC NOT NULL,
  paid_amount NUMERIC NOT NULL DEFAULT 0,
  CHECK (paid_amount BETWEEN 0 AND total_fee),
  UNIQUE (student_id, semester)
);
CREATE TABLE IF NOT EXISTS timetable (
  id BIGSERIAL PRIMARY KEY,
  course_id TEXT NOT NULL REFERENCES courses(id),
  day_of_week TEXT NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  room TEXT
);

-- Group 3: Decisions and Audit Log
CREATE TABLE IF NOT EXISTS audit_log (
  seq BIGSERIAL PRIMARY KEY,
  entry_json TEXT NOT NULL,
  prev_hash CHAR(64) NOT NULL,
  hash CHAR(64) NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS decisions (
  id BIGSERIAL PRIMARY KEY,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  requester_id TEXT NOT NULL REFERENCES users(id),
  roles JSONB NOT NULL,
  tool TEXT NOT NULL,
  target_id TEXT,
  params JSONB,
  matched_policies JSONB NOT NULL,
  winner_policy TEXT REFERENCES policies(id),
  scores JSONB,
  gap INT,
  close_call BOOLEAN NOT NULL DEFAULT FALSE,
  verdict TEXT NOT NULL CHECK (verdict IN ('ALLOW','DENY')),
  reason_code TEXT NOT NULL CHECK (reason_code IN ('NO_MATCH','SINGLE_POLICY','CONFLICT_RESOLVED','TIE_DENY_WINS','ERROR')),
  user_explanation TEXT,
  admin_explanation TEXT,
  outcome TEXT NOT NULL CHECK (outcome IN ('EXECUTED','BLOCKED','ERROR')),
  policy_version INT NOT NULL,
  latency_ms NUMERIC,
  audit_seq BIGINT REFERENCES audit_log(seq)
);
CREATE TABLE IF NOT EXISTS sent_emails (
  id BIGSERIAL PRIMARY KEY,
  sender_id TEXT NOT NULL REFERENCES users(id),
  recipient_scope TEXT NOT NULL CHECK (recipient_scope IN ('self','advisor','student','course','department')),
  recipient_ref TEXT NOT NULL,
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  decision_id BIGINT REFERENCES decisions(id)
);
CREATE TABLE IF NOT EXISTS audit_anchor (
  id BIGSERIAL PRIMARY KEY,
  anchored_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seq BIGINT NOT NULL,
  last_hash CHAR(64) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_policies_tool_active ON policies (tool_name, active);
CREATE INDEX IF NOT EXISTS idx_enrollments_course ON enrollments (course_id);
CREATE INDEX IF NOT EXISTS idx_course_faculty_faculty ON course_faculty (faculty_user_id);
CREATE INDEX IF NOT EXISTS idx_parent_ward_student ON parent_ward (student_id);
CREATE INDEX IF NOT EXISTS idx_attendance_student_course ON attendance (student_id, course_id);
CREATE INDEX IF NOT EXISTS idx_exam_results_student ON exam_results (student_id);
CREATE INDEX IF NOT EXISTS idx_decisions_created_at ON decisions (created_at);
CREATE INDEX IF NOT EXISTS idx_decisions_requester ON decisions (requester_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO esdf_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO esdf_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM esdf_app;
