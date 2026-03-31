"""
utils/evaluation.py — OR-Aware Evaluation Engine
--------------------------------------------------
Core fix: evaluate_paper() now handles the new OR-group answer key schema.

OR Resolution Logic:
  For each OR group in Part B, the system determines which set the student 
  answered by comparing total attempted marks:
    - If student answered Q7a+Q7b: they chose Set A → max = 16
    - If student answered Q8a+Q8b: they chose Set B → max = 16
    - If student answered BOTH sets (e.g. copied both): the set with MORE
      total marks attempted is chosen → still max = 16
    - If neither set was answered: 0 for that group

  This ensures the total possible marks is always correct (e.g. 50 for this paper),
  regardless of which OR alternative the student attempted.

Also handles:
  - Legacy flat answer_key format (backward compatible)
  - String question keys ('1', '7a', '8b') from Gemini
  - Integer question keys (from old pdf_parser)
  - SBERT .item() tensor fix
  - found_keywords as list (not dict)
  - Auto keyword extraction from model answer text
"""

import re
from collections import Counter
from typing import Optional
from difflib import SequenceMatcher
from sentence_transformers import SentenceTransformer, util

_model: Optional[SentenceTransformer] = None

def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        print("[Evaluation] Loading SBERT model…")
        _model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        print("[Evaluation] Model loaded.")
    return _model


# ── Question key utilities ─────────────────────────────────────────────

def _parse_q_key(k) -> tuple:
    """'1' → (1,'')  '7a' → (7,'a')  '10b' → (10,'b')  int 7 → (7,'')"""
    m = re.match(r'^(\d+)([a-z]?)$', str(k).strip().lower())
    return (int(m.group(1)), m.group(2)) if m else (999, str(k))

def _is_question_key(k) -> bool:
    if isinstance(k, int): return True
    return bool(re.match(r'^\d+[a-z]?$', str(k).strip().lower()))

def _normalise_key(k) -> str:
    """Normalise to lowercase string: 7 → '7', '7A' → '7a'"""
    return str(k).strip().lower()


# ── Keyword extraction (no predefined lists) ───────────────────────────

_STOP = frozenset({
    "the","a","an","is","it","in","of","to","and","or","are","by",
    "for","with","this","that","be","as","at","on","was","were",
    "has","have","had","its","from","used","using","also","can",
    "will","which","when","where","how","what","who","not","but",
    "such","these","those","they","their","them","into","through",
    "include","includes","involves","process","technique","uses",
    "given","each","every","some","more","than","about","after",
    "before","other","another","first","second","between","both",
    "most","many","often","well","very","however","therefore",
    "thus","hence","since","while","although","because","though",
    "unless","until","whether","either","let","get","put","set",
    "may","must","should","would","could","shall","might","need",
})

def extract_answer_keywords(answer_text: str, top_n: int = 12) -> list:
    if not answer_text or not answer_text.strip():
        return []
    text   = re.sub(r'[^\w\s]', ' ', answer_text.lower())
    tokens = text.split()
    chunks, current = [], []
    for tok in tokens:
        if tok not in _STOP and len(tok) >= 3:
            current.append(tok)
        else:
            if current: chunks.append(tuple(current)); current = []
    if current: chunks.append(tuple(current))
    candidates = []
    for chunk in chunks:
        n = len(chunk)
        if n <= 3: candidates.append(" ".join(chunk))
        else:
            for size in (3, 2):
                for i in range(n - size + 1):
                    candidates.append(" ".join(chunk[i:i+size]))
            if len(chunk[0]) >= 5: candidates.append(chunk[0])
    single = [t for t in tokens if t not in _STOP and len(t) >= 4]
    freq   = Counter(candidates + single)
    def _score(c):
        words = c.split()
        return freq[c] * (sum(len(w) for w in words) / len(words) / 4.0) * (1.5 if len(words) > 1 else 1.0)
    ranked = sorted(freq, key=_score, reverse=True)
    selected, used = [], set()
    for c in ranked:
        new = set(c.split()) - used
        if new: selected.append(c); used |= set(c.split())
        if len(selected) >= top_n: break
    return selected[:top_n]


# ══════════════════════════════════════════════════════════════════════
# OR RESOLUTION
# ══════════════════════════════════════════════════════════════════════

def resolve_or_groups(student_questions: dict, or_groups: list) -> tuple:
    """
    For each OR group, determine which set the student answered.

    Selection logic:
      1. Count total MARKS AVAILABLE for questions the student actually answered
         in each set (not just question count — mark-weighted).
      2. Choose the set with more marks attempted.
      3. Tie → choose Set A.

    Returns:
      selected_model_qs : {q_key: {answer, marks, keywords}} for chosen sets
      group_results     : [{group_id, chosen_set, max_marks, attempted_keys}, ...]
    """
    selected_model_qs = {}
    group_results     = []

    for group in or_groups:
        group_id  = group.get("group_id", "?")
        max_marks = group.get("max_marks", 0)
        sets      = group.get("sets", {})

        best_set_id    = None
        best_attempted = -1

        for set_id, set_data in sets.items():
            set_questions = set_data.get("questions", {})
            # Sum marks for questions the student actually answered
            attempted_marks = sum(
                q.get("marks", 0)
                for q_key, q in set_questions.items()
                if student_questions.get(_normalise_key(q_key), "").strip()
                and isinstance(q, dict)
            )
            if attempted_marks > best_attempted:
                best_attempted = attempted_marks
                best_set_id    = set_id

        # Add chosen set's questions to the evaluation pool
        attempted_keys = []
        if best_set_id and best_attempted > 0:
            chosen_qs = sets[best_set_id].get("questions", {})
            for q_key, q_data in chosen_qs.items():
                nkey = _normalise_key(q_key)
                selected_model_qs[nkey] = q_data
                if student_questions.get(nkey, "").strip():
                    attempted_keys.append(nkey)
        elif sets:
            # Student answered nothing in this group → use Set A for structure
            first_set_qs = next(iter(sets.values())).get("questions", {})
            for q_key, q_data in first_set_qs.items():
                nkey = _normalise_key(q_key)
                selected_model_qs[nkey] = q_data

        group_results.append({
            "group_id":     group_id,
            "chosen_set":   best_set_id or "A",
            "max_marks":    max_marks,
            "attempted_marks": best_attempted if best_attempted > 0 else 0,
            "attempted_keys":  attempted_keys,
        })

        print(f"[Eval] OR group {group_id}: chose Set {best_set_id or 'A'} "
              f"({best_attempted} marks attempted, max={max_marks})")

    return selected_model_qs, group_results


# ══════════════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════════════

def evaluate_paper(
    student_questions: dict,
    model_questions:   dict,
    ocr_confidence:    float = 100.0,
    subject_code:      Optional[str] = None,
) -> dict:
    """
    Evaluate a complete student paper.

    Accepts TWO model_questions formats:
      FORMAT 1 (new — from generate_custom_answer_key):
        {
          "paper_info": {"total_marks": 50, "subject": "..."},
          "parts": {
            "A": {"questions": {"1": {answer, marks, keywords}, ...}},
            "B": {"or_groups": [{group_id, max_marks, sets: {A: {questions}, B: {questions}}}, ...]}
          }
        }

      FORMAT 2 (legacy — from pdf_parser or old RAG):
        {
          "1":  {answer, marks, keywords},
          "7a": {answer, marks, keywords},
          "_total_marks": 50
        }

    OR Resolution (Format 1 only):
      For each OR group, the system selects whichever set the student answered
      more marks worth of. That set's max_marks becomes the ceiling for that group.
    """
    sbert = _get_model()

    # ── Detect format and extract flat question list ───────────────────
    if "parts" in model_questions:
        return _evaluate_new_format(student_questions, model_questions, ocr_confidence, sbert)
    else:
        return _evaluate_legacy_format(student_questions, model_questions, ocr_confidence, sbert)


def _evaluate_new_format(student_qs: dict, model: dict, ocr_conf: float, sbert) -> dict:
    """Handles the new OR-aware schema from generate_custom_answer_key."""
    parts      = model.get("parts", {})
    paper_info = model.get("paper_info", {})

    per_question    = {}
    total_earned    = 0.0
    total_possible  = 0.0   # dynamically computed from actual structure

    # ── PART A: all mandatory questions ───────────────────────────────
    part_a_qs = parts.get("A", {}).get("questions", {})
    for q_key, q_data in part_a_qs.items():
        if not isinstance(q_data, dict): continue
        nkey         = _normalise_key(q_key)
        q_max        = float(q_data.get("marks", 0))
        model_text   = q_data.get("ideal_answer", "") or q_data.get("answer", "")
        q_kws        = q_data.get("keywords") or extract_answer_keywords(model_text)
        student_text = student_qs.get(nkey, "")
        total_possible += q_max

        if not str(student_text).strip():
            per_question[nkey] = _not_attempted(nkey, q_max, q_kws)
            continue

        q_res = _evaluate_single(str(student_text), model_text, q_max, ocr_conf, q_kws, sbert)
        q_res.update({"question_num": nkey, "attempted": True, "part": "A",
                      "earned_marks": q_res["final_score"], "max_marks": q_max})
        per_question[nkey] = q_res
        total_earned      += q_res["final_score"]

    # ── PART B: resolve OR groups ──────────────────────────────────────
    or_groups_def = parts.get("B", {}).get("or_groups", [])

    if or_groups_def:
        chosen_model_qs, group_results = resolve_or_groups(student_qs, or_groups_def)

        # Add each OR group's max_marks to total_possible (not all alternatives)
        for gr in group_results:
            total_possible += gr["max_marks"]

        # Evaluate each chosen question
        for q_key, q_data in chosen_model_qs.items():
            if not isinstance(q_data, dict): continue
            nkey         = _normalise_key(q_key)
            q_max        = float(q_data.get("marks", 0))
            model_text   = q_data.get("ideal_answer", "") or q_data.get("answer", "")
            q_kws        = q_data.get("keywords") or extract_answer_keywords(model_text)
            student_text = student_qs.get(nkey, "")

            # Find which OR group this question belongs to
            group_info = next(
                (gr for gr in group_results if nkey in gr["attempted_keys"] or
                 any(nkey == _normalise_key(k)
                     for g in or_groups_def
                     for s in g.get("sets", {}).values()
                     for k in s.get("questions", {}).keys()
                     if _normalise_key(k) == nkey)),
                {}
            )

            if not str(student_text).strip():
                per_question[nkey] = _not_attempted(nkey, q_max, q_kws, part="B")
                continue

            q_res = _evaluate_single(str(student_text), model_text, q_max, ocr_conf, q_kws, sbert)
            q_res.update({"question_num": nkey, "attempted": True, "part": "B",
                          "earned_marks": q_res["final_score"], "max_marks": q_max,
                          "or_group": group_info.get("group_id", "?"),
                          "chosen_set": group_info.get("chosen_set", "?")})
            per_question[nkey] = q_res
            total_earned      += q_res["final_score"]
    else:
        # No OR groups defined — evaluate flat Part B questions if any
        for q_key, q_data in parts.get("B", {}).get("questions", {}).items():
            if not isinstance(q_data, dict): continue
            nkey         = _normalise_key(q_key)
            q_max        = float(q_data.get("marks", 0))
            model_text   = q_data.get("ideal_answer", "") or q_data.get("answer", "")
            q_kws        = q_data.get("keywords") or extract_answer_keywords(model_text)
            student_text = student_qs.get(nkey, "")
            total_possible += q_max

            if not str(student_text).strip():
                per_question[nkey] = _not_attempted(nkey, q_max, q_kws, part="B")
                continue

            q_res = _evaluate_single(str(student_text), model_text, q_max, ocr_conf, q_kws, sbert)
            q_res.update({"question_num": nkey, "attempted": True, "part": "B",
                          "earned_marks": q_res["final_score"], "max_marks": q_max})
            per_question[nkey] = q_res
            total_earned      += q_res["final_score"]

    # ── Totals ─────────────────────────────────────────────────────────
    # Use paper_info total_marks as the authoritative max (already verified)
    declared_total = paper_info.get("total_marks", total_possible) or total_possible
    final_score    = round(min(total_earned, declared_total), 2)
    attempted      = sum(1 for q in per_question.values() if q.get("attempted"))
    total_qs       = len(per_question)

    return {
        "final_score":     final_score,
        "total_marks":     declared_total,
        "attempted":       attempted,
        "total_questions": total_qs,
        "questions":       per_question,
        "feedback":        _paper_feedback(final_score, declared_total, per_question),
        "ocr_confidence":  ocr_conf,
        "or_groups":       group_results if or_groups_def else [],
    }


def _evaluate_legacy_format(student_qs: dict, model: dict, ocr_conf: float, sbert) -> dict:
    """Handles the flat {q_key: {answer,marks,keywords}} legacy format."""
    question_keys = sorted(
        [k for k in model if _is_question_key(k)],
        key=_parse_q_key
    )
    total_marks = (
        sum(model[k].get("marks", 0) for k in question_keys if isinstance(model[k], dict))
        or model.get("_total_marks", 10)
    )

    if not question_keys:
        student_text = " ".join(str(v) for v in student_qs.values())
        model_text   = model.get("_raw_text", "")
        keywords     = extract_answer_keywords(model_text)
        result       = _evaluate_single(student_text, model_text, total_marks, ocr_conf, keywords, sbert)
        result.update({"questions": {}, "total_marks": total_marks, "attempted": 1, "total_questions": 1})
        return result

    per_question: dict  = {}
    total_earned: float = 0.0
    q_count = len(question_keys)

    for q_key in question_keys:
        model_q = model[q_key]
        if isinstance(model_q, str):
            model_text = model_q
            q_max      = round(total_marks / q_count, 1)
            q_kws      = extract_answer_keywords(model_text)
        else:
            model_text = model_q.get("answer", "") or model_q.get("ideal_answer", "")
            q_max      = float(model_q.get("marks", round(total_marks / q_count, 1)) or round(total_marks / q_count, 1))
            q_kws      = model_q.get("keywords") or extract_answer_keywords(model_text)

        nkey         = _normalise_key(q_key)
        student_text = student_qs.get(nkey, "")

        if not str(student_text).strip():
            per_question[nkey] = _not_attempted(nkey, q_max, q_kws)
            continue

        q_res = _evaluate_single(str(student_text), model_text, q_max, ocr_conf, q_kws, sbert)
        q_res.update({"question_num": nkey, "attempted": True,
                      "earned_marks": q_res["final_score"], "max_marks": q_max})
        per_question[nkey] = q_res
        total_earned      += q_res["final_score"]

    final_score = round(min(total_earned, total_marks), 2)
    attempted   = sum(1 for q in per_question.values() if q.get("attempted"))

    return {
        "final_score":     final_score,
        "total_marks":     total_marks,
        "attempted":       attempted,
        "total_questions": q_count,
        "questions":       per_question,
        "feedback":        _paper_feedback(final_score, total_marks, per_question),
        "ocr_confidence":  ocr_conf,
        "or_groups":       [],
    }


# ── Backward-compatible wrappers ───────────────────────────────────────

def evaluate_answer(
    student_answer: str,
    model_answer:   str,
    keywords:       Optional[list] = None,
    max_marks:      float = 10.0,
    ocr_confidence: float = 100.0,
) -> dict:
    kws    = keywords or extract_answer_keywords(model_answer)
    result = _evaluate_single(student_answer, model_answer, max_marks, ocr_confidence, kws, _get_model())
    result["max_score"] = result["max_marks"] = max_marks
    return result

def evaluate_with_ocr_adjustment(
    student_answer: str,
    model_answer:   str,
    ocr_confidence: float,
    keywords:       Optional[list] = None,
    max_marks:      float = 10.0,
) -> dict:
    return evaluate_answer(student_answer, model_answer, keywords=keywords,
                           max_marks=max_marks, ocr_confidence=ocr_confidence)


# ══════════════════════════════════════════════════════════════════════
# CORE SCORER
# ══════════════════════════════════════════════════════════════════════

def _evaluate_single(
    student_text: str,
    model_text:   str,
    max_marks:    float,
    ocr_conf:     float,
    keywords:     list,
    sbert:        SentenceTransformer,
) -> dict:
    if not student_text or not student_text.strip():
        return _empty_q(max_marks, "Answer not provided.")
    if not model_text or not model_text.strip():
        return _empty_q(max_marks, "Model answer missing.")

    if ocr_conf >= 75:    sem_w, cov_w, kw_w = 0.70, 0.20, 0.10
    elif ocr_conf >= 50:  sem_w, cov_w, kw_w = 0.80, 0.15, 0.05
    else:                 sem_w, cov_w, kw_w = 0.90, 0.07, 0.03

    sem_max = round(max_marks * sem_w, 2)
    cov_max = round(max_marks * cov_w, 2)
    kw_max  = round(max_marks * kw_w,  2)

    s_norm = _normalize(student_text)
    m_norm = _normalize(model_text)

    s_emb      = sbert.encode(s_norm, convert_to_tensor=True)
    m_emb      = sbert.encode(m_norm, convert_to_tensor=True)
    similarity = float(max(0.0, min(1.0, util.cos_sim(s_emb, m_emb).item())))
    sem_score  = round(similarity * sem_max, 2)

    cov_score, cov_pct, matched, unmatched = _word_coverage(s_norm, m_norm, cov_max)

    s_tokens     = s_norm.split()
    found: list  = []
    missing: list= []
    details: dict= {}
    for kw in keywords:
        hit, ratio = _fuzzy_kw(kw, s_norm, s_tokens)
        details[kw] = round(ratio, 2)
        (found if hit else missing).append(kw)

    kw_ratio = len(found) / len(keywords) if keywords else 0
    kw_score = round(min(kw_ratio * kw_max, kw_max), 2)
    final    = round(min(sem_score + cov_score + kw_score, max_marks), 2)

    return {
        "final_score":       final,
        "max_marks":         max_marks,
        "semantic_score":    sem_score,
        "semantic_max":      sem_max,
        "similarity":        round(similarity * 100, 1),
        "coverage_score":    cov_score,
        "coverage_max":      cov_max,
        "coverage_pct":      round(cov_pct * 100, 1),
        "matched_words":     matched,
        "unmatched_words":   unmatched,
        "keyword_score":     kw_score,
        "keyword_max":       kw_max,
        "found_keywords":    found,
        "missing_keywords":  missing,
        "total_keywords":    len(keywords),
        "match_details":     details,
        "feedback":          _question_feedback(similarity, cov_pct, found, missing, final, max_marks),
    }


def _word_coverage(s_text, m_text, max_score):
    m_words = list({w for w in re.findall(r'[a-z]{4,}', m_text) if w not in _STOP})
    s_words = re.findall(r'[a-z]{3,}', s_text)
    if not m_words or not s_words:
        return 0.0, 0.0, [], m_words
    matched, unmatched = [], []
    for mw in m_words:
        thresh = _adaptive_threshold(mw)
        best   = max((SequenceMatcher(None, mw, sw).ratio() for sw in s_words), default=0.0)
        (matched if best >= thresh else unmatched).append(mw)
    ratio = len(matched) / len(m_words)
    return round(min(ratio * max_score, max_score), 2), ratio, matched, unmatched

def _fuzzy_kw(keyword, s_text, s_tokens):
    kw_norm   = _normalize(keyword)
    kw_tokens = kw_norm.split()
    n         = len(kw_tokens)
    thresh    = _adaptive_threshold(kw_norm)
    if kw_norm in s_text: return True, 1.0
    best = 0.0
    if n == 1:
        for sw in s_tokens:
            r = SequenceMatcher(None, kw_norm, sw).ratio()
            if r > best: best = r
            if r >= thresh: return True, r
    else:
        for i in range(max(1, len(s_tokens) - n + 1)):
            window = " ".join(s_tokens[i:i+n])
            r = SequenceMatcher(None, kw_norm, window).ratio()
            if r > best: best = r
            if r >= thresh: return True, r
        per = [max((SequenceMatcher(None, kt, sw).ratio() for sw in s_tokens), default=0.0) for kt in kw_tokens]
        avg = sum(per) / len(per)
        if avg > best: best = avg
        if avg >= thresh: return True, avg
    return False, best

def _adaptive_threshold(word):
    n = len(word.replace(" ", ""))
    if n <= 4: return 0.65
    if n <= 6: return 0.72
    return 0.78

def _normalize(text):
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


# ── Feedback ───────────────────────────────────────────────────────────

def _question_feedback(similarity, coverage, found, missing, score, max_marks):
    pct = score / max_marks if max_marks else 0
    if pct >= 0.85:   msg = "Excellent answer."
    elif pct >= 0.70: msg = "Good answer — key concepts covered."
    elif pct >= 0.50: msg = "Partial answer — some concepts missing."
    elif pct >= 0.30: msg = "Basic attempt — several concepts missing."
    else:             msg = "Needs significant improvement."
    if missing: msg += f" Include: {', '.join(missing[:3])}."
    if coverage < 0.35 and similarity < 0.45:
        msg += " (OCR quality may have affected this score.)"
    return msg

def _paper_feedback(total, max_total, per_q):
    pct         = total / max_total if max_total else 0
    unattempted = [str(k) for k, v in per_q.items() if not v.get("attempted")]
    if pct >= 0.85:   base = "Excellent performance overall."
    elif pct >= 0.70: base = "Good performance. Review weak areas."
    elif pct >= 0.50: base = "Average performance. More practice needed."
    else:             base = "Below average. Significant revision required."
    if unattempted:
        base += f" Questions not attempted: {', '.join(unattempted)}."
    return base


# ── Helpers ────────────────────────────────────────────────────────────

def _not_attempted(q_key, q_max, q_kws, part="A"):
    return {
        "question_num":    q_key,
        "max_marks":       q_max,
        "earned_marks":    0.0,
        "final_score":     0.0,
        "attempted":       False,
        "part":            part,
        "feedback":        "Question not attempted.",
        "similarity":      0.0,
        "coverage_pct":    0.0,
        "found_keywords":  [],
        "missing_keywords":q_kws[:5],
    }

def _empty_q(max_marks, reason=""):
    return {
        "final_score": 0.0,      "max_marks":    max_marks,
        "semantic_score": 0.0,   "semantic_max": round(max_marks * 0.7, 2),
        "similarity": 0.0,
        "coverage_score": 0.0,   "coverage_max": round(max_marks * 0.2, 2),
        "coverage_pct": 0.0,
        "matched_words": [],      "unmatched_words": [],
        "keyword_score": 0.0,    "keyword_max":  round(max_marks * 0.1, 2),
        "found_keywords": [],     "missing_keywords": [],
        "total_keywords": 0,      "match_details": {},
        "feedback": reason,
    }