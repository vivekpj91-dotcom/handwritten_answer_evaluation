"""
app.py  —  EduGrade Backend  (Final Version with RAG Integration)
"""

import os, sqlite3, uuid, threading
from pathlib import Path
from flask import Flask, request, jsonify, g, Response
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from utils.ocr        import extract_text, extract_questions_from_text, generate_custom_answer_key
from utils.evaluation import (evaluate_paper, evaluate_answer,
                               evaluate_with_ocr_adjustment)
from utils.pdf_parser import parse_model_answer_pdf, parse_model_answer_text
from utils.image_quality import assess_image_quality

def _load_local_env(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()

app = Flask(__name__)
CORS(app)

UPLOAD_FOLDER    = Path("uploads")
MODEL_ANS_FOLDER = Path("model_answers")
TEMP_FOLDER      = Path("temp")
DB_FILE          = "exam_system.db"
ADMIN_PASSWORD   = os.environ.get("EDUGRADE_ADMIN_PASSWORD")
DEMO_PASSWORD    = os.environ.get("EDUGRADE_DEMO_PASSWORD")
ALLOWED_IMG      = {"jpg","jpeg","png","bmp","webp","tiff"}
ALLOWED_PDF      = {"pdf"}
MAX_UPLOAD_MB    = 20

for d in [UPLOAD_FOLDER, MODEL_ANS_FOLDER, TEMP_FOLDER]:
    d.mkdir(exist_ok=True)

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

_eval_locks: dict = {}
_eval_lock_mutex = threading.Lock()


def _password_hash(password: str) -> str:
    return generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_FILE, check_same_thread=False)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db: db.close()

def init_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT    UNIQUE NOT NULL,
            password TEXT    NOT NULL,
            role     TEXT    NOT NULL CHECK(role IN ('admin','teacher','student')),
            name     TEXT    DEFAULT '',
            email    TEXT    DEFAULT '',
            created  TEXT    DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token      TEXT PRIMARY KEY,
            user_id    INTEGER REFERENCES users(id) ON DELETE CASCADE,
            created    TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS subjects (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            name              TEXT UNIQUE NOT NULL,
            code              TEXT UNIQUE NOT NULL,
            model_answer_path TEXT DEFAULT NULL,
            total_marks       INTEGER DEFAULT 10,
            created           TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS teacher_subjects (
            teacher_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            subject_id INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
            PRIMARY KEY (teacher_id, subject_id)
        );
        CREATE TABLE IF NOT EXISTS student_subjects (
            student_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            subject_id INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
            PRIMARY KEY (student_id, subject_id)
        );
        CREATE TABLE IF NOT EXISTS grades (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id         INTEGER REFERENCES users(id),
            teacher_id         INTEGER REFERENCES users(id),
            subject_id         INTEGER REFERENCES subjects(id),
            score              REAL,
            max_score          REAL DEFAULT 10,
            feedback           TEXT,
            student_answer     TEXT,
            question_breakdown TEXT,
            ocr_confidence     REAL,
            num_pages          INTEGER DEFAULT 1,
            created            TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS model_answers (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id    INTEGER UNIQUE REFERENCES subjects(id) ON DELETE CASCADE,
            file_path     TEXT,
            parsed_json   TEXT,
            total_marks   INTEGER DEFAULT 10,
            num_questions INTEGER DEFAULT 1,
            uploaded_by   INTEGER REFERENCES users(id),
            created       TEXT DEFAULT (datetime('now'))
        );
    """)
    seeds = []
    if ADMIN_PASSWORD:
        seeds.append(("admin1", _password_hash(ADMIN_PASSWORD), "admin", "Demo Administrator", "admin@example.edu"))
    else:
        print("[Auth] EDUGRADE_ADMIN_PASSWORD is not set; skipping default admin seed.")

    if DEMO_PASSWORD:
        seeds.extend([
            ("teacher1", _password_hash(DEMO_PASSWORD), "teacher", "Demo Teacher One",   "teacher1@example.edu"),
            ("teacher2", _password_hash(DEMO_PASSWORD), "teacher", "Demo Teacher Two",   "teacher2@example.edu"),
            ("student1", _password_hash(DEMO_PASSWORD), "student", "Demo Student One",   "student1@example.edu"),
            ("student2", _password_hash(DEMO_PASSWORD), "student", "Demo Student Two",   "student2@example.edu"),
            ("student3", _password_hash(DEMO_PASSWORD), "student", "Demo Student Three", "student3@example.edu"),
        ])
    else:
        print("[Auth] EDUGRADE_DEMO_PASSWORD is not set; skipping demo user seeds.")
    for u in seeds:
        conn.execute("INSERT OR IGNORE INTO users (username,password,role,name,email) VALUES (?,?,?,?,?)", u)
    for s in [("Digital Image Processing","DIP101"),("Machine Learning","ML201"),
              ("Computer Networks","CN301"),("Operating Systems","OS401")]:
        conn.execute("INSERT OR IGNORE INTO subjects (name,code) VALUES (?,?)", s)
    conn.commit()

    t1 = conn.execute("SELECT id FROM users WHERE username='teacher1'").fetchone()
    t2 = conn.execute("SELECT id FROM users WHERE username='teacher2'").fetchone()
    d1 = conn.execute("SELECT id FROM subjects WHERE code='DIP101'").fetchone()
    d2 = conn.execute("SELECT id FROM subjects WHERE code='ML201'").fetchone()
    if t1 and d1: conn.execute("INSERT OR IGNORE INTO teacher_subjects VALUES (?,?)", (t1["id"],d1["id"]))
    if t2 and d2: conn.execute("INSERT OR IGNORE INTO teacher_subjects VALUES (?,?)", (t2["id"],d2["id"]))
    for st in conn.execute("SELECT id FROM users WHERE role='student'").fetchall():
        for sub in conn.execute("SELECT id FROM subjects").fetchall():
            conn.execute("INSERT OR IGNORE INTO student_subjects VALUES (?,?)", (st["id"],sub["id"]))
    conn.commit()
    conn.close()

init_db()


def _allowed(filename, extensions):
    return "." in filename and filename.rsplit(".",1)[1].lower() in extensions

def _cleanup(paths):
    for p in paths:
        try: Path(p).unlink(missing_ok=True)
        except Exception: pass

def _load_breakdown_json(raw):
    import json
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _resolve_grade_max_score(subject_id, stored_max_score=None):
    db = get_db()
    subject_row = db.execute("SELECT total_marks FROM subjects WHERE id=?", (subject_id,)).fetchone()
    if subject_row and subject_row["total_marks"] is not None:
        try:
            subject_total = float(subject_row["total_marks"])
            if subject_total > 0:
                return subject_total
        except (TypeError, ValueError):
            pass

    model_row = db.execute("SELECT total_marks FROM model_answers WHERE subject_id=?", (subject_id,)).fetchone()
    if model_row and model_row["total_marks"] is not None:
        try:
            model_total = float(model_row["total_marks"])
            if model_total > 0:
                return model_total
        except (TypeError, ValueError):
            pass

    try:
        fallback = float(stored_max_score)
        if fallback > 0:
            return fallback
    except (TypeError, ValueError):
        pass
    return 10.0

def _get_model_answer(subject_id: int) -> dict:
    import json
    db  = get_db()
    row = db.execute("SELECT parsed_json FROM model_answers WHERE subject_id=?", (subject_id,)).fetchone()
    if row and row["parsed_json"]:
        return json.loads(row["parsed_json"])
    sub  = db.execute("SELECT code FROM subjects WHERE id=?", (subject_id,)).fetchone()
    code = sub["code"] if sub else None
    for path in [MODEL_ANS_FOLDER/f"{code}.txt", MODEL_ANS_FOLDER/f"{code}.pdf", Path("model_answer.txt")]:
        if path.exists():
            if path.suffix == ".pdf": return parse_model_answer_pdf(str(path))
            return parse_model_answer_text(path.read_text(encoding="utf-8"))
    return {}


def _build_model_answer_check(parsed: dict) -> dict:
    """Build a frontend-friendly preview + sanity checks for model answer keys."""
    def _question_preview(q_key, q_obj):
        if not isinstance(q_obj, dict):
            return {
                "key": str(q_key),
                "marks": 0.0,
                "keyword_count": 0,
                "marking_points": [],
                "answer_preview": "",
                "full_answer": "",
            }
        answer_text = str(q_obj.get("ideal_answer", "") or q_obj.get("answer", "") or "").strip()
        answer_preview = answer_text[:220] + ("..." if len(answer_text) > 220 else "")
        keywords = q_obj.get("keywords") or []
        marking_points = q_obj.get("marking_points") or []
        return {
            "key": str(q_key),
            "marks": float(q_obj.get("marks", 0) or 0),
            "keyword_count": len(keywords) if isinstance(keywords, list) else 0,
            "marking_points": marking_points if isinstance(marking_points, list) else [],
            "answer_preview": answer_preview,
            "full_answer": answer_text,
        }

    preview_parts = []
    warnings = []
    quality = {"total_questions": 0, "questions_without_keywords": 0}

    if not parsed:
        return {"preview": [], "warnings": ["Model answer is empty."], "quality": quality}

    # New OR-aware schema from Gemini generator
    if "parts" in parsed:
        parts = parsed.get("parts", {})
        paper_info = parsed.get("paper_info", {})

        part_a_qs = parts.get("A", {}).get("questions", {}) if isinstance(parts, dict) else {}
        part_a_marks = 0
        for q_key, q in part_a_qs.items():
            if not isinstance(q, dict):
                continue
            q_marks = float(q.get("marks", 0) or 0)
            part_a_marks += q_marks
            quality["total_questions"] += 1
            if not q.get("keywords"):
                quality["questions_without_keywords"] += 1

        if part_a_qs:
            preview_parts.append({
                "part": "A",
                "type": "mandatory",
                "questions": [
                    _question_preview(k, v)
                    for k, v in part_a_qs.items()
                    if isinstance(v, dict)
                ],
                "total": part_a_marks,
            })

        or_groups = parts.get("B", {}).get("or_groups", []) if isinstance(parts, dict) else []
        part_b_marks = 0
        for g in or_groups:
            if not isinstance(g, dict):
                continue
            sets_preview = {}
            for set_id, set_data in g.get("sets", {}).items():
                if not isinstance(set_data, dict):
                    continue
                qs = set_data.get("questions", {})
                set_total = 0.0
                q_items = []
                for q_key, q in qs.items():
                    if not isinstance(q, dict):
                        continue
                    q_marks = float(q.get("marks", 0) or 0)
                    q_item = _question_preview(q_key, q)
                    q_items.append(q_item)
                    set_total += q_marks
                    quality["total_questions"] += 1
                    if not q.get("keywords"):
                        quality["questions_without_keywords"] += 1
                sets_preview[str(set_id)] = {"questions": q_items, "total": set_total}

            g_max = float(g.get("max_marks", 0) or 0)
            part_b_marks += g_max
            preview_parts.append({
                "part": "B",
                "type": "or_group",
                "group_id": g.get("group_id"),
                "max_marks": g_max,
                "sets": sets_preview,
            })

        computed_total = part_a_marks + part_b_marks
        declared_total = float(paper_info.get("total_marks", computed_total) or computed_total)
        if abs(declared_total - computed_total) > 0.01:
            warnings.append(
                f"Total marks mismatch: declared={declared_total}, computed={computed_total}."
            )

        if quality["questions_without_keywords"] > 0:
            warnings.append(
                f"{quality['questions_without_keywords']} question(s) have no keywords."
            )

        return {
            "preview": preview_parts,
            "warnings": warnings,
            "quality": quality,
            "declared_total_marks": declared_total,
            "computed_total_marks": computed_total,
            "num_or_groups": len(or_groups),
        }

    # Legacy flat schema fallback
    question_items = []
    total_marks = 0.0
    for k, v in parsed.items():
        is_question_key = isinstance(k, int) or str(k).strip().lower().isdigit()
        if not is_question_key or not isinstance(v, dict):
            continue
        q_marks = float(v.get("marks", 0) or 0)
        total_marks += q_marks
        question_items.append(_question_preview(k, v))
        quality["total_questions"] += 1
        if not v.get("keywords"):
            quality["questions_without_keywords"] += 1

    preview_parts.append({
        "part": "LEGACY",
        "type": "flat_questions",
        "questions": question_items,
        "total": total_marks,
    })
    if quality["questions_without_keywords"] > 0:
        warnings.append(f"{quality['questions_without_keywords']} question(s) have no keywords.")

    declared_total = float(parsed.get("_total_marks", total_marks) or total_marks)
    if abs(declared_total - total_marks) > 0.01:
        warnings.append(f"Total marks mismatch: declared={declared_total}, computed={total_marks}.")

    return {
        "preview": preview_parts,
        "warnings": warnings,
        "quality": quality,
        "declared_total_marks": declared_total,
        "computed_total_marks": total_marks,
        "num_or_groups": 0,
    }


def _model_answer_to_text(parsed: dict, subject_name: str = "", subject_code: str = "") -> str:
    """Convert stored answer-key JSON into a plain-text teacher export."""
    lines = []
    title = "EduGrade Answer Key"
    if subject_name and subject_code:
        title = f"{title} - {subject_name} ({subject_code})"
    elif subject_name:
        title = f"{title} - {subject_name}"
    elif subject_code:
        title = f"{title} - {subject_code}"

    lines.extend([title, "=" * len(title)])

    if isinstance(parsed, dict) and "paper_info" in parsed:
        paper_info = parsed.get("paper_info", {}) or {}
        total_marks = paper_info.get("total_marks")
        subject_label = paper_info.get("subject")
        if subject_label:
            lines.append(f"Subject: {subject_label}")
        if total_marks is not None:
            lines.append(f"Total Marks: {total_marks}")
        lines.append("")

    if isinstance(parsed, dict) and "parts" in parsed:
        parts = parsed.get("parts", {}) or {}

        part_a = parts.get("A", {}) if isinstance(parts, dict) else {}
        part_a_questions = part_a.get("questions", {}) if isinstance(part_a, dict) else {}
        if part_a_questions:
            lines.extend(["PART A", "-" * 6])
            for q_key, q_data in part_a_questions.items():
                if not isinstance(q_data, dict):
                    continue
                marks = q_data.get("marks", 0)
                answer_text = str(q_data.get("ideal_answer", "") or q_data.get("answer", "") or "").strip()
                keywords = q_data.get("keywords") or []
                lines.append(f"Q{q_key} ({marks} marks)")
                lines.append(answer_text or "No ideal answer available.")
                marking_points = q_data.get("marking_points") or []
                if marking_points:
                    lines.append("Marking Points:")
                    for point in marking_points:
                        lines.append(f"- {point}")
                if keywords:
                    lines.append("Keywords: " + ", ".join(str(k) for k in keywords))
                lines.append("")

        part_b = parts.get("B", {}) if isinstance(parts, dict) else {}
        or_groups = part_b.get("or_groups", []) if isinstance(part_b, dict) else []
        if or_groups:
            lines.extend(["PART B", "-" * 6])
            for group in or_groups:
                if not isinstance(group, dict):
                    continue
                group_id = group.get("group_id", "?")
                max_marks = group.get("max_marks", 0)
                lines.append(f"OR Group {group_id} (Max {max_marks} marks)")
                sets = group.get("sets", {}) or {}
                for set_id, set_data in sets.items():
                    if not isinstance(set_data, dict):
                        continue
                    lines.append(f"Set {set_id}")
                    set_questions = set_data.get("questions", {}) or {}
                    for q_key, q_data in set_questions.items():
                        if not isinstance(q_data, dict):
                            continue
                        marks = q_data.get("marks", 0)
                        answer_text = str(q_data.get("ideal_answer", "") or q_data.get("answer", "") or "").strip()
                        keywords = q_data.get("keywords") or []
                        lines.append(f"Q{q_key} ({marks} marks)")
                        lines.append(answer_text or "No ideal answer available.")
                        marking_points = q_data.get("marking_points") or []
                        if marking_points:
                            lines.append("Marking Points:")
                            for point in marking_points:
                                lines.append(f"- {point}")
                        if keywords:
                            lines.append("Keywords: " + ", ".join(str(k) for k in keywords))
                        lines.append("")
                lines.append("")
        return "\n".join(lines).strip() + "\n"

    if isinstance(parsed, dict):
        meta_total = parsed.get("_total_marks")
        meta_subject = parsed.get("_subject")
        if meta_subject:
            lines.append(f"Subject: {meta_subject}")
        if meta_total is not None:
            lines.append(f"Total Marks: {meta_total}")
        lines.append("")

        question_keys = []
        for key in parsed.keys():
            key_str = str(key)
            if key_str.startswith("_"):
                continue
            question_keys.append((key_str, parsed[key]))

        question_keys.sort(key=lambda item: item[0])
        for q_key, q_data in question_keys:
            if not isinstance(q_data, dict):
                continue
            marks = q_data.get("marks", 0)
            answer_text = str(q_data.get("ideal_answer", "") or q_data.get("answer", "") or "").strip()
            keywords = q_data.get("keywords") or []
            lines.append(f"Q{q_key} ({marks} marks)")
            lines.append(answer_text or "No ideal answer available.")
            marking_points = q_data.get("marking_points") or []
            if marking_points:
                lines.append("Marking Points:")
                for point in marking_points:
                    lines.append(f"- {point}")
            if keywords:
                lines.append("Keywords: " + ", ".join(str(k) for k in keywords))
            lines.append("")

    return "\n".join(lines).strip() + "\n"


# ── AUTH ──────────────────────────────────────────────────────────────
@app.route("/login", methods=["POST"])
def login():
    d = request.json or {}
    username = d.get("username", "").strip()
    password = d.get("password", "")
    user = get_db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not user or not check_password_hash(user["password"], password):
        return jsonify({"success":False,"error":"Invalid credentials"}), 401
    token = str(uuid.uuid4())
    db = get_db()
    db.execute("INSERT INTO sessions (token,user_id) VALUES (?,?)", (token,user["id"]))
    db.commit()
    return jsonify({"success":True,"token":token,"role":user["role"],
                    "username":user["username"],"name":user["name"],"id":user["id"]})

@app.route("/logout", methods=["POST"])
def logout():
    token = (request.json or {}).get("token")
    if token:
        db = get_db(); db.execute("DELETE FROM sessions WHERE token=?", (token,)); db.commit()
    return jsonify({"success":True})


# ── TEACHER — Upload OR Generate Model Answer ─────────────────────────

@app.route("/teacher/upload_model_answer", methods=["POST"])
def upload_model_answer():
    import json
    if "file" not in request.files:
        return jsonify({"error":"No file provided."}), 400
    file       = request.files["file"]
    subject_id = request.form.get("subject_id")
    teacher_id = request.form.get("teacher_id")
    if not subject_id:
        return jsonify({"error":"subject_id required."}), 400
    if not file.filename or not _allowed(file.filename, ALLOWED_PDF|{"txt"}):
        return jsonify({"error":"Only PDF or TXT accepted."}), 400
    db = get_db()
    if teacher_id:
        ok = db.execute("SELECT 1 FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
                        (teacher_id,subject_id)).fetchone()
        if not ok: return jsonify({"error":"Not assigned to this subject."}), 403
    filename  = secure_filename(file.filename)
    save_path = MODEL_ANS_FOLDER / f"subject_{subject_id}_{filename}"
    file.save(str(save_path))
    try:
        parsed = (parse_model_answer_pdf(str(save_path)) if filename.lower().endswith(".pdf")
                  else parse_model_answer_text(save_path.read_text(encoding="utf-8")))
    except Exception as e:
        _cleanup([save_path]); return jsonify({"error":f"Could not parse: {e}"}), 422
    paper_info = parsed.get("paper_info", {}) if isinstance(parsed, dict) else {}
    if isinstance(parsed, dict) and "parts" in parsed:
        part_a_qs = parsed.get("parts", {}).get("A", {}).get("questions", {}) or {}
        or_groups = parsed.get("parts", {}).get("B", {}).get("or_groups", []) or []
        num_q = len(part_a_qs) + (len(or_groups) * 2)
        total_m = paper_info.get(
            "total_marks",
            parsed.get("_total_marks", part_a_qs and sum(
                q.get("marks", 0) for q in part_a_qs.values() if isinstance(q, dict)
            ) + sum(
                g.get("max_marks", 0) for g in or_groups if isinstance(g, dict)
            ) or 10)
        )
    else:
        num_q   = len([k for k in parsed if isinstance(k,int)])
        total_m = parsed.get("_total_marks", 10)
    db.execute("""INSERT INTO model_answers
                    (subject_id,file_path,parsed_json,total_marks,num_questions,uploaded_by)
                  VALUES (?,?,?,?,?,?)
                  ON CONFLICT(subject_id) DO UPDATE SET
                    file_path=excluded.file_path, parsed_json=excluded.parsed_json,
                    total_marks=excluded.total_marks, num_questions=excluded.num_questions,
                    uploaded_by=excluded.uploaded_by, created=datetime('now')""",
               (subject_id, str(save_path), json.dumps(parsed), total_m, num_q, teacher_id))
    db.execute("UPDATE subjects SET total_marks=? WHERE id=?", (total_m,subject_id))
    db.commit()
    return jsonify({"success":True,"num_questions":num_q,"total_marks":total_m,
                    "subject":parsed.get("_subject"),
                    "message":f"Uploaded: {num_q} question(s), {total_m} total marks."})


@app.route("/teacher/generate_model_answer", methods=["POST"])
def generate_model_answer():
    import json
    from utils.evaluation import extract_answer_keywords

    if "question_paper" not in request.files or "notes_pdf" not in request.files:
        return jsonify({"error": "Attach both 'question_paper' and 'notes_pdf' PDF files."}), 400

    paper_file = request.files["question_paper"]
    notes_file = request.files["notes_pdf"]
    subject_id = request.form.get("subject_id")
    teacher_id = request.form.get("teacher_id")

    if not subject_id:
        return jsonify({"error": "subject_id required."}), 400

    db = get_db()
    if teacher_id:
        ok = db.execute(
            "SELECT 1 FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
            (teacher_id, subject_id)
        ).fetchone()
        if not ok:
            return jsonify({"error": "You are not assigned to this subject."}), 403

    subject_folder = MODEL_ANS_FOLDER / f"subject_{subject_id}_materials"
    subject_folder.mkdir(exist_ok=True)

    paper_path = subject_folder / secure_filename(paper_file.filename or "question_paper.pdf")
    notes_path = subject_folder / secure_filename(notes_file.filename or "module_notes.pdf")
    paper_file.save(str(paper_path))
    notes_file.save(str(notes_path))

    try:
        print(f"[RAG] Generating answer key for subject {subject_id}…")
        generated = generate_custom_answer_key(str(paper_path), str(notes_path))

        if not generated:
            return jsonify({
                "error": "Gemini returned an empty response.",
                "tip":   "Ensure PDFs are text-based (not scanned images) and under 20 MB."
            }), 500

        # ── Count questions and verify total marks ─────────────────────
        # DEFENSIVE CHECK: Using .get() gracefully prevents crashes if JSON shape fluctuates.
        parts      = generated.get("parts", {})
        paper_info = generated.get("paper_info", {})

        part_a_qs   = parts.get("A", {}).get("questions", {}) if parts else {}
        part_a_count = len(part_a_qs)
        part_a_marks = sum(q.get("marks", 0) for q in part_a_qs.values() if isinstance(q, dict))

        or_groups    = parts.get("B", {}).get("or_groups", []) if parts else []
        part_b_marks = sum(g.get("max_marks", 0) for g in or_groups if isinstance(g, dict))
        b_q_count    = sum(
            len(s.get("questions", {}))
            for g in or_groups if isinstance(g, dict)
            for s in g.get("sets", {}).values() if isinstance(s, dict)
        )

        total_marks   = paper_info.get("total_marks", part_a_marks + part_b_marks)
        num_questions = part_a_count + (len(or_groups) * 2)

        # ── Save to DB — store the full new schema as parsed_json ──────
        db.execute(
            """INSERT INTO model_answers
                    (subject_id, file_path, parsed_json, total_marks, num_questions, uploaded_by)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(subject_id) DO UPDATE SET
                    file_path=excluded.file_path,
                    parsed_json=excluded.parsed_json,
                    total_marks=excluded.total_marks,
                    num_questions=excluded.num_questions,
                    uploaded_by=excluded.uploaded_by,
                    created=datetime('now')""",
            (subject_id, str(subject_folder), json.dumps(generated),
             total_marks, num_questions, teacher_id)
        )
        db.execute("UPDATE subjects SET total_marks=? WHERE id=?", (total_marks, subject_id))
        db.commit()

        # ── Build preview for frontend ─────────────────────────────────
        preview_parts = []

        if part_a_qs:
            preview_parts.append({
                "part":     "A",
                "type":     "mandatory",
                "questions": [{"key": k, "marks": v.get("marks", 0)}
                               for k, v in part_a_qs.items() if isinstance(v, dict)],
                "total":    part_a_marks,
            })

        for group in or_groups:
            if not isinstance(group, dict): continue
            sets_preview = {}
            for set_id, set_data in group.get("sets", {}).items():
                if not isinstance(set_data, dict): continue
                qs = set_data.get("questions", {})
                sets_preview[set_id] = {
                    "questions": [{"key": k, "marks": v.get("marks", 0)}
                                  for k, v in qs.items() if isinstance(v, dict)],
                    "total": sum(v.get("marks", 0) for v in qs.values() if isinstance(v, dict))
                }
            preview_parts.append({
                "part":      "B",
                "type":      "or_group",
                "group_id":  group.get("group_id"),
                "max_marks": group.get("max_marks", 0),
                "sets":      sets_preview,
            })

        return jsonify({
            "success":       True,
            "num_questions": num_questions,
            "total_marks":   total_marks,
            "part_a_marks":  part_a_marks,
            "part_b_marks":  part_b_marks,
            "or_groups":     len(or_groups),
            "preview":       preview_parts,
            "message":       (f"AI generated: {part_a_count} Part A + "
                              f"{len(or_groups)} OR group(s) = {total_marks} total marks."),
        })

    except Exception as e:
        import traceback
        print(traceback.format_exc())
        return jsonify({
            "error": str(e),
            "tip":   "Check Flask terminal for full traceback. Ensure google-genai is installed."
        }), 500


@app.route("/teacher/model_answer_status", methods=["POST"])
def model_answer_status():
    sid = (request.json or {}).get("subject_id")
    row = get_db().execute("SELECT total_marks,num_questions,created FROM model_answers WHERE subject_id=?",
                           (sid,)).fetchone()
    if row: return jsonify({"uploaded":True,"total_marks":row["total_marks"],
                             "num_questions":row["num_questions"],"created":row["created"]})
    return jsonify({"uploaded":False})


@app.route("/teacher/check_model_answer", methods=["POST"])
def check_model_answer():
    import json

    d = request.json or {}
    subject_id = d.get("subject_id")
    teacher_id = d.get("teacher_id")
    if not subject_id:
        return jsonify({"error": "subject_id required."}), 400

    db = get_db()
    if teacher_id:
        ok = db.execute(
            "SELECT 1 FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
            (teacher_id, subject_id)
        ).fetchone()
        if not ok:
            return jsonify({"error": "Not assigned to this subject."}), 403

    row = db.execute(
        """SELECT m.parsed_json, m.total_marks, m.num_questions, m.created, s.name AS subject_name, s.code
           FROM model_answers m
           JOIN subjects s ON s.id = m.subject_id
           WHERE m.subject_id=?""",
        (subject_id,)
    ).fetchone()
    if not row or not row["parsed_json"]:
        return jsonify({"uploaded": False, "error": "No model answer found for this subject."}), 404

    try:
        parsed = json.loads(row["parsed_json"])
    except Exception:
        return jsonify({"uploaded": False, "error": "Stored model answer JSON is invalid."}), 500

    check = _build_model_answer_check(parsed)
    return jsonify({
        "uploaded": True,
        "subject": {"id": subject_id, "name": row["subject_name"], "code": row["code"]},
        "stored": {
            "num_questions": row["num_questions"],
            "total_marks": row["total_marks"],
            "created": row["created"],
        },
        "check": check,
    })


@app.route("/teacher/download_model_answer_txt", methods=["GET"])
def download_model_answer_txt():
    import json

    subject_id = request.args.get("subject_id")
    teacher_id = request.args.get("teacher_id")
    if not subject_id:
        return jsonify({"error": "subject_id required."}), 400

    db = get_db()
    if teacher_id:
        ok = db.execute(
            "SELECT 1 FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
            (teacher_id, subject_id)
        ).fetchone()
        if not ok:
            return jsonify({"error": "Not assigned to this subject."}), 403

    row = db.execute(
        """SELECT m.parsed_json, s.name AS subject_name, s.code
           FROM model_answers m
           JOIN subjects s ON s.id = m.subject_id
           WHERE m.subject_id=?""",
        (subject_id,)
    ).fetchone()
    if not row or not row["parsed_json"]:
        return jsonify({"error": "No model answer found for this subject."}), 404

    try:
        parsed = json.loads(row["parsed_json"])
    except Exception:
        return jsonify({"error": "Stored model answer JSON is invalid."}), 500

    text_content = _model_answer_to_text(parsed, row["subject_name"], row["code"])
    safe_name = secure_filename(f"{row['code'] or 'subject'}_answer_key.txt")
    headers = {"Content-Disposition": f'attachment; filename="{safe_name}"'}
    return Response(text_content, mimetype="text/plain; charset=utf-8", headers=headers)


@app.route("/student/answer_key", methods=["POST"])
def student_answer_key():
    import json

    d = request.json or {}
    subject_id = d.get("subject_id")
    username = d.get("username")
    if not subject_id or not username:
        return jsonify({"error": "subject_id and username required."}), 400

    db = get_db()
    user = db.execute(
        "SELECT id FROM users WHERE username=? AND role='student'",
        (username,)
    ).fetchone()
    if not user:
        return jsonify({"error": "Student not found."}), 404

    grade = db.execute(
        "SELECT 1 FROM grades WHERE student_id=? AND subject_id=? LIMIT 1",
        (user["id"], subject_id)
    ).fetchone()
    if not grade:
        return jsonify({"error": "No marks found for this subject."}), 403

    row = db.execute(
        """SELECT m.parsed_json, m.total_marks, m.num_questions, m.created, s.name AS subject_name, s.code
           FROM model_answers m
           JOIN subjects s ON s.id = m.subject_id
           WHERE m.subject_id=?""",
        (subject_id,)
    ).fetchone()
    if not row or not row["parsed_json"]:
        return jsonify({"uploaded": False, "error": "No answer key found for this subject."}), 404

    try:
        parsed = json.loads(row["parsed_json"])
    except Exception:
        return jsonify({"uploaded": False, "error": "Stored model answer JSON is invalid."}), 500

    check = _build_model_answer_check(parsed)
    return jsonify({
        "uploaded": True,
        "subject": {"id": subject_id, "name": row["subject_name"], "code": row["code"]},
        "stored": {
            "num_questions": row["num_questions"],
            "total_marks": row["total_marks"],
            "created": row["created"],
        },
        "check": check,
    })


# ── EVALUATE — Multi-page, multi-question ─────────────────────────────
@app.route("/evaluate_paper", methods=["POST"])
def evaluate_paper_endpoint():
    files = request.files.getlist("images[]") or []
    if not files:
        s = request.files.get("image")
        if s: files = [s]
    if not files: return jsonify({"error":"No images provided."}), 400

    student_id = request.form.get("student_id")
    teacher_id = request.form.get("teacher_id")
    subject_id = request.form.get("subject_id")
    if not student_id or not subject_id:
        return jsonify({"error":"student_id and subject_id required."}), 400

    db = get_db()
    if teacher_id:
        ok = db.execute("SELECT 1 FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
                        (teacher_id,subject_id)).fetchone()
        if not ok: return jsonify({"error":"Not assigned to this subject."}), 403

    lock_key = f"teacher_{teacher_id}" if teacher_id else f"student_{student_id}"
    with _eval_lock_mutex:
        if lock_key in _eval_locks: return jsonify({"error":"Previous evaluation still running."}), 429
        _eval_locks[lock_key] = True

    saved_paths = []
    try:
        for i, f in enumerate(files):
            if not f or not f.filename: continue
            if not _allowed(f.filename, ALLOWED_IMG):
                return jsonify({"error":f"'{f.filename}' not supported."}), 400
            p = TEMP_FOLDER / f"eval_{student_id}_{subject_id}_{i}_{uuid.uuid4().hex[:6]}.jpg"
            f.save(str(p)); saved_paths.append(str(p))
        if not saved_paths: return jsonify({"error":"No valid images received."}), 400

        quality      = assess_image_quality(saved_paths[0])
        ocr_result   = extract_text(saved_paths, return_dict=True)
        student_text = ocr_result["text"]
        ocr_conf     = ocr_result["confidence"]

        if not student_text.strip():
            return jsonify({"error":"Could not read text.","quality":quality,"ocr_confidence":0.0,
                            "tip":"Ensure images are clear and well-lit."}), 422

        student_questions = extract_questions_from_text(student_text) or {1: student_text}
        model_answers     = _get_model_answer(int(subject_id))

        if not model_answers:
            return jsonify({"warning":"No model answer uploaded yet.",
                            "student_text":student_text,"student_questions":student_questions,
                            "ocr_confidence":ocr_conf,"quality":quality}), 202

        sub_row      = db.execute("SELECT code FROM subjects WHERE id=?", (subject_id,)).fetchone()
        subject_code = sub_row["code"] if sub_row else None

        result = evaluate_paper(student_questions=student_questions,
                                model_questions=model_answers,
                                ocr_confidence=ocr_conf,
                                subject_code=subject_code)

        grade_max_score = _resolve_grade_max_score(int(subject_id), result.get("total_marks"))
        import json as _j
        cur = db.execute("""INSERT INTO grades
                        (student_id,teacher_id,subject_id,score,max_score,feedback,
                         student_answer,question_breakdown,ocr_confidence,num_pages)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (student_id,teacher_id,subject_id,
                    result["final_score"],grade_max_score,result["feedback"],
                    student_text[:2000],_j.dumps(result.get("questions",{})),
                    ocr_conf,len(saved_paths)))
        grade_id = cur.lastrowid
        db.commit()

        q_summary = {
            str(qn): {
                "question_num":     qn,
                "earned_marks":     qd.get("earned_marks", qd.get("final_score",0)),
                "max_marks":        qd.get("max_marks",0),
                "attempted":        qd.get("attempted",False),
                "feedback":         qd.get("feedback",""),
                "similarity":       qd.get("similarity",0),
                "found_keywords":   qd.get("found_keywords",[]),
                "missing_keywords": qd.get("missing_keywords",[]),
            }
            for qn, qd in result.get("questions",{}).items()
            if isinstance(qd, dict)
        }
        qs = result.get("questions",{})
        return jsonify({
            "grade_id": grade_id,
            "student_text":student_text,"student_questions":student_questions,
            "ocr_confidence":ocr_conf,"quality":quality,"num_pages":len(saved_paths),
            "evaluation":{
                "final_score":result["final_score"],"total_marks":grade_max_score,
                "attempted":result["attempted"],"total_questions":result["total_questions"],
                "feedback":result["feedback"],"ocr_confidence":ocr_conf,
                "semantic_score":round(sum(q.get("semantic_score",0) for q in qs.values() if isinstance(q,dict)),2),
                "coverage_score":round(sum(q.get("coverage_score",0) for q in qs.values() if isinstance(q,dict)),2),
                "keyword_score": round(sum(q.get("keyword_score",0)  for q in qs.values() if isinstance(q,dict)),2),
                "questions":q_summary,
            },
        })
    except Exception as e:
        import traceback; print(traceback.format_exc())
        return jsonify({"error":str(e)}), 500
    finally:
        _cleanup(saved_paths)
        with _eval_lock_mutex: _eval_locks.pop(lock_key, None)


@app.route("/evaluate", methods=["POST"])
def evaluate_single():
    if "image" not in request.files: return jsonify({"error":"No image provided."}), 400
    file       = request.files["image"]
    student_id = request.form.get("student_id") or request.form.get("student_username","student1")
    teacher_id = request.form.get("teacher_id")
    subject_id = request.form.get("subject_id")
    if not file.filename or not _allowed(file.filename, ALLOWED_IMG):
        return jsonify({"error":"Invalid file."}), 400

    path = TEMP_FOLDER / f"single_{uuid.uuid4().hex}.jpg"
    file.save(str(path))
    try:
        db           = get_db()
        ocr_result   = extract_text(str(path), return_dict=True)
        student_text = ocr_result["text"]
        ocr_conf     = ocr_result["confidence"]
        if not student_text.strip():
            return jsonify({"error":"Could not read text. Please retake photo."}), 422

        model_answers = _get_model_answer(int(subject_id)) if subject_id else {}
        if model_answers:
            student_questions = extract_questions_from_text(student_text) or {1:student_text}
            sub_row = db.execute("SELECT code FROM subjects WHERE id=?", (subject_id,)).fetchone()
            result  = evaluate_paper(student_questions, model_answers, ocr_conf,
                                     sub_row["code"] if sub_row else None)
        else:
            model_text = (Path("model_answer.txt").read_text(encoding="utf-8")
                          if Path("model_answer.txt").exists() else "")
            result = evaluate_with_ocr_adjustment(student_text, model_text, ocr_conf)

        grade_max_score = _resolve_grade_max_score(int(subject_id), result.get("total_marks", result.get("max_score", 10))) if subject_id else result.get("total_marks", result.get("max_score", 10))
        cur = db.execute("""INSERT INTO grades (student_id,teacher_id,subject_id,score,max_score,
                                          feedback,student_answer,ocr_confidence)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (student_id,teacher_id,subject_id,result["final_score"],
                    grade_max_score,
                    result["feedback"],student_text[:2000],ocr_conf))
        grade_id = cur.lastrowid
        db.commit()
        return jsonify({"grade_id":grade_id,"student_answer":student_text,"ocr_confidence":ocr_conf,
                        "word_count":ocr_result["word_count"],"evaluation":result})
    except Exception as e:
        return jsonify({"error":str(e)}), 500
    finally:
        _cleanup([str(path)])


# ── STUDENT ───────────────────────────────────────────────────────────
@app.route("/get_grades", methods=["POST"])
def get_grades():
    import json
    d    = request.json or {}
    db   = get_db()
    user = db.execute("SELECT id FROM users WHERE username=?", (d.get("username"),)).fetchone()
    if not user: return jsonify({"success":False,"error":"User not found"}), 404
    rows = db.execute("""SELECT g.score,g.max_score,g.feedback,g.created,g.ocr_confidence,
                                g.subject_id,
                                g.num_pages,g.question_breakdown,
                                s.name AS subject,s.code, u.name AS teacher
                         FROM grades g JOIN subjects s ON s.id=g.subject_id
                         LEFT JOIN users u ON u.id=g.teacher_id
                         WHERE g.student_id=? ORDER BY g.created DESC""", (user["id"],)).fetchall()
    grades = []
    for r in rows:
        grade = dict(r)
        grade["max_score"] = _resolve_grade_max_score(grade["subject_id"], grade.get("max_score"))
        if grade.get("question_breakdown"):
            try: grade["question_breakdown"] = json.loads(grade["question_breakdown"])
            except Exception: grade["question_breakdown"] = {}
        grades.append(grade)
    return jsonify({"success":True,"grades":grades})


# ── TEACHER ───────────────────────────────────────────────────────────
@app.route("/teacher/subjects", methods=["POST"])
def teacher_subjects():
    tid  = (request.json or {}).get("teacher_id")
    rows = get_db().execute("""SELECT s.*,ma.num_questions,ma.total_marks AS ma_total,ma.created AS ma_created
                               FROM subjects s JOIN teacher_subjects ts ON ts.subject_id=s.id
                               LEFT JOIN model_answers ma ON ma.subject_id=s.id
                               WHERE ts.teacher_id=?""", (tid,)).fetchall()
    return jsonify({"success":True,"subjects":[dict(r) for r in rows]})

@app.route("/teacher/students", methods=["POST"])
def teacher_students():
    tid      = (request.json or {}).get("teacher_id")
    db       = get_db()
    subjects = db.execute("""SELECT s.id,s.name,s.code,s.total_marks FROM subjects s
                             JOIN teacher_subjects ts ON ts.subject_id=s.id
                             WHERE ts.teacher_id=?""", (tid,)).fetchall()
    result = []
    for sub in subjects:
        for st in db.execute("""SELECT u.id,u.username,u.name FROM users u
                                JOIN student_subjects ss ON ss.student_id=u.id
                                WHERE ss.subject_id=? AND u.role='student' ORDER BY u.name""",
                             (sub["id"],)).fetchall():
            latest = db.execute("""SELECT id,score,feedback,created,num_pages,question_breakdown FROM grades
                                   WHERE student_id=? AND subject_id=? AND teacher_id=?
                                   ORDER BY created DESC LIMIT 1""",
                                (st["id"],sub["id"],tid)).fetchone()
            result.append({
                "id":st["id"],"username":st["username"],"name":st["name"],
                "subject":sub["name"],"subject_id":sub["id"],"max_marks":sub["total_marks"],
                "grade_id": latest["id"] if latest else None,
                "score":   latest["score"]    if latest else None,
                "feedback":latest["feedback"] if latest else None,
                "question_breakdown": _load_breakdown_json(latest["question_breakdown"]) if latest else {},
                "num_pages":latest["num_pages"] if latest else 0,
                "graded":  latest is not None,
                "avatar":  "".join(w[0] for w in st["name"].split()[:2]).upper(),
            })
    return jsonify({"success":True,"students":result,"subjects":[dict(s) for s in subjects]})

@app.route("/teacher/grade_details", methods=["POST"])
def teacher_grade_details():
    d = request.json or {}
    tid = d.get("teacher_id")
    sid = d.get("student_id")
    subid = d.get("subject_id")
    grade_id = d.get("grade_id")

    if not tid:
        return jsonify({"error":"teacher_id required"}), 400
    if not grade_id and (not sid or not subid):
        return jsonify({"error":"Provide grade_id or student_id + subject_id"}), 400

    db = get_db()

    if subid:
        allowed = db.execute("""SELECT 1 FROM teacher_subjects
                                WHERE teacher_id=? AND subject_id=?""", (tid, subid)).fetchone()
        if not allowed:
            return jsonify({"error":"Teacher not assigned to this subject"}), 403

    if grade_id:
        row = db.execute("""SELECT g.*, st.name AS student_name, st.username AS student_username,
                                   s.name AS subject_name, s.code AS subject_code
                            FROM grades g
                            JOIN users st ON st.id=g.student_id
                            JOIN subjects s ON s.id=g.subject_id
                            WHERE g.id=? AND g.teacher_id=?""", (grade_id, tid)).fetchone()
    else:
        row = db.execute("""SELECT g.*, st.name AS student_name, st.username AS student_username,
                                   s.name AS subject_name, s.code AS subject_code
                            FROM grades g
                            JOIN users st ON st.id=g.student_id
                            JOIN subjects s ON s.id=g.subject_id
                            WHERE g.student_id=? AND g.subject_id=? AND g.teacher_id=?
                            ORDER BY g.created DESC LIMIT 1""", (sid, subid, tid)).fetchone()

    if not row:
        return jsonify({"error":"Grade not found"}), 404

    breakdown = _load_breakdown_json(row["question_breakdown"])
    max_score = _resolve_grade_max_score(row["subject_id"], row["max_score"])
    return jsonify({
        "success": True,
        "grade": {
            "id": row["id"],
            "student_id": row["student_id"],
            "teacher_id": row["teacher_id"],
            "subject_id": row["subject_id"],
            "student_name": row["student_name"],
            "student_username": row["student_username"],
            "subject_name": row["subject_name"],
            "subject_code": row["subject_code"],
            "score": row["score"],
            "max_score": max_score,
            "feedback": row["feedback"] or "",
            "ocr_confidence": row["ocr_confidence"],
            "num_pages": row["num_pages"],
            "created": row["created"],
            "question_breakdown": breakdown,
        }
    })

@app.route("/teacher/update_grade", methods=["POST"])
def teacher_update_grade():
    import json

    d = request.json or {}
    tid = d.get("teacher_id")
    grade_id = d.get("grade_id")
    question_scores = d.get("question_scores") or {}
    new_feedback = d.get("feedback")

    if not tid or not grade_id:
        return jsonify({"error":"teacher_id and grade_id required"}), 400
    if not isinstance(question_scores, dict):
        return jsonify({"error":"question_scores must be an object"}), 400

    db = get_db()
    row = db.execute("""SELECT g.*, st.name AS student_name, s.name AS subject_name
                        FROM grades g
                        JOIN users st ON st.id=g.student_id
                        JOIN subjects s ON s.id=g.subject_id
                        WHERE g.id=? AND g.teacher_id=?""", (grade_id, tid)).fetchone()
    if not row:
        return jsonify({"error":"Grade not found"}), 404

    allowed = db.execute("""SELECT 1 FROM teacher_subjects
                            WHERE teacher_id=? AND subject_id=?""", (tid, row["subject_id"])).fetchone()
    if not allowed:
        return jsonify({"error":"Teacher not assigned to this subject"}), 403

    breakdown = _load_breakdown_json(row["question_breakdown"])
    if not breakdown:
        return jsonify({"error":"This grade has no per-question breakdown to edit."}), 422

    total_score = 0.0
    for q_key, q_data in breakdown.items():
        if not isinstance(q_data, dict):
            continue
        max_marks = float(q_data.get("max_marks", 0) or 0)
        incoming = question_scores.get(str(q_key), q_data.get("earned_marks", q_data.get("final_score", 0)))
        try:
            earned = float(incoming)
        except (TypeError, ValueError):
            return jsonify({"error":f"Invalid mark for question {q_key}"}), 400
        earned = max(0.0, min(round(earned, 2), max_marks))
        q_data["earned_marks"] = earned
        q_data["final_score"] = earned
        q_data["attempted"] = earned > 0 or bool(q_data.get("attempted"))
        total_score += earned

    max_score = _resolve_grade_max_score(row["subject_id"], row["max_score"])
    total_score = round(min(total_score, max_score), 2)
    feedback = row["feedback"] if new_feedback is None else str(new_feedback).strip()

    db.execute("""UPDATE grades
                  SET score=?, max_score=?, feedback=?, question_breakdown=?, created=datetime('now')
                  WHERE id=?""",
               (total_score, max_score, feedback, json.dumps(breakdown), grade_id))
    db.commit()

    return jsonify({
        "success": True,
        "grade": {
            "id": row["id"],
            "student_id": row["student_id"],
            "subject_id": row["subject_id"],
            "student_name": row["student_name"],
            "subject_name": row["subject_name"],
            "score": total_score,
            "max_score": max_score,
            "feedback": feedback,
            "question_breakdown": breakdown,
        }
    })

@app.route("/teacher/delete_grade", methods=["POST"])
def teacher_delete_grade():
    d = request.json or {}
    tid = d.get("teacher_id")
    sid = d.get("student_id")
    subid = d.get("subject_id")
    if not tid or not sid or not subid:
        return jsonify({"error":"teacher_id, student_id and subject_id required"}), 400

    db = get_db()
    allowed = db.execute("""SELECT 1 FROM teacher_subjects
                            WHERE teacher_id=? AND subject_id=?""", (tid, subid)).fetchone()
    if not allowed:
        return jsonify({"error":"Teacher not assigned to this subject"}), 403

    row = db.execute("""SELECT id FROM grades
                        WHERE teacher_id=? AND student_id=? AND subject_id=?
                        ORDER BY created DESC LIMIT 1""", (tid, sid, subid)).fetchone()
    if not row:
        return jsonify({"error":"Grade not found"}), 404

    db.execute("DELETE FROM grades WHERE id=?", (row["id"],))
    db.commit()
    return jsonify({"success":True,"deleted_grade_id":row["id"]})


# ── ADMIN ─────────────────────────────────────────────────────────────
@app.route("/admin/users", methods=["GET"])
def admin_users():
    rows = get_db().execute("SELECT id,username,name,email,role,created FROM users ORDER BY role,name").fetchall()
    return jsonify({"success":True,"users":[dict(r) for r in rows]})

@app.route("/admin/add_user", methods=["POST"])
def admin_add_user():
    d = request.json or {}
    if not all(d.get(k) for k in ["username","password","role","name"]):
        return jsonify({"error":"username, password, role, name required"}), 400
    if d["role"] not in ("teacher","student","admin"):
        return jsonify({"error":"role must be teacher/student/admin"}), 400
    db = get_db()
    try:
        db.execute("INSERT INTO users (username,password,role,name,email) VALUES (?,?,?,?,?)",
                   (d["username"],_password_hash(d["password"]),d["role"],d["name"],d.get("email","")))
        uid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        if d["role"] == "student":
            for sub in db.execute("SELECT id FROM subjects").fetchall():
                db.execute("INSERT OR IGNORE INTO student_subjects VALUES (?,?)", (uid,sub["id"]))
        db.commit()
        return jsonify({"success":True,"id":uid})
    except sqlite3.IntegrityError:
        return jsonify({"error":f"Username '{d['username']}' already exists."}), 409

@app.route("/admin/delete_user", methods=["POST"])
def admin_delete_user():
    uid = (request.json or {}).get("user_id")
    if not uid: return jsonify({"error":"user_id required"}), 400
    db = get_db()
    u  = db.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
    if u and u["role"]=="admin":
        if db.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0] <= 1:
            return jsonify({"error":"Cannot delete last admin."}), 400
    db.execute("DELETE FROM users WHERE id=?", (uid,)); db.commit()
    return jsonify({"success":True})

@app.route("/admin/subjects", methods=["GET"])
def admin_subjects():
    db   = get_db()
    subs = db.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    result = []
    for sub in subs:
        teachers = db.execute("""SELECT u.id,u.name,u.username FROM users u
                                 JOIN teacher_subjects ts ON ts.teacher_id=u.id
                                 WHERE ts.subject_id=?""", (sub["id"],)).fetchall()
        ma = db.execute("SELECT num_questions,total_marks FROM model_answers WHERE subject_id=?",
                        (sub["id"],)).fetchone()
        d = dict(sub)
        d["teachers"]       = [dict(t) for t in teachers]
        d["model_uploaded"] = ma is not None
        d["num_questions"]  = ma["num_questions"] if ma else 0
        result.append(d)
    return jsonify({"success":True,"subjects":result})

@app.route("/admin/add_subject", methods=["POST"])
def admin_add_subject():
    d = request.json or {}
    if not d.get("name") or not d.get("code"):
        return jsonify({"error":"name and code required"}), 400
    db = get_db()
    try:
        db.execute("INSERT INTO subjects (name,code) VALUES (?,?)", (d["name"],d["code"].upper()))
        sid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        for st in db.execute("SELECT id FROM users WHERE role='student'").fetchall():
            db.execute("INSERT OR IGNORE INTO student_subjects VALUES (?,?)", (st["id"],sid))
        db.commit()
        return jsonify({"success":True,"id":sid})
    except sqlite3.IntegrityError:
        return jsonify({"error":"Subject code already exists."}), 409

@app.route("/admin/assign_teacher", methods=["POST"])
def admin_assign_teacher():
    d = request.json or {}
    tid, sid = d.get("teacher_id"), d.get("subject_id")
    if not tid or not sid: return jsonify({"error":"teacher_id and subject_id required"}), 400
    db = get_db()
    u  = db.execute("SELECT role FROM users WHERE id=?", (tid,)).fetchone()
    if not u or u["role"] != "teacher": return jsonify({"error":"User is not a teacher"}), 400
    db.execute("INSERT OR IGNORE INTO teacher_subjects VALUES (?,?)", (tid,sid)); db.commit()
    return jsonify({"success":True})

@app.route("/admin/unassign_teacher", methods=["POST"])
def admin_unassign_teacher():
    d = request.json or {}
    db = get_db()
    db.execute("DELETE FROM teacher_subjects WHERE teacher_id=? AND subject_id=?",
               (d.get("teacher_id"),d.get("subject_id"))); db.commit()
    return jsonify({"success":True})

@app.route("/admin/grades", methods=["GET"])
def admin_grades():
    rows = get_db().execute("""SELECT g.id,g.score,g.max_score,g.feedback,g.created,
                                      g.ocr_confidence,g.num_pages,
                                      g.subject_id,
                                      st.name AS student_name,st.username AS student_username,
                                      te.name AS teacher_name, s.name AS subject_name,s.code
                               FROM grades g JOIN users st ON st.id=g.student_id
                               LEFT JOIN users te ON te.id=g.teacher_id
                               JOIN subjects s ON s.id=g.subject_id
                               ORDER BY g.created DESC""").fetchall()
    grades = []
    for row in rows:
        grade = dict(row)
        grade["max_score"] = _resolve_grade_max_score(grade["subject_id"], grade.get("max_score"))
        grades.append(grade)
    return jsonify({"success":True,"grades":grades})

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status":"ok","version":"2.0"})

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
