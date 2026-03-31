"""
test_ocr_only.py
----------------
Run ONLY the OCR on your image and print what each engine+variant reads.
Use this to find which combination gives the best result.

Usage:
    python test_ocr_only.py --image uploads/sample1.jpg
    python test_ocr_only.py --image uploads/sample1.jpg --save_debug
"""

import cv2
import sys
import re
import argparse
import numpy as np
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image",      default="uploads/sample1.jpg")
    parser.add_argument("--save_debug", action="store_true",
                        help="Save each preprocessed image to disk for visual inspection")
    args = parser.parse_args()

    if not Path(args.image).exists():
        print(f"[Error] Image not found: {args.image}")
        sys.exit(1)

    img = cv2.imread(args.image)
    if img is None:
        print("[Error] Cannot read image.")
        sys.exit(1)

    h, w = img.shape[:2]
    print(f"\nImage: {args.image}  ({w}x{h}px)\n")

    # ── Build preprocessing variants ──────────────────────────────────
    variants = _build_variants(img)

    if args.save_debug:
        import os
        os.makedirs("debug_preprocess", exist_ok=True)
        for name, v_img in variants:
            cv2.imwrite(f"debug_preprocess/{name}.png", v_img)
            print(f"  Saved debug_preprocess/{name}.png")

    # ── Try EasyOCR ───────────────────────────────────────────────────
    print("=" * 60)
    print("EASYOCR RESULTS")
    print("=" * 60)
    try:
        import easyocr
        reader = easyocr.Reader(["en"], gpu=False)
        for name, v_img in variants:
            results = reader.readtext(
                v_img, detail=1, paragraph=False,
                text_threshold=0.3, low_text=0.2,
                canvas_size=2560, mag_ratio=2.0,
                decoder="beamsearch", beamWidth=5,
            )
            text = " ".join(t.strip() for (_, t, _) in results if t.strip())
            wc   = len(re.findall(r'\b[a-zA-Z]{2,}\b', text))
            print(f"\n[{name}]  real_words={wc}")
            print(f"  {text[:200]}")
    except ImportError:
        print("EasyOCR not installed. Run: pip install easyocr")
    except Exception as e:
        print(f"EasyOCR error: {e}")

    # ── Try Tesseract ─────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("TESSERACT RESULTS")
    print("=" * 60)
    try:
        import pytesseract
        import platform
        if platform.system() == "Windows":
            pytesseract.pytesseract.tesseract_cmd = \
                r"C:\Program Files\Tesseract-OCR\tesseract.exe"

        psm_modes = [3, 4, 6, 11]
        for name, v_img in variants:
            for psm in psm_modes:
                try:
                    text = pytesseract.image_to_string(
                        v_img, lang="eng",
                        config=f"--oem 1 --psm {psm}"
                    ).strip()
                    wc = len(re.findall(r'\b[a-zA-Z]{2,}\b', text))
                    if wc > 0:
                        print(f"\n[{name} psm={psm}]  real_words={wc}")
                        print(f"  {text[:200]}")
                except Exception:
                    pass
    except ImportError:
        print("Tesseract not installed.")
        print("Install: https://github.com/UB-Mannheim/tesseract/wiki")
    except Exception as e:
        print(f"Tesseract error: {e}")

    print("\n" + "=" * 60)
    print("DONE — Use the variant with most real_words in ocr.py")
    print("=" * 60)


def _build_variants(img):
    """Return list of (name, preprocessed_image) tuples."""
    h, w = img.shape[:2]
    scale = 2000 / w if w < 2000 else 1.5
    big = cv2.resize(img, (int(w*scale), int(h*scale)), interpolation=cv2.INTER_CUBIC)

    variants = []

    # 1. Original upscaled colour
    variants.append(("1_original_colour", big))

    # 2. Grayscale only
    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    variants.append(("2_grayscale", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)))

    # 3. CLAHE + adaptive threshold
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8,8))
    eq    = clahe.apply(gray)
    blur  = cv2.GaussianBlur(eq, (3,3), 0)
    t3    = cv2.adaptiveThreshold(blur, 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    variants.append(("3_clahe_adaptive", cv2.cvtColor(t3, cv2.COLOR_GRAY2BGR)))

    # 4. Otsu threshold
    _, t4 = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(("4_otsu", cv2.cvtColor(t4, cv2.COLOR_GRAY2BGR)))

    # 5. Sharpen + adaptive
    blur2  = cv2.GaussianBlur(gray, (0,0), 3)
    sharp  = cv2.addWeighted(gray, 2.0, blur2, -1.0, 0)
    t5     = cv2.adaptiveThreshold(sharp, 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    variants.append(("5_sharpen_adaptive", cv2.cvtColor(t5, cv2.COLOR_GRAY2BGR)))

    # 6. Dilated strokes (thickens handwriting)
    inv    = cv2.bitwise_not(t3)
    kernel = np.ones((2,2), np.uint8)
    dil    = cv2.dilate(inv, kernel, iterations=1)
    t6     = cv2.bitwise_not(dil)
    variants.append(("6_dilated", cv2.cvtColor(t6, cv2.COLOR_GRAY2BGR)))

    # 7. High contrast stretch
    p2, p98 = np.percentile(gray, (2, 98))
    stretched = np.clip((gray.astype(float) - p2) / (p98 - p2) * 255, 0, 255).astype(np.uint8)
    blur3 = cv2.GaussianBlur(stretched, (3,3), 0)
    t7    = cv2.adaptiveThreshold(blur3, 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 12)
    variants.append(("7_contrast_stretch", cv2.cvtColor(t7, cv2.COLOR_GRAY2BGR)))

    return variants


if __name__ == "__main__":
    main()
