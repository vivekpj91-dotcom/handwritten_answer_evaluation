# Automated Answer Evaluation System

Mobile-based handwritten answer sheet evaluation using OCR + NLP.

---

## Folder Structure

```
answer_evaluation_system/
│
├── uploads/               ← Put your answer sheet images here
│   └── sample1.jpg
│
├── utils/
│   ├── __init__.py
│   ├── preprocess.py      ← OpenCV image preprocessing
│   ├── ocr.py             ← EasyOCR text extraction
│   └── evaluation.py      ← SBERT scoring + keyword detection
│
├── app.py                 ← Flask REST API
├── test_ocr.py            ← CLI test script
├── model_answer.txt       ← Reference answer
├── requirements.txt
└── README.md
```

---

## Setup

```bash
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # Mac/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Download TextBlob corpora (one-time)
python -m textblob.download_corpora
```

### Gemini API Keys

The OCR and answer-key generation flow now supports multiple Gemini keys.

```powershell
$env:GEMINI_API_KEYS="key1,key2,key3"
```

You can also keep using a single key:

```powershell
$env:GEMINI_API_KEY="your-key"
```

When multiple keys are configured, the app retries OCR/RAG requests on the next
key if the current one hits quota or a retryable API error.

---

## Run Test Script

```bash
# Default (uses uploads/sample1.jpg)
python test_ocr.py

# Custom image
python test_ocr.py --image uploads/my_sheet.jpg

# Custom model answer
python test_ocr.py --image uploads/my_sheet.jpg --model model_answer.txt
```

### Example Output

```
[Pipeline] Processing image: uploads/sample1.jpg
[OCR] Confidence   : 87.3%
[OCR] Words found  : 42

============================================================
STUDENT ANSWER:
============================================================
Digital image processing is the technique of processing
digital images using a computer. It improves image quality
and extracts useful information.

============================================================
EVALUATION:
============================================================

Semantic Similarity : 91.2%
Semantic Score      : 6.38 / 7.0
Keyword Score       : 2.5 / 3.0

────────────────────────────────────────
FINAL SCORE         : 8.88 / 10
────────────────────────────────────────

Keywords Found (5/6):
  [+] digital image processing
  [+] computer
  [+] image quality
  [+] medical imaging
  [+] satellite imaging

Missing Keywords:
  [-] industrial inspection

Feedback: Good answer. The key concepts are covered well.
          Consider including: industrial inspection.
```

---

## Run Flask API

```bash
python app.py
```

### API Endpoints

**POST /evaluate** — Submit answer sheet image

```bash
curl -X POST \
  -F "image=@uploads/sample1.jpg" \
  http://localhost:5000/evaluate
```

With custom keywords:
```bash
curl -X POST \
  -F "image=@uploads/sample1.jpg" \
  -F "keywords=digital image processing,computer,noise removal" \
  http://localhost:5000/evaluate
```

**GET /health** — Check API status

```bash
curl http://localhost:5000/health
```

---

## Scoring Formula

| Component        | Weight |
|------------------|--------|
| Semantic (SBERT) | 7 marks |
| Keywords         | 3 marks |
| **Total**        | **10 marks** |

```
Semantic Score = cosine_similarity × 7
Keyword Score  = (matched / total) × 3
Final Score    = Semantic Score + Keyword Score
```

---

## Customizing Keywords

Edit `utils/evaluation.py`:

```python
DEFAULT_KEYWORDS = [
    "digital image processing",
    "computer",
    "image quality",
    "medical imaging",
    "satellite imaging",
    "industrial inspection",
]
```

Or pass keywords at runtime via the API `keywords` form field.
