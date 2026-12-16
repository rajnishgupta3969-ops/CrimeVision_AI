# CrimeVision AI — Forensic Intelligence Platform

**Live Demo:** https://crimevision-ai-1-emnk.onrender.com/

CrimeVision AI is a local-first, full-stack multimodal digital forensics and case intelligence workspace. It lets investigators ingest images, video, audio, and documents/logs inside a cryptographic SHA-256/MD5 vault, run offline deterministic forensic analysis, correlate clues in an interactive link graph, optionally run Google Gemini multimodal reasoning, and export PDF Forensic Dossiers.

> **Note:** On the first visit after inactivity, the Render free-tier instance may take ~30–50 seconds to wake up. Once loaded, click **Launch Interactive Demo Case** on the home screen to explore a pre-loaded investigation in one click.

---

## Key Features

- **Case Management & Search:** Create, edit, search, prioritize (`Standard`, `High`, `Critical`), and track cases (`Open`, `Active Analysis`, `Under Review`, `Closed`) in persistent SQLite storage.
- **Cryptographic Integrity & Chain of Custody:**
  - Automatic SHA-256 and MD5 hashing on ingestion with duplicate-file detection.
  - Append-only, SHA-256 hash-chained `audit_log` and batch on-disk integrity verification.
- **Offline Deterministic Forensic Pipeline (No API Key Required):**
  - **Images:** EXIF extraction (device make/model, software tags, timestamps), GPS DMS-to-decimal conversion, editing-software detection, Laplacian sharpness metrics, and Error Level Analysis (ELA) tampering heatmaps.
  - **Video:** Codec/FPS/duration inspection, keyframe extraction, and motion-delta peak detection with seekable playback.
  - **Audio:** Stream metadata inspection and interactive clickable waveform visualization.
  - **Documents & Logs:** Text preview and automated extraction of emails, IPv4 addresses, URLs, phone numbers, coordinates, ISO dates, hashes, and currency amounts.
- **Unified Timeline, Celestial Context & Link Graph:**
  - Merges incident anchors, EXIF timestamps, ingestion times, lunar illumination/sky context, and manual investigator events.
  - Force-directed interactive Link Graph connecting cases, evidence, devices, software, GPS points, tags, and extracted entities.
- **Optional Google Gemini Multimodal Analysis:**
  - Uses `google-genai` (default `gemini-4-hydrogen`) when `GEMINI_API_KEY` is configured for grounded multimodal evidence analysis and case chat.
- **Court-Ready Exports:**
  - PDF Forensic Dossier (`/api/cases/{id}/report`, via ReportLab with pure-Python PDF fallback).
  - Full JSON Forensic Manifest (`/api/cases/{id}/bundle`).

---

## Tech Stack

- **Backend:** Python 3.10+, FastAPI, Uvicorn, SQLite
- **Forensics & Media Processing:** OpenCV (`opencv-python-headless`), Pillow, NumPy, ReportLab
- **AI (Optional):** Google GenAI SDK (`google-genai`)
- **Frontend:** Vanilla HTML, CSS, and JavaScript (`CrimeVision_AI/static/`)

---

## Run Locally (Windows PowerShell)

```powershell
git clone <your-repo-url>
cd CrimeVision_AI
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item CrimeVision_AI\.env.example CrimeVision_AI\.env
python run.py
```

Open `http://127.0.0.1:8000` in your browser.

---

## Deploy on Render

- **Runtime:** `Python 3`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
- **Optional Environment Variable:** `GEMINI_API_KEY` (to enable cloud Gemini multimodal analysis)

---

## Forensic Safeguards

- AI outputs, ELA heatmaps, and extracted EXIF timestamps are **unverified investigative leads**, never proof of authenticity, identity, guilt, or a certified timeline.
- Do not use this prototype as the sole repository for evidence in an active legal proceeding; maintain read-only originals in an approved evidence management system.
