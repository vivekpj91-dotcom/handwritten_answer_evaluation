
import os
import re
import json
import threading
from pathlib import Path
from typing import Optional, Union
from PIL import Image

from google import genai
from google.genai import types

HARDCODED_GEMINI_API_KEYS = [
    
_gemini_rr_lock = threading.Lock()
_gemini_rr_index = 0


def _load_gemini_api_keys() -> list[str]:
    """
    Load Gemini keys from env with support for multiple keys.

    Supported env vars:
    - GEMINI_API_KEYS="key1,key2,key3"
    - GEMINI_API_KEY="single-key"
    """
    keys = []
    multi_keys = os.getenv("GEMINI_API_KEYS", "")
    if multi_keys.strip():
        keys.extend(part.strip() for part in multi_keys.split(",") if part.strip())

    single_key = os.getenv("GEMINI_API_KEY", "")
    if single_key.strip():
        keys.append(single_key.strip())

    if not keys:
        keys.extend(HARDCODED_GEMINI_API_KEYS)

    deduped = []
    seen = set()
    for key in keys:
        if key in seen:
            continue
        deduped.append(key)
        seen.add(key)
    return deduped


def _gemini_clients() -> list[tuple[str, genai.Client]]:
    clients = []
    for idx, key in enumerate(_load_gemini_api_keys(), 1):
        clients.append((f"key-{idx}", genai.Client(api_key=key)))
    if not clients:
        raise ValueError(
            "No Gemini API key configured. Set GEMINI_API_KEY or GEMINI_API_KEYS."
        )
    return clients


def _ordered_gemini_clients() -> list[tuple[str, genai.Client]]:
    clients = _gemini_clients()
    if len(clients) <= 1:
        return clients

    global _gemini_rr_index
    with _gemini_rr_lock:
        start = _gemini_rr_index % len(clients)
        _gemini_rr_index = (_gemini_rr_index + 1) % len(clients)

    return clients[start:] + clients[:start]


def _is_retryable_gemini_error(exc: Exception) -> bool:
    message = str(exc).lower()
    retryable_markers = (
        "quota",
        "rate limit",
        "resource exhausted",
        "429",
        "503",
        "overloaded",
        "timeout",
        "deadline exceeded",
        "temporarily unavailable",
        "service unavailable",
        "internal error",
    )
    return any(marker in message for marker in retryable_markers)


def _run_with_gemini_key_fallback(operation_name: str, func):
    last_error: Optional[Exception] = None
    errors = []

    ordered_clients = _ordered_gemini_clients()

    for attempt_index, (label, client) in enumerate(ordered_clients):
        try:
            if attempt_index == 0:
                print(f"[Gemini] {operation_name} starting with {label}.")
            elif errors:
                print(f"[Gemini] Retrying {operation_name} with {label}...")
            return func(client)
        except Exception as exc:
            last_error = exc
            errors.append(f"{label}: {exc}")
            print(f"[Gemini] {operation_name} failed on {label}: {exc}")
            if not _is_retryable_gemini_error(exc):
                break

    detail = " | ".join(errors) if errors else "Unknown Gemini error"
    raise RuntimeError(
        f"{operation_name} failed across configured Gemini keys: {detail}"
    ) from last_error


# ══════════════════════════════════════════════════════════════════════
# FEATURE 1: STUDENT ANSWER SHEET OCR
# ══════════════════════════════════════════════════════════════════════

def extract_text(
    image_paths: Union[str, list, Path],
    return_dict: bool = False,
    min_confidence: float = 0.0,
):
    """
    Passes answer sheet images to Gemini 2.5 Flash.
    Returns structured JSON with per-question student answers.
    Handles Part A, Part B, and OR sub-questions automatically.
    """
    if isinstance(image_paths, (str, Path)):
        image_paths = [image_paths]

    system_prompt = """
You are an expert academic transcription AI. Read handwritten engineering exam 
answer sheets and extract answers into strict JSON.

EXAM FORMAT:
- PART A: mandatory questions (Q1–Q6), each answered separately.
- PART B: optional OR sets. The student writes the question number 
  they chose (e.g. "7a", "9b"). They may also write "OR" — ignore that word.
- Sub-questions use formats like: "7. a)", "Q7(a)", "7a", "8 b)", "Q9b".

INSTRUCTIONS:
1. Read handwriting exactly. Fix obvious spelling mistakes in technical words.
2. Map each block of text to its question number (e.g. "1", "7a", "8b").
3. If you see "OR" written on the paper, ignore it — just map the answers 
   that follow to their question number.
4. Output ONLY valid JSON in the exact schema below. No markdown. No backticks.

JSON SCHEMA:
{
  "student_answers": {
    "1":  "full answer text...",
    "2":  "full answer text...",
    "7a": "full answer text...",
    "9b": "full answer text..."
  }
}
"""

    all_answers = {}
    pages_meta  = []

    for page_num, path in enumerate(image_paths, 1):
        if not Path(path).exists():
            raise FileNotFoundError(f"Image not found: {path}")

        img = Image.open(str(path))
        print(f"[OCR] Page {page_num} → Gemini Vision…")

        try:
            response = _run_with_gemini_key_fallback(
                operation_name=f"OCR page {page_num}",
                func=lambda client: client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=[system_prompt, img],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    )
                ),
            )
            raw       = _strip_markdown_json(response.text or "")
            page_data = json.loads(raw)

            for q_num, ans_text in page_data.get("student_answers", {}).items():
                key = str(q_num).strip().lower()
                if key in all_answers:
                    all_answers[key] += " " + str(ans_text)
                else:
                    all_answers[key] = str(ans_text)

            pages_meta.append({"page": page_num, "status": "ok"})

        except json.JSONDecodeError as e:
            raw_preview = (response.text or "")[:200]
            print(f"[OCR] JSON parse error p{page_num}: {e} | raw: {raw_preview}")
            pages_meta.append({"page": page_num, "status": f"json_error: {e}"})
        except Exception as e:
            print(f"[OCR] Error p{page_num}: {e}")
            pages_meta.append({"page": page_num, "status": f"error: {e}"})

    final_json   = json.dumps({"student_answers": all_answers})
    pure_text    = " ".join(str(v) for v in all_answers.values())
    word_count   = len(re.findall(r'\b[a-zA-Z]{2,}\b', pure_text))

    result = {
        "text":       final_json,
        "confidence": 99.0,
        "word_count": word_count,
        "pages":      pages_meta,
        "raw":        final_json,
    }
    return result if return_dict else final_json


def extract_questions_from_text(text: str) -> dict:
    """
    Parses the JSON string returned by Gemini OCR into
    {question_key: answer_text} dict with lowercase string keys.
    """
    try:
        data = json.loads(_strip_markdown_json(text))
        answers = data.get("student_answers", data)
        return {str(k).strip().lower(): str(v) for k, v in answers.items()
                if not str(k).startswith("_")}
    except (json.JSONDecodeError, TypeError):
        print("[OCR] extract_questions_from_text: not valid JSON.")
        return {}


# ══════════════════════════════════════════════════════════════════════
# FEATURE 2: RAG ANSWER KEY GENERATOR  (with OR group support)
# ══════════════════════════════════════════════════════════════════════

def generate_custom_answer_key(question_paper_path: str, notes_pdf_path: str) -> dict:
    """
    Generates a structured answer key by reading the question paper and
    module notes through Gemini.
    """
    paper_p = Path(question_paper_path)
    notes_p = Path(notes_pdf_path)

    for p, label in [(paper_p, "Question paper"), (notes_p, "Module notes")]:
        if not p.exists():
            raise FileNotFoundError(f"{label} not found: {p}")
        size_mb = p.stat().st_size / (1024 * 1024)
        if size_mb > 19:
            raise ValueError(f"{label} is {size_mb:.1f} MB — must be under 19 MB.")

    print(f"[RAG] Uploading: {paper_p.name} + {notes_p.name}")
    uploaded_notes = None
    uploaded_paper = None

    try:
        # FIX: Removed display_name kwargs for SDK compatibility
        active_client, uploaded_notes, uploaded_paper = _run_with_gemini_key_fallback(
            operation_name="RAG file upload",
            func=lambda client: (
                client,
                client.files.upload(file=str(notes_p)),
                client.files.upload(file=str(paper_p)),
            ),
        )

        system_prompt = """
You are a strict Computer Science Professor generating an exam answer key.
You have been given:
  1. A Question Paper  (with mark allocations for each question).
  2. Module Notes/Syllabus (authoritative source for answers).

CRITICAL RULES ABOUT OR QUESTIONS:
- In Indian engineering exams, PART B contains OR alternatives.
- e.g. "Q7a (10m) + Q7b (6m)  OR  Q8a (10m) + Q8b (6m)" is ONE group.
- The student answers EITHER the Q7 set OR the Q8 set — NOT both.
- The maximum marks for that OR group = the marks of ONE set (16m here), NOT the sum of all alternatives (which would wrongly be 32m).
- You MUST group OR alternatives together under the same "or_group".

ANSWERING RULES:
- Answers MUST be grounded in the provided Module Notes only.
- Keep every ideal_answer concise and teacher-friendly, not textbook-like.
- 2 to 3 marks: 1 to 2 lines max.
- 4 to 6 marks: 2 to 4 lines max.
- 8 to 10 marks: 4 to 6 lines max.
- Add marking_points as short concepts a teacher can award marks for.
- Each marking point should be a crisp point, not a long sentence.
- Extract 4–8 specific keywords per question from your concise ideal answer.
- For sub-questions, use keys like "7a", "7b", "8a", "8b", "9a", "10b".

OUTPUT: ONLY valid JSON using exactly this schema. No markdown. No backticks.

{
  "paper_info": {
    "total_marks": <integer — Part A total + one set per OR group>,
    "subject": "<subject name from paper header>"
  },
  "parts": {
    "A": {
      "instruction": "Answer all questions",
      "questions": {
        "1": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": ["kw1","kw2"]},
        "2": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": ["kw1","kw2"]}
      }
    },
    "B": {
      "instruction": "Answer any one full set per OR group",
      "or_groups": [
        {
          "group_id": 1,
          "max_marks": <int — marks for ONE set, e.g. 16>,
          "sets": {
            "A": {
              "questions": {
                "7a": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": [...]},
                "7b": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": [...]}
              }
            },
            "B": {
              "questions": {
                "8a": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": [...]},
                "8b": {"marks": <int>, "ideal_answer": "<concise answer>", "marking_points": ["point 1","point 2"], "keywords": [...]}
              }
            }
          }
        }
      ]
    }
  }
}

VERIFICATION CHECK (do this before outputting):
  total_marks = Part_A_sum + sum(group["max_marks"] for each OR group)
  This must equal the Total Marks stated on the question paper.
"""

        print("[RAG] Generating answer key…")
        response = active_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[uploaded_notes, uploaded_paper, system_prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            )
        )

        raw = response.text or ""
        if not raw.strip():
            raise ValueError(
                "Gemini returned an empty response. "
                "PDFs may be scanned images (not text-based). "
                "Convert scanned PDFs with OCR before uploading."
            )

        clean = _strip_markdown_json(raw)
        try:
            result = json.loads(clean)
        except json.JSONDecodeError as e:
            match = re.search(r'\{.*"paper_info".*\}', clean, re.DOTALL)
            if match:
                result = json.loads(match.group(0))
            else:
                raise ValueError(
                    f"Gemini did not return valid JSON. Error: {e}. "
                    f"First 300 chars: {raw[:300]}"
                )

        if "parts" not in result:
            raise ValueError(
                f"Response missing 'parts' field. Got keys: {list(result.keys())}. "
                "Ensure the question paper has clear question numbers and mark allocations."
            )

        result = _normalise_answer_key(result)
        result = _verify_and_fix_totals(result)

        q_count = _count_questions(result)
        print(f"[RAG] Generated key: {q_count} questions, {result.get('paper_info',{}).get('total_marks','?')} total marks.")
        return result

    finally:
        print("[RAG] Cleaning up Gemini cloud storage…")
        cleanup_client = locals().get("active_client")
        for f in [uploaded_notes, uploaded_paper]:
            if f and cleanup_client:
                try:
                    cleanup_client.files.delete(name=f.name)
                except Exception as e:
                    print(f"[RAG] Warning: could not delete file: {e}")


def _verify_and_fix_totals(result: dict) -> dict:
    """
    Recalculate total_marks from the actual question marks in the schema.
    Corrects Gemini if it over-counted OR group marks.
    """
    try:
        parts      = result.get("parts", {})
        paper_info = result.setdefault("paper_info", {})

        part_a_total = sum(
            q.get("marks", 0)
            for q in parts.get("A", {}).get("questions", {}).values()
            if isinstance(q, dict)
        )

        part_b_total = 0
        for group in parts.get("B", {}).get("or_groups", []):
            gmax = group.get("max_marks", 0)
            if not gmax:
                sets   = group.get("sets", {})
                first  = next(iter(sets.values()), {})
                gmax   = sum(q.get("marks", 0) for q in first.get("questions", {}).values()
                             if isinstance(q, dict))
                group["max_marks"] = gmax
            part_b_total += gmax

        correct_total = part_a_total + part_b_total
        stated_total  = paper_info.get("total_marks", 0)

        if stated_total != correct_total:
            print(f"[RAG] Correcting total_marks: {stated_total} → {correct_total} "
                  f"(Part A={part_a_total} + Part B={part_b_total})")
            paper_info["total_marks"] = correct_total

    except Exception as e:
        print(f"[RAG] Warning during total verification: {e}")

    return result


def _count_questions(result: dict) -> int:
    """Count total number of questions in the answer key."""
    n = 0
    parts = result.get("parts", {})
    n += len(parts.get("A", {}).get("questions", {}))
    for group in parts.get("B", {}).get("or_groups", []):
        for s in group.get("sets", {}).values():
            n += len(s.get("questions", {}))
    return n


def _normalise_answer_key(result: dict) -> dict:
    """Keep generated keys concise and easy to mark manually."""
    try:
        parts = result.get("parts", {})
        for q_data in parts.get("A", {}).get("questions", {}).values():
            _normalise_question_block(q_data)
        for group in parts.get("B", {}).get("or_groups", []):
            if not isinstance(group, dict):
                continue
            for set_data in group.get("sets", {}).values():
                if not isinstance(set_data, dict):
                    continue
                for q_data in set_data.get("questions", {}).values():
                    _normalise_question_block(q_data)
    except Exception as e:
        print(f"[RAG] Warning during answer-key normalization: {e}")
    return result


def _normalise_question_block(q_data: dict) -> None:
    if not isinstance(q_data, dict):
        return

    marks = int(q_data.get("marks", 0) or 0)
    answer_text = str(q_data.get("ideal_answer", "") or q_data.get("answer", "") or "").strip()
    keywords = q_data.get("keywords") or []
    if not isinstance(keywords, list):
        keywords = []

    max_sentences = 2 if marks <= 3 else 4 if marks <= 6 else 6
    max_chars = 240 if marks <= 3 else 420 if marks <= 6 else 650
    q_data["ideal_answer"] = _truncate_sentences(answer_text, max_sentences, max_chars)

    raw_points = q_data.get("marking_points") or []
    if not isinstance(raw_points, list):
        raw_points = []

    target_points = 2 if marks <= 3 else 4 if marks <= 6 else 6
    candidate_points = [_clean_point(p) for p in raw_points if str(p).strip()]
    if len(candidate_points) < target_points:
        candidate_points.extend(_derive_marking_points(q_data["ideal_answer"]))
    if len(candidate_points) < target_points:
        candidate_points.extend(_clean_point(k) for k in keywords if str(k).strip())

    final_points = []
    seen = set()
    for point in candidate_points:
        norm = point.lower()
        if not point or norm in seen:
            continue
        final_points.append(point)
        seen.add(norm)
        if len(final_points) >= target_points:
            break

    q_data["marking_points"] = final_points
    q_data["keywords"] = [str(k).strip() for k in keywords if str(k).strip()][:8]


def _truncate_sentences(text: str, max_sentences: int, max_chars: int) -> str:
    text = re.sub(r'\s+', ' ', (text or '').strip())
    if not text:
        return ""

    sentences = re.split(r'(?<=[.!?])\s+', text)
    selected = []
    current_len = 0
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        extra = len(sentence) + (1 if selected else 0)
        if selected and current_len + extra > max_chars:
            break
        selected.append(sentence)
        current_len += extra
        if len(selected) >= max_sentences:
            break

    concise = " ".join(selected).strip()
    if concise:
        return concise
    return text[:max_chars].rstrip() + ("..." if len(text) > max_chars else "")


def _derive_marking_points(text: str) -> list:
    points = []
    for sentence in re.split(r'(?<=[.!?])\s+|;\s*', text or ""):
        point = _clean_point(sentence)
        if point:
            points.append(point)
    return points


def _clean_point(text: str) -> str:
    text = re.sub(r'^[\-\u2022\d.)\s]+', '', str(text or '').strip())
    text = re.sub(r'\s+', ' ', text)
    text = text.rstrip('.;:,')
    return text[:140].strip()


# ══════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════

def _strip_markdown_json(text: str) -> str:
    """Remove ```json ... ``` or ``` ... ``` wrappers."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```\s*$', '', text)
    return text.strip()


def _clean(text: str) -> str:
    """Kept for backward compatibility."""
    if not text:
        return ""
    return re.sub(r'[ \t]+', ' ', text).strip()
