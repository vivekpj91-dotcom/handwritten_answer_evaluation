import re
import io
from pathlib import Path
from typing import Optional


def parse_model_answer_pdf(pdf_path: str) -> dict:
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    text = _extract_pdf_text(path)
    if not text.strip():
        raise ValueError("PDF appears to be empty or image-only (non-searchable).")

    questions = _parse_structure(text)

    if not questions:
        questions = {
            1: {
                "answer":   text.strip(),
                "marks":    10,
                "keywords": _extract_keywords(text),
            }
        }

    total = sum(q.get("marks", 0) for q in questions.values()
                if isinstance(q, dict))

    questions["_total_marks"] = total or 10
    questions["_subject"]     = _detect_subject(text)
    questions["_raw_text"]    = text

    return questions


def parse_model_answer_text(text: str) -> dict:
    questions = _parse_structure(text)
    if not questions:
        questions = {
            1: {
                "answer":   text.strip(),
                "marks":    10,
                "keywords": _extract_keywords(text),
            }
        }
    total = sum(q.get("marks", 0) for q in questions.values()
                if isinstance(q, dict))
    questions["_total_marks"] = total or 10
    questions["_subject"]     = _detect_subject(text)
    return questions


def _extract_pdf_text(path: Path) -> str:
    try:
        import pdfplumber
        with pdfplumber.open(str(path)) as pdf:
            pages = []
            for page in pdf.pages:
                t = page.extract_text(x_tolerance=3, y_tolerance=3)
                if t:
                    pages.append(t)
            return "\n\n".join(pages)
    except ImportError:
        pass

    try:
        import PyPDF2
        text = []
        with open(str(path), "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                t = page.extract_text()
                if t:
                    text.append(t)
        return "\n\n".join(text)
    except ImportError:
        pass

    try:
        import fitz
        doc  = fitz.open(str(path))
        text = []
        for page in doc:
            text.append(page.get_text())
        doc.close()
        return "\n\n".join(text)
    except ImportError:
        raise ImportError(
            "No PDF library found. Install one of:\n"
            "  pip install pdfplumber\n"
            "  pip install PyPDF2\n"
            "  pip install pymupdf"
        )


def _parse_structure(text: str) -> dict:
    for parser in [
        _parse_format_explicit_marks,
        _parse_format_question_answer_blocks,
        _parse_format_numbered_list,
    ]:
        result = parser(text)
        if result:
            return result
    return {}


def _parse_format_explicit_marks(text: str) -> dict:
    pattern = re.compile(
        r'(?:^|\n)\s*'
        r'[Qq](?:uestion)?\.?\s*(\d{1,2})'          
        r'\s*'
        r'(?:'
        r'\((\d+)\s*marks?\)'                         
        r'|\[(\d+)\]'                                 
        r'|[-–:]\s*(\d+)\s*marks?'                    
        r')?',
        re.MULTILINE | re.IGNORECASE
    )

    matches = list(pattern.finditer(text))
    if not matches:
        return {}

    questions = {}
    for i, m in enumerate(matches):
        q_num  = int(m.group(1))
        marks  = int(next((g for g in m.groups()[1:] if g), 0) or 0)
        start  = m.end()
        end    = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        answer = text[start:end].strip()
        answer = re.sub(r'^[Aa]nswer\s*:\s*', '', answer).strip()

        questions[q_num] = {
            "answer":   answer,
            "marks":    marks or _guess_marks(answer),
            "keywords": _extract_keywords(answer),
        }

    return questions if len(questions) >= 2 else {}


def _parse_format_question_answer_blocks(text: str) -> dict:
    block_pattern = re.compile(
        r'[Qq]uestion\s+(\d{1,2})\s*[:\-–]?\s*\n'
        r'(.*?)\n'
        r'[Aa]nswer\s*[:\-–]?\s*\n'
        r'(.*?)'
        r'(?=(?:[Qq]uestion\s+\d|\Z))',
        re.DOTALL
    )

    questions = {}
    for m in block_pattern.finditer(text):
        q_num  = int(m.group(1))
        answer = m.group(3).strip()
        questions[q_num] = {
            "answer":   answer,
            "marks":    _guess_marks(answer),
            "keywords": _extract_keywords(answer),
        }

    return questions if len(questions) >= 1 else {}


def _parse_format_numbered_list(text: str) -> dict:
    pattern = re.compile(
        r'(?:^|\n)\s*(\d{1,2})\s*[.):\-–]\s+(.+?)(?=\n\s*\d{1,2}\s*[.):\-–]|\Z)',
        re.DOTALL
    )

    questions = {}
    for m in pattern.finditer(text):
        q_num  = int(m.group(1))
        answer = m.group(2).strip()
        if len(answer) < 10:   
            continue
        questions[q_num] = {
            "answer":   answer,
            "marks":    _guess_marks(answer),
            "keywords": _extract_keywords(answer),
        }

    return questions if len(questions) >= 2 else {}


def _guess_marks(answer_text: str) -> int:
    words = len(answer_text.split())
    if words >= 80:  return 10
    if words >= 50:  return 7
    if words >= 30:  return 5
    if words >= 15:  return 3
    return 2


def _extract_keywords(text: str, top_n: int = 10) -> list:
    stop = {
        "the","a","an","is","it","in","of","to","and","or","are","by",
        "for","with","this","that","be","as","at","on","was","were",
        "has","have","had","its","from","used","using","also","can",
        "will","which","when","where","how","what","who","not","but",
    }
    words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
    words = [w for w in words if w not in stop]
    freq  = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    return sorted(freq, key=freq.get, reverse=True)[:top_n]


def _detect_subject(text: str) -> Optional[str]:
    lines = text.strip().splitlines()
    for line in lines[:5]:
        line = line.strip()
        if 10 < len(line) < 80 and not re.match(r'^\d', line):
            return line
    return None