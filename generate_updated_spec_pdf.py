from __future__ import annotations

import sys
from pathlib import Path
from textwrap import wrap


ROOT = Path(__file__).resolve().parent
VENV_SITE = ROOT / "venv" / "Lib" / "site-packages"
if VENV_SITE.exists():
    sys.path.insert(0, str(VENV_SITE))

from PIL import Image, ImageDraw, ImageFont


OUTPUT_PDF = ROOT / "EduGrade_Updated_Project_Spec.pdf"

PAGE_W = 1240
PAGE_H = 1754
MARGIN_X = 100
TOP_Y = 110
BOTTOM_Y = PAGE_H - 120
CONTENT_W = PAGE_W - (MARGIN_X * 2)

COLORS = {
    "bg": "#F6F8FC",
    "card": "#FFFFFF",
    "border": "#D8E0EE",
    "title": "#163A70",
    "heading": "#2156A5",
    "text": "#202735",
    "muted": "#5F6B7A",
    "accent": "#E8F0FE",
}


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    windows_fonts = Path("C:/Windows/Fonts")
    candidates = {
        "regular": ["arial.ttf", "segoeui.ttf", "calibri.ttf"],
        "bold": ["arialbd.ttf", "segoeuib.ttf", "calibrib.ttf"],
        "mono": ["consola.ttf", "cour.ttf"],
    }
    for file_name in candidates.get(name, []):
        path = windows_fonts / file_name
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


FONT_TITLE = load_font("bold", 34)
FONT_SUBTITLE = load_font("regular", 18)
FONT_H1 = load_font("bold", 26)
FONT_H2 = load_font("bold", 20)
FONT_BODY = load_font("regular", 18)
FONT_SMALL = load_font("regular", 15)
FONT_MONO = load_font("mono", 16)


def line_height(font: ImageFont.ImageFont, extra: int = 8) -> int:
    bbox = font.getbbox("Ag")
    return (bbox[3] - bbox[1]) + extra


LH_BODY = line_height(FONT_BODY, 10)
LH_SMALL = line_height(FONT_SMALL, 8)
LH_H1 = line_height(FONT_H1, 10)
LH_H2 = line_height(FONT_H2, 8)


def new_page(page_no: int) -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
    img = Image.new("RGB", (PAGE_W, PAGE_H), COLORS["bg"])
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        (42, 36, PAGE_W - 42, PAGE_H - 36),
        radius=26,
        fill=COLORS["card"],
        outline=COLORS["border"],
        width=2,
    )
    draw.text((MARGIN_X, 56), "EduGrade", font=FONT_TITLE, fill=COLORS["title"])
    draw.text(
        (MARGIN_X + 220, 68),
        "Updated project specification",
        font=FONT_SUBTITLE,
        fill=COLORS["muted"],
    )
    footer = f"Page {page_no}"
    bbox = draw.textbbox((0, 0), footer, font=FONT_SMALL)
    draw.text((PAGE_W - MARGIN_X - (bbox[2] - bbox[0]), PAGE_H - 78), footer, font=FONT_SMALL, fill=COLORS["muted"])
    draw.line((MARGIN_X, 96, PAGE_W - MARGIN_X, 96), fill=COLORS["border"], width=2)
    return img, draw, TOP_Y


class PdfWriter:
    def __init__(self) -> None:
        self.pages: list[Image.Image] = []
        self.page_no = 0
        self.img: Image.Image | None = None
        self.draw: ImageDraw.ImageDraw | None = None
        self.y = TOP_Y
        self._add_page()

    def _add_page(self) -> None:
        if self.img is not None:
            self.pages.append(self.img)
        self.page_no += 1
        self.img, self.draw, self.y = new_page(self.page_no)

    def ensure_space(self, needed: int) -> None:
        if self.y + needed > BOTTOM_Y:
            self._add_page()

    def heading(self, text: str) -> None:
        self.ensure_space(LH_H1 + 28)
        assert self.draw is not None
        self.draw.rounded_rectangle(
            (MARGIN_X, self.y - 6, PAGE_W - MARGIN_X, self.y + LH_H1 + 10),
            radius=14,
            fill=COLORS["accent"],
        )
        self.draw.text((MARGIN_X + 18, self.y), text, font=FONT_H1, fill=COLORS["heading"])
        self.y += LH_H1 + 26

    def subheading(self, text: str) -> None:
        self.ensure_space(LH_H2 + 14)
        assert self.draw is not None
        self.draw.text((MARGIN_X, self.y), text, font=FONT_H2, fill=COLORS["title"])
        self.y += LH_H2 + 8

    def paragraph(self, text: str) -> None:
        assert self.draw is not None
        for raw_line in text.splitlines():
            chunks = wrap(raw_line, width=92) if raw_line.strip() else [""]
            for chunk in chunks:
                self.ensure_space(LH_BODY)
                self.draw.text((MARGIN_X, self.y), chunk, font=FONT_BODY, fill=COLORS["text"])
                self.y += LH_BODY
        self.y += 10

    def bullets(self, items: list[str]) -> None:
        assert self.draw is not None
        bullet_x = MARGIN_X + 8
        text_x = MARGIN_X + 28
        width = 88
        for item in items:
            wrapped = wrap(item, width=width) or [item]
            needed = (len(wrapped) * LH_BODY) + 4
            self.ensure_space(needed)
            self.draw.text((bullet_x, self.y), "-", font=FONT_BODY, fill=COLORS["heading"])
            for i, chunk in enumerate(wrapped):
                self.draw.text((text_x, self.y + (i * LH_BODY)), chunk, font=FONT_BODY, fill=COLORS["text"])
            self.y += needed
        self.y += 8

    def kv_table(self, rows: list[tuple[str, str]]) -> None:
        assert self.draw is not None
        left_w = 260
        box_x1 = MARGIN_X
        box_x2 = PAGE_W - MARGIN_X
        row_pad_y = 10
        for key, value in rows:
            value_lines = wrap(value, width=68) or [value]
            row_h = max(LH_SMALL, len(value_lines) * LH_SMALL) + row_pad_y * 2
            self.ensure_space(row_h + 2)
            y2 = self.y + row_h
            self.draw.rounded_rectangle((box_x1, self.y, box_x2, y2), radius=12, outline=COLORS["border"], fill="#FCFDFF")
            self.draw.line((box_x1 + left_w, self.y, box_x1 + left_w, y2), fill=COLORS["border"], width=1)
            self.draw.text((box_x1 + 16, self.y + row_pad_y), key, font=FONT_SMALL, fill=COLORS["heading"])
            for i, chunk in enumerate(value_lines):
                self.draw.text((box_x1 + left_w + 16, self.y + row_pad_y + (i * LH_SMALL)), chunk, font=FONT_SMALL, fill=COLORS["text"])
            self.y = y2 + 10
        self.y += 6

    def code_block(self, lines: list[str]) -> None:
        assert self.draw is not None
        width = 90
        wrapped_lines: list[str] = []
        for line in lines:
            wrapped_lines.extend(wrap(line, width=width, subsequent_indent="  ") or [""])
        box_h = (len(wrapped_lines) * LH_SMALL) + 36
        self.ensure_space(box_h + 6)
        self.draw.rounded_rectangle(
            (MARGIN_X, self.y, PAGE_W - MARGIN_X, self.y + box_h),
            radius=14,
            fill="#F3F6FB",
            outline=COLORS["border"],
        )
        cy = self.y + 18
        for line in wrapped_lines:
            self.draw.text((MARGIN_X + 20, cy), line, font=FONT_MONO, fill=COLORS["text"])
            cy += LH_SMALL
        self.y += box_h + 14

    def save(self, path: Path) -> None:
        if self.img is not None:
            self.pages.append(self.img)
        rgb_pages = [page.convert("RGB") for page in self.pages]
        rgb_pages[0].save(str(path), save_all=True, append_images=rgb_pages[1:])


def build_pdf() -> Path:
    doc = PdfWriter()

    doc.heading("1. Project Overview")
    doc.paragraph(
        "The Automated Answer Evaluation System (EduGrade) is a mobile-first grading platform "
        "for handwritten academic answer sheets. The current codebase combines a React Native "
        "client, a Flask backend, Gemini-powered document understanding, and an SBERT-based "
        "evaluation engine so teachers can grade structured exam papers with less manual effort."
    )
    doc.kv_table([
        ("Project Title", "EduGrade - Automated Answer Evaluation System"),
        ("Current Architecture", "React Native (Expo) frontend + Flask API backend + SQLite persistence"),
        ("Vision / Parsing Layer", "Gemini 2.5 Flash for handwritten answer extraction and answer-key generation"),
        ("Evaluation Layer", "Sentence-BERT all-MiniLM-L6-v2 with semantic, keyword, and coverage scoring"),
        ("Exam Support", "Single-image quick evaluation and multi-page exam-paper evaluation"),
        ("Roles", "Admin, Teacher, and Student dashboards"),
        ("Answer-Key Modes", "Teacher PDF/TXT upload or AI generation from question paper + module notes"),
    ])

    doc.heading("2. Repository And Component Map")
    doc.subheading("2.1 Backend")
    doc.kv_table([
        ("app.py", "Primary Flask server. Handles authentication, teacher workflows, grading, grade history, and admin management."),
        ("utils/ocr.py", "Gemini-backed OCR and RAG answer-key generation. Produces structured JSON for student answers and OR-group answer keys."),
        ("utils/evaluation.py", "OR-aware grading engine using Sentence-BERT, keyword extraction, coverage scoring, and feedback generation."),
        ("utils/pdf_parser.py", "Parses teacher-uploaded PDF or TXT model answers into the legacy flat question schema."),
        ("utils/image_quality.py", "Basic image quality checks used before or alongside grading."),
        ("exam_system.db", "SQLite store for users, sessions, subjects, assignments, model answers, and grades."),
    ])
    doc.subheading("2.2 Mobile Frontend")
    doc.kv_table([
        ("edugrade/App.js", "Single-file React Native application with role-based dashboards, upload flows, and results screens."),
        ("Teacher tools", "Scan answer sheets, generate model answers, inspect model-answer quality, and delete saved grades."),
        ("Student tools", "View grade history, feedback, subjects, and teacher information."),
        ("Admin tools", "Create users, create subjects, assign teachers, and review overall grades."),
    ])

    doc.heading("3. Current Evaluation Pipeline")
    doc.bullets([
        "Teachers can generate a model answer by uploading a question paper PDF and module notes PDF. Gemini converts both inputs into a structured JSON answer key.",
        "The answer-key JSON explicitly preserves Part A questions and Part B OR groups so the system does not double-count mutually exclusive choices.",
        "Teachers can also upload a legacy PDF or TXT answer key, which the backend parses into question blocks with marks and extracted keywords.",
        "During grading, the mobile app uploads one or more answer-sheet images to /evaluate_paper.",
        "Gemini extracts question-numbered student answers into JSON such as 1, 2, 7a, or 9b instead of returning only one long OCR paragraph.",
        "The evaluation engine resolves each OR group by detecting which set the student attempted and grades only that set toward the paper total.",
        "Each answered question is compared with the ideal answer using semantic similarity, answer-key vocabulary coverage, and keyword presence.",
        "The backend stores final marks, per-question feedback, OCR confidence, number of pages, and teacher-student-subject relationships in SQLite.",
    ])

    doc.heading("4. Functional Capabilities")
    doc.subheading("4.1 Teacher Flow")
    doc.bullets([
        "Upload a prepared answer key through /teacher/upload_model_answer.",
        "Generate a fresh answer key with /teacher/generate_model_answer using question paper plus notes.",
        "Check generated or uploaded answer-key quality through /teacher/check_model_answer.",
        "See assigned subjects and enrolled students through /teacher/subjects and /teacher/students.",
        "Grade multi-page answers through /evaluate_paper and remove the latest saved grade through /teacher/delete_grade.",
    ])
    doc.subheading("4.2 Student And Admin Flow")
    doc.bullets([
        "Students authenticate through /login and fetch grade history through /get_grades.",
        "Admins manage users through /admin/users, /admin/add_user, and /admin/delete_user.",
        "Admins manage subjects and ownership through /admin/subjects, /admin/add_subject, /admin/assign_teacher, and /admin/unassign_teacher.",
        "A /health endpoint is available for quick backend status checks.",
    ])

    doc.heading("5. API Surface Summary")
    doc.kv_table([
        ("POST /login", "Creates a session token and returns the user role, identity, and display information."),
        ("POST /teacher/upload_model_answer", "Stores a teacher-supplied PDF or TXT answer key for a subject."),
        ("POST /teacher/generate_model_answer", "Builds an OR-aware answer-key JSON from question paper and notes PDFs."),
        ("POST /teacher/check_model_answer", "Returns preview, warning, and computed-mark checks for the stored answer key."),
        ("POST /evaluate_paper", "Grades one or more answer-sheet images with per-question breakdown and total marks."),
        ("POST /evaluate", "Fallback single-image evaluation endpoint."),
        ("POST /get_grades", "Returns grade history for a student account."),
        ("GET /admin/users | /admin/subjects | /admin/grades", "Administrative reporting endpoints."),
    ])

    doc.heading("6. Strengths In The Updated Version")
    doc.bullets([
        "The answer-key pipeline is now aware of OR groups, which fixes a common exam-paper scoring error where both alternative sets were previously counted together.",
        "Teacher workflows are broader than the original version: manual key upload, AI key generation, answer-key inspection, and grade cleanup are all supported.",
        "The system supports role-specific experiences for admins, teachers, and students instead of only a simple grading demo.",
        "Multi-page uploads let the backend grade fuller exam scripts instead of a single isolated snapshot.",
        "Gemini-based extraction is designed around question-numbered JSON, improving downstream mapping between answer text and model-answer slots.",
    ])

    doc.heading("7. Current Constraints And Improvement Areas")
    doc.bullets([
        "The backend depends on external AI services for OCR and answer-key generation, so grading quality depends on network availability and API access.",
        "The mobile app still points to a tunneled public backend URL, which is useful for demos but not ideal for stable deployment.",
        "The frontend is concentrated in one large React Native file, which makes long-term maintenance and component reuse harder.",
        "The project stores data in SQLite, which is excellent for local demos and small deployments but should be reviewed for larger concurrent workloads.",
        "The codebase would benefit from deeper automated tests for OR-group grading, endpoint contracts, and answer-key validation.",
    ])

    doc.heading("8. Local Run Notes")
    doc.code_block([
        "python app.py",
        "ngrok http 5000",
        "cd edugrade",
        "npx expo start",
    ])
    doc.paragraph(
        "For a live demo, the Flask backend starts first, the tunnel exposes port 5000, "
        "and the Expo application sends API requests to the current public URL configured in "
        "the mobile client. This updated specification was generated directly from the present "
        "workspace structure and backend/frontend behavior."
    )

    doc.save(OUTPUT_PDF)
    return OUTPUT_PDF


if __name__ == "__main__":
    path = build_pdf()
    print(path)
