# CrimeVision AI — Forensic Intelligence Platform

**Live Demo:** https://crimevision-ai-1-emnk.onrender.com/

<<<<<<< HEAD
CrimeVision AI is a local-first, full-stack multimodal digital forensics and case intelligence workspace. Investigators can ingest images, video, audio, and documents/logs inside a cryptographic SHA-256/MD5 vault, run offline deterministic forensic analysis, explore evidence correlations in 2D or Three.js 3D link graphs, optionally run cloud AI analysis (Google Gemini & Groq LLM / Whisper / Vision), and export PDF Forensic Dossiers.

> **Note:** On Render's free tier, the first request after inactivity may take ~30–50 seconds to wake up. Click **Launch Interactive Demo Case** on the home screen to explore a pre-loaded investigation in one click.
=======
CrimeVision AI is a local-first, full-stack multimodal digital forensics and case intelligence workspace. It lets investigators ingest images, video, audio, and documents/logs inside a cryptographic SHA-256/MD5 vault, run offline deterministic forensic analysis, correlate clues in an interactive link graph, optionally run Google Gemini multimodal reasoning, and export PDF Forensic Dossiers.

> **Note:** On the first visit after inactivity, the Render free-tier instance may take ~30–50 seconds to wake up. Once loaded, click **Launch Interactive Demo Case** on the home screen to explore a pre-loaded investigation in one click.
>>>>>>> 2a790a3d56677da4c6969c107a8da93fd47abaab

---

## Key Features

- **Case Management & Search:** Create, edit, search, prioritize (`Standard`, `High`, `Critical`), and track cases (`Open`, `Active Analysis`, `Under Review`, `Closed`) in persistent SQLite storage.
- **Cryptographic Integrity & Chain of Custody:**
<<<<<<< HEAD
  - Automatic SHA-256 and MD5 hashing at ingestion with duplicate-file detection.
  - Append-only, SHA-256 hash-chained `audit_log` and batch on-disk integrity verification.
- **Offline Deterministic Forensics (No API Key Required):**
  - **Images:** EXIF/GPS extraction, editing-software detection, Laplacian sharpness, Error Level Analysis (ELA) tampering heatmaps, high-pass noise residual & LSB bit-plane inspection, and OpenCV salient scene region boxes & captions.
  - **Video:** Codec/FPS/duration inspection, keyframe extraction, and motion-delta peak detection with seekable playback.
  - **Audio:** Stream metadata inspection and interactive clickable waveform + spectrogram visualization.
  - **Documents & Logs:** Text/hex preview and automated extraction of emails, IPv4 addresses, URLs, phone numbers, coordinates, ISO dates, hashes, and currency amounts.
- **Interactive 2D & Three.js 3D Link Graph:**
  - Switch between a 2D force-directed Canvas graph and an interactive **Three.js 3D** evidence/entity network (orbit, zoom, click-to-inspect).
- **Cloud AI Engines (Optional — Gemini & Groq):**
  - **Google Gemini (`google-genai`):** Multimodal evidence analysis, object/scene analysis, crime classification, and grounded case chat (`GEMINI_API_KEY`).
  - **Groq API (`GROQ_API_KEY`):** Fast Groq LLM crime classification & case chat (`llama-3.3-70b-versatile`), Groq Whisper audio transcription (`whisper-large-v3-turbo`), and Groq Vision image captioning & object detection (`meta-llama/llama-4-scout-17b-16e-instruct`).
- **Court-Ready Exports:**
  - PDF Forensic Dossier (`/api/cases/{id}/report`) and full JSON Forensic Manifest (`/api/cases/{id}/bundle`).
=======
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
>>>>>>> 2a790a3d56677da4c6969c107a8da93fd47abaab

---

## Tech Stack

<<<<<<< HEAD
- **Python 3.10+** → https://www.python.org
- **FastAPI** & **Uvicorn** → https://fastapi.tiangolo.com | https://www.uvicorn.org
- **OpenCV (`opencv-python-headless`)**, **Pillow**, **NumPy** → https://opencv.org | https://python-pillow.org | https://numpy.org
- **SQLite** & **ReportLab** → https://www.sqlite.org | https://www.reportlab.com
- **Google Gemini (`google-genai`)** & **Groq API (LLM, Whisper, Vision)** → https://ai.google.dev | https://groq.com
- **Three.js** (3D Link Graph) & **HTML5 Canvas** → https://threejs.org
- **Render** (Hosting) → https://render.com
=======
- **Backend:** Python 3.10+, FastAPI, Uvicorn, SQLite
- **Forensics & Media Processing:** OpenCV (`opencv-python-headless`), Pillow, NumPy, ReportLab
- **AI (Optional):** Google GenAI SDK (`google-genai`)
- **Frontend:** Vanilla HTML, CSS, and JavaScript (`CrimeVision_AI/static/`)
>>>>>>> 2a790a3d56677da4c6969c107a8da93fd47abaab

---

## Run Locally (Windows PowerShell)

```powershell
<<<<<<< HEAD
cd path\to\CrimeVision_AI
=======
git clone <your-repo-url>
cd CrimeVision_AI
>>>>>>> 2a790a3d56677da4c6969c107a8da93fd47abaab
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
<<<<<<< HEAD
- **Optional Environment Variables:** `GEMINI_API_KEY`, `GROQ_API_KEY`, `AI_PROVIDER` (`auto` | `gemini` | `groq`)
=======
- **Optional Environment Variable:** `GEMINI_API_KEY` (to enable cloud Gemini multimodal analysis)
>>>>>>> 2a790a3d56677da4c6969c107a8da93fd47abaab

---

## Forensic Safeguards

- AI outputs, ELA heatmaps, and extracted EXIF timestamps are **unverified investigative leads**, never proof of authenticity, identity, guilt, or a certified timeline.
- Do not use this prototype as the sole repository for evidence in an active legal proceeding; maintain read-only originals in an approved evidence management system.
