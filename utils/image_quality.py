import cv2
import numpy as np
from pathlib import Path


def assess_image_quality(image_path: str) -> dict:
    if not Path(image_path).exists():
        return _err(f"Image not found: {image_path}")

    img = cv2.imread(str(image_path))
    if img is None:
        return _err("Cannot read image — check format (jpg/png/bmp/webp).")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape

    sharpness  = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast   = float(np.std(gray))

    blurred    = cv2.GaussianBlur(gray, (5, 5), 0)
    noise      = float(np.mean(np.abs(gray.astype(np.float32) - blurred.astype(np.float32))))

    _, thresh     = cv2.threshold(gray, 90, 255, cv2.THRESH_BINARY)
    text_density  = float(np.sum(thresh == 0) / thresh.size * 100)

    min_dim       = min(h, w)
    resolution_ok = min_dim >= 480   

    issues, tips = [], set()

    if sharpness < 80:
        issues.append("Image is blurry")
        tips.add("Hold steady or use a scanner for sharper images.")

    if min_dim < 480:
        issues.append(f"Very low resolution ({w}x{h}px)")
        tips.add("Use a higher resolution setting (at least 1200×900px).")

    if brightness < 90:
        issues.append("Image is too dark")
        tips.add("Photograph near a window or use flash.")

    if brightness > 225:
        issues.append("Image is overexposed")
        tips.add("Reduce flash or step away from direct light.")

    if contrast < 25:
        issues.append("Low contrast — text may not stand out")
        tips.add("Use dark pen on white paper for best contrast.")

    if noise > 18:
        issues.append("High noise level")
        tips.add("Clean the camera lens and keep the phone still.")

    if text_density < 1.0:
        issues.append("Very little text detected — image may be blank or too light")
        tips.add("Ensure writing is dark and clearly visible.")

    if text_density > 55:
        issues.append("Image very dark — shadows may be present")
        tips.add("Avoid shadows: photograph under even lighting.")

    score = int(
        min(sharpness, 500) / 500 * 35 +
        max(0, 1 - abs(brightness - 155) / 155) * 25 +
        min(contrast, 80) / 80 * 20 +
        max(0, 1 - noise / 25) * 10 +
        (10 if resolution_ok else 0)
    )
    score = max(0, min(100, score))

    return {
        "quality_score":  score,
        "is_acceptable":  score >= 45 and len(issues) <= 2,
        "sharpness":      round(sharpness, 1),
        "brightness":     round(brightness, 1),
        "contrast":       round(contrast, 1),
        "noise":          round(noise, 1),
        "text_density":   round(text_density, 1),
        "resolution":     f"{w}x{h}",
        "issues":         issues,
        "tips":           sorted(tips),
    }


def _err(msg: str) -> dict:
    return {
        "quality_score": 0, "is_acceptable": False,
        "sharpness": 0, "brightness": 0, "contrast": 0,
        "noise": 0, "text_density": 0, "resolution": "N/A",
        "issues": [msg], "tips": [],
    }