import io
import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

from PIL import Image

import app as backend
import utils.evaluation as evaluation


class FakeEmbedding:
    def __init__(self, text: str):
        self.text = text


class FakeScore:
    def __init__(self, value: float):
        self.value = value

    def item(self):
        return self.value


class FakeModel:
    def encode(self, text, convert_to_tensor=True):
        return FakeEmbedding(text)


class FakeUtil:
    @staticmethod
    def cos_sim(a, b):
        a_words = set((a.text or "").split())
        b_words = set((b.text or "").split())
        if not a_words or not b_words:
            return FakeScore(0.0)
        overlap = len(a_words & b_words)
        union = len(a_words | b_words)
        return FakeScore(overlap / union if union else 0.0)


def make_image_bytes(color=(255, 255, 255), size=(1200, 900), fmt="JPEG"):
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf


def setup_isolated_db():
    temp_dir = tempfile.mkdtemp(prefix="edugrade_test_")
    db_path = os.path.join(temp_dir, "exam_system_test.db")
    backend.DB_FILE = db_path
    backend.init_db()
    return temp_dir, db_path


def seed_new_format_answer_key():
    parsed = {
        "paper_info": {"total_marks": 19, "subject": "Digital Image Processing"},
        "parts": {
            "A": {
                "questions": {
                    "1": {
                        "marks": 3,
                        "ideal_answer": "digital image processing improves image quality",
                        "keywords": ["digital image processing", "image quality"],
                    }
                }
            },
            "B": {
                "or_groups": [
                    {
                        "group_id": 1,
                        "max_marks": 16,
                        "sets": {
                            "A": {
                                "questions": {
                                    "7a": {
                                        "marks": 10,
                                        "ideal_answer": "histogram equalization improves contrast",
                                        "keywords": ["histogram equalization", "contrast"],
                                    },
                                    "7b": {
                                        "marks": 6,
                                        "ideal_answer": "median filter removes salt noise",
                                        "keywords": ["median filter", "salt noise"],
                                    },
                                }
                            },
                            "B": {
                                "questions": {
                                    "8a": {
                                        "marks": 10,
                                        "ideal_answer": "fourier transform moves image to frequency domain",
                                        "keywords": ["fourier transform", "frequency domain"],
                                    },
                                    "8b": {
                                        "marks": 6,
                                        "ideal_answer": "laplacian sharpen edges",
                                        "keywords": ["laplacian", "edges"],
                                    },
                                }
                            },
                        },
                    }
                ]
            },
        },
    }
    with sqlite3.connect(backend.DB_FILE) as conn:
        conn.execute(
            """
            INSERT INTO model_answers (subject_id, file_path, parsed_json, total_marks, num_questions, uploaded_by)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(subject_id) DO UPDATE SET
                file_path=excluded.file_path,
                parsed_json=excluded.parsed_json,
                total_marks=excluded.total_marks,
                num_questions=excluded.num_questions,
                uploaded_by=excluded.uploaded_by,
                created=datetime('now')
            """,
            (1, "temp/generated.json", json.dumps(parsed), 19, 3, 2),
        )
        conn.commit()


def main():
    temp_dir, db_path = setup_isolated_db()
    seed_new_format_answer_key()

    evaluation._model = FakeModel()
    evaluation.util = FakeUtil()

    backend.extract_text = lambda *args, **kwargs: {
        "text": json.dumps(
            {
                "student_answers": {
                    "1": "digital image processing improves image quality",
                    "7a": "histogram equalization improves contrast",
                    "7b": "median filter removes salt noise",
                }
            }
        ),
        "confidence": 91.0,
        "word_count": 15,
        "pages": [{"page": 1, "status": "ok"}],
        "raw": "{}",
    }

    backend.generate_custom_answer_key = lambda *args, **kwargs: {
        "paper_info": {"total_marks": 19, "subject": "DIP"},
        "parts": {
            "A": {"questions": {"1": {"marks": 3, "ideal_answer": "a", "keywords": ["a"]}}},
            "B": {
                "or_groups": [
                    {
                        "group_id": 1,
                        "max_marks": 16,
                        "sets": {
                            "A": {
                                "questions": {
                                    "7a": {"marks": 10, "ideal_answer": "b", "keywords": ["b"]},
                                    "7b": {"marks": 6, "ideal_answer": "c", "keywords": ["c"]},
                                }
                            },
                            "B": {
                                "questions": {
                                    "8a": {"marks": 10, "ideal_answer": "d", "keywords": ["d"]},
                                    "8b": {"marks": 6, "ideal_answer": "e", "keywords": ["e"]},
                                }
                            },
                        },
                    }
                ]
            },
        },
    }

    client = backend.app.test_client()
    results = []

    def check(name, response, expected_status=None, predicate=None):
        body = None
        try:
            body = response.get_json()
        except Exception:
            body = {"raw": response.data.decode("utf-8", errors="replace")}
        ok = True
        if expected_status is not None:
            ok = ok and response.status_code == expected_status
        if predicate is not None:
            ok = ok and bool(predicate(body))
        results.append(
            {
                "name": name,
                "status_code": response.status_code,
                "ok": ok,
                "body": body,
            }
        )

    demo_password = os.environ["EDUGRADE_DEMO_PASSWORD"]
    teacher1 = client.post("/login", json={"username": "teacher1", "password": demo_password})
    check("login teacher success", teacher1, 200, lambda b: b.get("success") and b.get("role") == "teacher")
    teacher2 = client.post("/login", json={"username": "teacher2", "password": demo_password})
    teacher1_id = teacher1.get_json()["id"]
    teacher2_id = teacher2.get_json()["id"]

    check("login invalid", client.post("/login", json={"username": "teacher1", "password": "bad"}), 401)
    check("health", client.get("/health"), 200, lambda b: b.get("status") == "ok")
    check(
        "teacher subjects",
        client.post("/teacher/subjects", json={"teacher_id": teacher1_id}),
        200,
        lambda b: b.get("success") and len(b.get("subjects", [])) >= 1,
    )
    check(
        "teacher students",
        client.post("/teacher/students", json={"teacher_id": teacher1_id}),
        200,
        lambda b: b.get("success") and len(b.get("students", [])) >= 1,
    )
    check(
        "model answer status existing",
        client.post("/teacher/model_answer_status", json={"subject_id": 1}),
        200,
        lambda b: b.get("uploaded") is True and b.get("total_marks") == 19,
    )
    check(
        "check model answer assigned",
        client.post("/teacher/check_model_answer", json={"subject_id": 1, "teacher_id": teacher1_id}),
        200,
        lambda b: b.get("uploaded") is True and b.get("check", {}).get("quality", {}).get("total_questions") >= 1,
    )
    check(
        "check model answer forbidden",
        client.post("/teacher/check_model_answer", json={"subject_id": 1, "teacher_id": teacher2_id}),
        403,
    )

    upload_txt = io.BytesIO(
        b"Question 1 (3 marks)\nAnswer: digital image processing improves image quality\n\nQuestion 2 (7 marks)\nAnswer: histogram equalization improves contrast"
    )
    check(
        "upload model answer txt",
        client.post(
            "/teacher/upload_model_answer",
            data={"subject_id": "1", "teacher_id": str(teacher1_id), "file": (upload_txt, "answers.txt")},
            content_type="multipart/form-data",
        ),
        200,
        lambda b: b.get("success") is True and b.get("total_marks") == 10,
    )
    check(
        "upload model answer forbidden",
        client.post(
            "/teacher/upload_model_answer",
            data={"subject_id": "1", "teacher_id": str(teacher2_id), "file": (io.BytesIO(b"hi"), "answers.txt")},
            content_type="multipart/form-data",
        ),
        403,
    )

    check(
        "generate model answer missing files",
        client.post("/teacher/generate_model_answer", data={"subject_id": "1"}),
        400,
    )
    check(
        "generate model answer mocked",
        client.post(
            "/teacher/generate_model_answer",
            data={
                "subject_id": "1",
                "teacher_id": str(teacher1_id),
                "question_paper": (io.BytesIO(b"%PDF-1.4 mock"), "paper.pdf"),
                "notes_pdf": (io.BytesIO(b"%PDF-1.4 mock"), "notes.pdf"),
            },
            content_type="multipart/form-data",
        ),
        200,
        lambda b: b.get("success") is True and b.get("total_marks") == 19,
    )

    check(
        "evaluate single invalid extension",
        client.post(
            "/evaluate",
            data={"subject_id": "1", "image": (io.BytesIO(b"hello"), "bad.txt")},
            content_type="multipart/form-data",
        ),
        400,
    )
    check(
        "evaluate single success",
        client.post(
            "/evaluate",
            data={"subject_id": "1", "student_id": "4", "teacher_id": str(teacher1_id), "image": (make_image_bytes(), "sheet.jpg")},
            content_type="multipart/form-data",
        ),
        200,
        lambda b: b.get("evaluation", {}).get("final_score", 0) > 0,
    )
    check(
        "evaluate paper missing student",
        client.post(
            "/evaluate_paper",
            data={"subject_id": "1", "images[]": (make_image_bytes(), "sheet.jpg")},
            content_type="multipart/form-data",
        ),
        400,
    )
    check(
        "evaluate paper forbidden teacher",
        client.post(
            "/evaluate_paper",
            data={"subject_id": "1", "student_id": "4", "teacher_id": str(teacher2_id), "images[]": (make_image_bytes(), "sheet.jpg")},
            content_type="multipart/form-data",
        ),
        403,
    )
    check(
        "evaluate paper success",
        client.post(
            "/evaluate_paper",
            data={
                "subject_id": "1",
                "student_id": "4",
                "teacher_id": str(teacher1_id),
                "images[]": [
                    (make_image_bytes(), "page1.jpg"),
                    (make_image_bytes(), "page2.jpg"),
                ],
            },
            content_type="multipart/form-data",
        ),
        200,
        lambda b: b.get("evaluation", {}).get("total_marks") == 19 and b.get("num_pages") == 2,
    )
    paper_grade_id = results[-1]["body"]["grade_id"]
    detail_resp = client.post(
        "/teacher/grade_details",
        json={"teacher_id": teacher1_id, "grade_id": paper_grade_id, "student_id": 4, "subject_id": 1},
    )
    check(
        "teacher grade details",
        detail_resp,
        200,
        lambda b: b.get("success") is True and len(b.get("grade", {}).get("question_breakdown", {})) >= 1,
    )
    grade_id = detail_resp.get_json()["grade"]["id"]
    check(
        "teacher update grade",
        client.post(
            "/teacher/update_grade",
            json={
                "teacher_id": teacher1_id,
                "grade_id": grade_id,
                "feedback": "Adjusted after manual review",
                "question_scores": {"1": 2.5, "7a": 8, "7b": 5},
            },
        ),
        200,
        lambda b: b.get("grade", {}).get("score") == 15.5 and b.get("grade", {}).get("feedback") == "Adjusted after manual review",
    )
    check(
        "get grades",
        client.post("/get_grades", json={"username": "student1"}),
        200,
        lambda b: b.get("success") is True and len(b.get("grades", [])) >= 1,
    )
    check(
        "admin add duplicate subject",
        client.post("/admin/add_subject", json={"name": "Digital Image Processing", "code": "DIP101"}),
        409,
    )

    bench_cases = {
        str(i): f"digital image processing answer {i} histogram equalization contrast median filter"
        for i in range(1, 11)
    }
    bench_model = {
        "paper_info": {"total_marks": 30, "subject": "DIP"},
        "parts": {
            "A": {
                "questions": {
                    str(i): {
                        "marks": 3,
                        "ideal_answer": "digital image processing histogram equalization contrast median filter",
                        "keywords": ["digital image processing", "histogram equalization", "median filter"],
                    }
                    for i in range(1, 11)
                }
            }
        },
    }
    start = time.perf_counter()
    bench_runs = 50
    for _ in range(bench_runs):
        evaluation.evaluate_paper(bench_cases, bench_model, ocr_confidence=91.0)
    elapsed = time.perf_counter() - start

    summary = {
        "db_path": db_path,
        "tests_total": len(results),
        "tests_passed": sum(1 for r in results if r["ok"]),
        "tests_failed": sum(1 for r in results if not r["ok"]),
        "results": results,
        "benchmark": {
            "runs": bench_runs,
            "total_seconds": round(elapsed, 4),
            "avg_ms_per_run": round((elapsed / bench_runs) * 1000, 2),
        },
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
