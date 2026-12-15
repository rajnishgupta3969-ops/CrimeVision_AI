# CrimeVision AI — Multimodal Forensic Intelligence Platform

A local-first, full-stack digital forensic workspace for ingesting multimodal evidence (images, video, audio, and documents/logs), verifying cryptographic integrity (SHA-256 / MD5 + hash-chained custody log), running local deterministic forensics (EXIF/GPS, ELA tampering heatmaps, video keyframes & motion spikes, audio waveforms, entity extraction), correlating entities in an interactive Link Graph, optionally running Google Gemini multimodal analysis, and exporting a PDF Forensic Dossier or JSON Manifest.

## Core Capabilities
- **Case Management & Search**: Create, edit, prioritize (`Standard`, `High`, `Critical`), track status (`Open`, `Active Analysis`, `Under Review`, `Closed`), search, and filter cases in persistent SQLite storage.
- **Cryptographic Integrity & Chain of Custody**:
  - Automatic SHA-256 and MD5 hashing at ingestion.
  - Duplicate file detection across evidence items.
  - Batch integrity audit verifying on-disk file hashes and the append-only, SHA-256 hash-chained `audit_log`.
- **Local Deterministic Forensic Pipeline (Works 100% Offline)**:
  - **Images**: EXIF extraction (device make/model, software tags, timestamps), GPS DMS-to-decimal conversion with map links, metadata-strip & editing-software detection, Laplacian sharpness metrics, and Error Level Analysis (ELA) heatmap generation.
  - **Video**: Codec/FPS/duration inspection, representative keyframe extraction, and motion-delta peak detection with click-to-seek playback.
  - **Audio**: Stream metadata inspection and interactive clickable waveform visualization.
  - **Documents & Logs (`.pdf`, `.txt`, `.csv`, `.json`, `.log`, `.md`, `.xml`, `.html`)**: Text preview and automated extraction of emails, IPv4 addresses, URLs, phone numbers, coordinates, ISO dates, hashes, and currency amounts.
- **Interactive Evidence Inspector & Verification Workflow**:
  - Original vs. ELA heatmap toggle, zoom, video keyframe jump, audio waveform seek, and timestamped media bookmarks.
  - Observation-level `Verify` / `Dispute` checklist, tags, and investigator notes.
- **Unified Forensic Timeline & Link Graph**:
  - Merges case incident anchor, unverified EXIF capture timestamps, ingestion timestamps, and investigator manual events.
  - Force-directed interactive Link Graph connecting cases, evidence, devices, software, GPS points, tags, and extracted entities.
- **Optional Google Gemini Multimodal Analysis & Grounded Chat**:
  - Uses `google-genai` (default `gemini-4-hydrogen`) when `GEMINI_API_KEY` is configured, grounded in both the media and local technical metadata, with strict forensic guardrails.
- **Court-Ready Exports**:
  - PDF Forensic Dossier (`/api/cases/{id}/report`, via ReportLab when installed or built-in pure-Python PDF writer fallback).
  - Full JSON Forensic Manifest (`/api/cases/{id}/bundle`).

## Requirements
- Python 3.10+
- Packages in `requirements.txt` (`fastapi`, `uvicorn`, `python-multipart`, `python-dotenv`, `pillow`, `opencv-python`, `numpy`, optionally `google-genai` and `reportlab`)

## Run on Windows (PowerShell)
```powershell
cd path\to\CrimeVision_AI
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app:app --reload
```
Open `http://127.0.0.1:8000`

## Forensic Safeguards
- AI outputs, ELA heatmaps, and extracted EXIF timestamps are **unverified investigative leads**, never proof of authenticity, identity, guilt, or a certified timeline.
- Do not use this prototype as the sole repository for evidence in an active legal proceeding; maintain read-only originals in an approved evidence management system.
