# CrimeVision AI — Intelligent Multimodal Forensic Analysis Platform

**Live Demo:** https://crimevision-ai-1-emnk.onrender.com/

CrimeVision AI is a local-first, full-stack multimodal digital forensics and case intelligence workspace. Investigators can ingest images, video, audio, and documents/logs inside a cryptographic SHA-256/MD5 vault, run offline deterministic forensic analysis, explore evidence correlations in 2D or Three.js 3D link graphs, run cloud AI (Google Gemini & Groq LLM / Whisper / Vision) or optional local PyTorch ML models (RT-DETR, BLIP, Whisper-base), and export PDF Forensic Dossiers.

> **Note:** On Render's free tier, the first request after inactivity may take ~30–50 seconds to wake up. Click **Launch Interactive Demo Case** on the home screen to explore a pre-loaded investigation in one click.

---

## Key Features

- **Case Management & Search:** Create, edit, search, prioritize (`Standard`, `High`, `Critical`), and track cases (`Open`, `Active Analysis`, `Under Review`, `Closed`) in persistent SQLite storage.
- **Cryptographic Integrity & Chain of Custody:**
  - Automatic SHA-256 and MD5 hashing at ingestion with duplicate-file detection.
  - Append-only, SHA-256 hash-chained `audit_log` and batch on-disk integrity verification.
- **Image Analysis Module:**
  - EXIF/GPS extraction, editing-software detection, Laplacian sharpness, Error Level Analysis (ELA) tampering heatmaps, noise residual & LSB bit-plane inspection.
  - 4-tile summary (`Objects`, `Persons`, `Weapons`, `Location`), scene descriptions/captions, and 3 AI scenario hypotheses (via Gemini/Groq Vision, OpenCV, or optional local RT-DETR + BLIP).
- **Audio Analysis Module:**
  - Interactive clickable waveform & STFT spectrogram visualization.
  - Multilingual transcription (English, Hindi, Telugu, French, etc.) via Groq Whisper (`whisper-large-v3-turbo`) or optional local Transformers Whisper-base, plus tabbed **English / Hindi / Telugu / French** translations (`/api/cases/{id}/evidence/{eid}/translate`).
  - Location inference (`Road / Street`, `Bedroom / Residential`, `Warehouse / Industrial`, `Office / Commercial`), Who/Where/When/Suspect cues, and automated audio event timeline.
- **Video Analysis & Timeline Generation:**
  - Codec/FPS/duration inspection, keyframe extraction, second-by-second motion-delta event timelines (`MM:SS`), and crime type classification.
- **Multimodal Fusion, 3D Visualization & Intelligence:**
  - Unified forensic timeline fusing case anchors, EXIF timestamps, video actions, audio events, ingestion records, and investigator notes, plus Cross-Modal Consistency checks.
  - Interactive **2D Canvas** and **Three.js 3D** Link Graph connecting cases, evidence, devices, software, GPS points, tags, and extracted entities.
  - Grounded case-wide AI Assistant and per-evidence **Ask AI about this Evidence** (`/api/cases/{id}/evidence/{eid}/ask`).
- **Court-Ready Exports & Automated Tests:**
  - PDF Forensic Dossier (`/api/cases/{id}/report`) and full JSON Forensic Manifest (`/api/cases/{id}/bundle`).
  - Automated unit & integration test suite in `CrimeVision_AI/tests/test_crimevision.py`.

---

## Tech Stack

### Core & Cloud-Ready Stack (Active on Render)
- **Python 3.9+** (tested on 3.10–3.13) → https://www.python.org
- **FastAPI** & **Uvicorn** (Backend REST API & ASGI server) → https://fastapi.tiangolo.com | https://www.uvicorn.org
- **OpenCV (`opencv-python-headless`)**, **Pillow**, **NumPy** (Image & video forensics) → https://opencv.org | https://python-pillow.org | https://numpy.org
- **Groq LLM API** (`llama-3.3-70b-versatile`, `whisper-large-v3-turbo`, Vision) — Crime classification, reasoning, chat, multilingual Whisper transcription & captioning → https://groq.com
- **Google Gemini (`google-genai`)** (Optional multimodal reasoning & grounded chat) → https://ai.google.dev
- **Three.js** (Interactive 3D Link Graph visualization) & **HTML5 Canvas** → https://threejs.org
- **SQLite** & **ReportLab** (Persistence & PDF forensic reports) → https://www.sqlite.org | https://www.reportlab.com
- **Visual Studio Code** (IDE) → https://code.visualstudio.com

### Optional Local Deep-Learning Stack (`CrimeVision_AI/requirements-ml.txt`)
For GPU or high-RAM local machines (excluded from `requirements.txt` so Render's 512 MB free tier stays fast and crash-free):
- **PyTorch (`torch`, `torchvision`)** → https://pytorch.org
- **RT-DETR (`PekingU/rtdetr_r50vd`)** — Local object detection for people, weapons, and evidence
- **BLIP (`Salesforce/blip-image-captioning-base`)** — Local image captioning
- **Whisper (`openai/whisper-base` via HuggingFace `transformers`)** — Local multilingual audio transcription

---

## Run Locally (Windows PowerShell)

```powershell
cd path\to\CrimeVision_AI
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item CrimeVision_AI\.env.example CrimeVision_AI\.env
python run.py
```

Open `http://127.0.0.1:8000` in your browser.

To also enable local PyTorch / RT-DETR / BLIP / Whisper-base inference on a high-RAM/GPU machine:
```powershell
pip install -r CrimeVision_AI/requirements-ml.txt
# Set ENABLE_LOCAL_ML=1 in CrimeVision_AI\.env
```

---

## Run Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s CrimeVision_AI/tests -v
```

---

## Deploy on Render

- **Runtime:** `Python 3`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
- **Optional Environment Variables:** `GEMINI_API_KEY`, `GROQ_API_KEY`, `AI_PROVIDER` (`auto` | `gemini` | `groq`)

---

## Forensic Safeguards

- AI outputs, ELA heatmaps, and extracted EXIF timestamps are **unverified investigative leads**, never proof of authenticity, identity, guilt, or a certified timeline.
- Do not use this prototype as the sole repository for evidence in an active legal proceeding; maintain read-only originals in an approved evidence management system.
