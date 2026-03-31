"""
test_ocr.py  —  Full evaluation pipeline
"""

import sys, argparse
from utils.ocr import extract_text
from utils.evaluation import evaluate_with_ocr_adjustment
from utils.image_quality import assess_image_quality

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image",  default="WhatsApp Image 2026-03-11 at 10.42.27 AM.jpeg")
    parser.add_argument("--model",  default="model_answer.txt")
    args = parser.parse_args()

    # ── Load model answer ─────────────────────────────────────────────
    try:
        with open(args.model, encoding="utf-8") as f:
            model_answer = f.read().strip()
    except FileNotFoundError:
        print(f"[Error] Model answer not found: {args.model}")
        print("Please create a 'model_answer.txt' file in this folder to compare against.")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f" AUTOMATED ANSWER EVALUATION SYSTEM")
    print(f"{'='*60}")
    print(f" Image : {args.image}")

    # ── Step 1: Image Quality Check ───────────────────────────────────
    print(f"\n[Step 1] Checking image quality...")
    quality = assess_image_quality(args.image)
    print(f" Quality Score: {quality['quality_score']}/100")

    if not quality["is_acceptable"]:
        print("\n[Warning] Proceeding with evaluation but results may be unreliable.")

    # ── Step 2: OCR ───────────────────────────────────────────────────
    print(f"\n[Step 2] Extracting text from image...")
    try:
        ocr = extract_text(args.image, return_dict=True)
    except FileNotFoundError as e:
        print(f"[Error] {e}")
        sys.exit(1)

    student_text  = ocr["text"]
    ocr_conf      = ocr["confidence"]

    print(f"\n OCR Confidence  : {ocr_conf}%")
    print(f" Words Extracted : {ocr['word_count']}")
    print(f"\n --- STUDENT ANSWER (WHAT THE AI READ) ---")
    print(student_text or " (Nothing extracted — check image quality)")

    if not student_text.strip():
        print("\n[Error] OCR returned empty text. Cannot evaluate.")
        sys.exit(0)

    # ── Step 3: Evaluate ──────────────────────────────────────────────
    print(f"\n[Step 3] Evaluating answer...")
    ev = evaluate_with_ocr_adjustment(
        student_answer=student_text,
        model_answer=model_answer,
        ocr_confidence=ocr_conf,
    )

    # ── Step 4: Results ───────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f" EVALUATION RESULTS")
    print(f"{'='*60}")
    print(f"\n{'─'*45}")
    print(f"  {'Component':<25} {'Score':>6} / {'Max':>4}")
    print(f"{'─'*45}")
    print(f"  {'Semantic Similarity':<25} {ev['semantic_score']:>6.2f} / {ev['semantic_max']:.1f}"
          f"   ({ev['similarity']}%)")
    print(f"  {'Word Coverage':<25} {ev['coverage_score']:>6.2f} / {ev['coverage_max']:.1f}"
          f"   ({ev['coverage_pct']}% of model words)")
    print(f"  {'Keyword Match':<25} {ev['keyword_score']:>6.2f} / {ev['keyword_max']:.1f}")
    print(f"{'─'*45}")
    print(f"  {'FINAL SCORE':<25} {ev['final_score']:>6.2f} / {ev['max_score']:.1f}")
    print(f"{'─'*45}")

    print(f"\n Model Words Matched  : {', '.join(sorted(ev['matched_words']))}")
    print(f" Model Words Missing  : {', '.join(sorted(ev['unmatched_words']))}")
    print(f"\n Feedback: {ev['feedback']}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()