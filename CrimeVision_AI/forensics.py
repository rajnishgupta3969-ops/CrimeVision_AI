import hashlib
import io
import json
import math
import os
import re
import struct
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageChops, ImageEnhance

EDITING_SOFTWARE_HINTS = (
    "photoshop", "gimp", "lightroom", "canva", "picsart", "snapseed",
    "illustrator", "affinity", "pixelmator", "facetune", "midjourney",
    "stable diffusion", "dall-e", "firefly", "adobe", "paint.net",
)

ENTITY_PATTERNS = {
    "email": re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"),
    "ipv4": re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|1?\d\d?)\b"),
    "url": re.compile(r"https?://[^\s<>'\"`]+"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)"),
    "coordinates": re.compile(r"[-+]?(?:[1-8]?\d(?:\.\d{3,})|90(?:\.0+)?),\s*[-+]?(?:180(?:\.0+)?|(?:1[0-7]\d|[1-9]?\d)(?:\.\d{3,}))"),
    "date_iso": re.compile(r"\b(?:19|20)\d{2}[-/:](?:0[1-9]|1[0-2])[-/:](?:0[1-9]|[12]\d|3[01])(?:[T\s]\d{2}:\d{2}(?::\d{2})?)?\b"),
    "hash_hex": re.compile(r"\b(?:[a-fA-F0-9]{64}|[a-fA-F0-9]{32})\b"),
    "currency": re.compile(r"(?:\$|€|£|₹|USD|INR|EUR)\s?\d[\d,]*(?:\.\d{1,2})?"),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_file_hashes(path: Path) -> dict[str, str]:
    """Compute SHA-256 and MD5 cryptographic hashes of a file."""
    sha256 = hashlib.sha256()
    md5 = hashlib.md5()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            sha256.update(chunk)
            md5.update(chunk)
    return {"sha256": sha256.hexdigest(), "md5": md5.hexdigest()}


def compute_audit_hash(prev_hash: str, case_id: str, action: str, actor: str, details: str, created_at: str) -> str:
    """Compute tamper-evident chained SHA-256 digest for audit log entries."""
    payload = f"{prev_hash}|{case_id}|{action}|{actor}|{details}|{created_at}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def extract_entities(text: str) -> dict[str, list[str]]:
    """Extract forensic observables (emails, IPs, URLs, phones, dates, coordinates, hashes)."""
    if not text:
        return {}
    found: dict[str, list[str]] = {}
    for label, pattern in ENTITY_PATTERNS.items():
        matches = []
        seen = set()
        for m in pattern.findall(text):
            val = m.strip().rstrip(".,;:")
            if val and val not in seen:
                seen.add(val)
                matches.append(val)
        if matches:
            found[label] = matches[:25]
    return found


def _dms_to_decimal(dms: Any, ref: str) -> float | None:
    try:
        vals = []
        for item in dms:
            if hasattr(item, "numerator") and hasattr(item, "denominator"):
                vals.append(float(item.numerator) / float(item.denominator or 1))
            elif isinstance(item, tuple) and len(item) == 2:
                vals.append(float(item[0]) / float(item[1] or 1))
            else:
                vals.append(float(item))
        if len(vals) != 3:
            return None
        dec = vals[0] + vals[1] / 60.0 + vals[2] / 3600.0
        if ref in ("S", "W"):
            dec = -dec
        return round(dec, 6)
    except Exception:
        return None


def _clean_exif_val(val: Any) -> Any:
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace").strip("\x00 ")[:200]
    if hasattr(val, "numerator") and hasattr(val, "denominator"):
        return round(float(val.numerator) / float(val.denominator or 1), 4)
    if isinstance(val, (tuple, list)):
        return [_clean_exif_val(v) for v in val[:10]]
    if isinstance(val, (int, float, str, bool)):
        return val
    return str(val)[:200]


def analyze_image_forensics(path: Path, artifacts_dir: Path, evidence_id: str) -> dict[str, Any]:
    """Extract EXIF, GPS, editing flags, image quality metrics, and Error Level Analysis (ELA) heatmap."""
    meta: dict[str, Any] = {
        "kind": "image",
        "exif": {},
        "gps": None,
        "capture_timestamp": None,
        "tampering_signals": [],
        "quality": {},
        "artifacts": {},
    }
    try:
        with Image.open(path) as img:
            meta["width"], meta["height"] = img.size
            meta["format"] = img.format
            meta["mode"] = img.mode

            raw_exif = img.getexif()
            exif_dict: dict[str, Any] = {}
            if raw_exif:
                for tag_id, value in raw_exif.items():
                    tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                    if tag in ("MakerNote", "UserComment") and isinstance(value, bytes) and len(value) > 128:
                        continue
                    exif_dict[str(tag)] = _clean_exif_val(value)
                # Extract IFD EXIF & GPS blocks when supported by Pillow
                try:
                    ifd_exif = raw_exif.get_ifd(0x8769)
                    for tag_id, value in ifd_exif.items():
                        tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                        if tag != "MakerNote":
                            exif_dict[str(tag)] = _clean_exif_val(value)
                except Exception:
                    pass
                try:
                    gps_ifd = raw_exif.get_ifd(0x8825)
                    if gps_ifd:
                        gps_named = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                        lat = _dms_to_decimal(gps_named.get("GPSLatitude"), str(gps_named.get("GPSLatitudeRef", "N")))
                        lon = _dms_to_decimal(gps_named.get("GPSLongitude"), str(gps_named.get("GPSLongitudeRef", "E")))
                        if lat is not None and lon is not None:
                            meta["gps"] = {"lat": lat, "lon": lon}
                except Exception:
                    pass

            meta["exif"] = exif_dict
            for ts_key in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
                if ts_key in exif_dict and exif_dict[ts_key]:
                    meta["capture_timestamp"] = str(exif_dict[ts_key])
                    break

            if not exif_dict:
                meta["tampering_signals"].append(
                    "No EXIF metadata present (common after messaging app compression, screenshots, or metadata stripping)."
                )
            software = str(exif_dict.get("Software", "")).lower()
            if software and any(h in software for h in EDITING_SOFTWARE_HINTS):
                meta["tampering_signals"].append(
                    f"Editing/processing software tag detected in EXIF: '{exif_dict.get('Software')}'."
                )

            # Compute Error Level Analysis (ELA)
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, "JPEG", quality=90)
            buf.seek(0)
            resaved = Image.open(buf)
            diff = ImageChops.difference(rgb, resaved)
            extrema = diff.getextrema()
            max_diff = max([ex[1] for ex in extrema]) if extrema else 1
            max_diff = max(max_diff, 1)
            scale = 255.0 / max_diff
            ela_img = ImageEnhance.Brightness(diff).enhance(min(scale, 25.0))
            ela_arr = np.asarray(diff, dtype=np.float32)
            ela_mean = float(np.mean(ela_arr))
            ela_std = float(np.std(ela_arr))
            ela_p99 = float(np.percentile(ela_arr, 99))

            ela_name = f"{evidence_id}_ela.png"
            ela_img.save(artifacts_dir / ela_name, "PNG")
            meta["artifacts"]["ela_image"] = f"/api/artifacts/{ela_name}"
            meta["quality"]["ela_mean"] = round(ela_mean, 3)
            meta["quality"]["ela_std"] = round(ela_std, 3)
            meta["quality"]["ela_p99"] = round(ela_p99, 3)
            if ela_p99 > 28 and ela_std > 4.5:
                meta["tampering_signals"].append(
                    f"Elevated ELA variance (p99={ela_p99:.1f}, std={ela_std:.2f}); inspect ELA heatmap for localized recompression differences (non-conclusive heuristic)."
                )

        # OpenCV sharpness, exposure & scene contour analysis
        arr = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if arr is not None:
            gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
            lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            mean_bright = float(np.mean(gray))
            meta["quality"]["sharpness_laplacian"] = round(lap_var, 2)
            meta["quality"]["mean_brightness"] = round(mean_bright, 2)
            meta["quality"]["contrast_std"] = round(float(np.std(gray)), 2)

            edges = cv2.Canny(gray, 70, 170)
            edge_density = round(float(np.mean(edges > 0) * 100.0), 2)
            contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            h_img, w_img = gray.shape[:2]
            min_area = max(120, int(h_img * w_img * 0.004))
            salient = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_area]
            lighting = "Nocturnal / Low-Light" if mean_bright < 75 else ("Bright / Overexposed" if mean_bright > 190 else "Balanced Lighting")
            meta["scene_analysis"] = {
                "lighting_profile": lighting,
                "edge_density_pct": edge_density,
                "salient_regions": len(salient),
                "region_boxes": [{"x": x, "y": y, "w": w, "h": h} for x, y, w, h in salient[:8]],
            }

            # Generate High-Pass Noise Residual map (reveals pasted/spliced noise mismatches)
            blurred = cv2.GaussianBlur(arr, (5, 5), 0)
            residual = cv2.absdiff(arr, blurred)
            noise_amp = np.clip(residual.astype(np.float32) * 8.0, 0, 255).astype(np.uint8)
            noise_name = f"{evidence_id}_noise.png"
            cv2.imencode(".png", noise_amp)[1].tofile(str(artifacts_dir / noise_name))
            meta["artifacts"]["noise_image"] = f"/api/artifacts/{noise_name}"

            # Generate LSB Steganography Bit-Plane visualization
            lsb_arr = ((arr & 1) * 255).astype(np.uint8)
            lsb_name = f"{evidence_id}_lsb.png"
            cv2.imencode(".png", lsb_arr)[1].tofile(str(artifacts_dir / lsb_name))
            meta["artifacts"]["lsb_image"] = f"/api/artifacts/{lsb_name}"

            # Generate Annotated Salient Scene Regions overlay
            reg_img = arr.copy()
            for idx_r, (rx, ry, rw, rh) in enumerate(salient[:8], start=1):
                cv2.rectangle(reg_img, (rx, ry), (rx + rw, ry + rh), (248, 189, 56), 2)
                cv2.putText(reg_img, f"R{idx_r}", (rx + 4, max(16, ry + 16)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (248, 189, 56), 1)
            reg_name = f"{evidence_id}_regions.png"
            cv2.imencode(".png", reg_img)[1].tofile(str(artifacts_dir / reg_name))
            meta["artifacts"]["regions_image"] = f"/api/artifacts/{reg_name}"

            if lap_var < 35:
                meta["tampering_signals"].append(
                    f"Low image sharpness (Laplacian variance {lap_var:.1f}); fine details may be motion-blurred or out of focus."
                )
    except Exception as e:
        meta["error"] = f"Image inspection warning: {str(e)[:200]}"
    return meta


def analyze_video_forensics(path: Path, artifacts_dir: Path, evidence_id: str) -> dict[str, Any]:
    """Extract video properties, keyframe thumbnails, and motion-activity timestamps."""
    meta: dict[str, Any] = {
        "kind": "video",
        "keyframes": [],
        "motion_peaks": [],
        "video_events": [],
        "tampering_signals": [],
        "artifacts": {},
    }
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        meta["error"] = "Unable to decode video stream with OpenCV."
        return meta
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fourcc_int = int(cap.get(cv2.CAP_PROP_FOURCC) or 0)
        fourcc = "".join([chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)]).strip("\x00 ")
        duration = round(frame_count / fps, 2) if fps > 0 and frame_count > 0 else None

        meta.update({
            "width": width,
            "height": height,
            "fps": round(fps, 2),
            "frame_count": frame_count,
            "duration_sec": duration,
            "codec": fourcc or "unknown",
        })

        sample_count = 8
        if frame_count > 0:
            indices = sorted({int(i * (frame_count - 1) / max(sample_count - 1, 1)) for i in range(sample_count)})
        else:
            indices = [0]

        prev_gray = None
        for idx, frame_idx in enumerate(indices):
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            ts_sec = round(frame_idx / fps, 2) if fps > 0 else float(idx)
            gray = cv2.cvtColor(cv2.resize(frame, (320, 180)), cv2.COLOR_BGR2GRAY)
            motion_score = 0.0
            if prev_gray is not None:
                motion_score = round(float(np.mean(cv2.absdiff(gray, prev_gray))), 2)
            prev_gray = gray

            kf_name = f"{evidence_id}_kf_{idx}.jpg"
            # Save reasonably sized thumbnail
            h, w = frame.shape[:2]
            scale = min(1.0, 640.0 / max(w, 1))
            thumb = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))))
            cv2.imwrite(str(artifacts_dir / kf_name), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82])
            meta["keyframes"].append({
                "index": idx,
                "frame": frame_idx,
                "timestamp_sec": ts_sec,
                "motion_delta": motion_score,
                "url": f"/api/artifacts/{kf_name}",
            })
            if idx == 0:
                action_type = "Baseline Frame"
                desc = "Stream start reference frame."
            elif motion_score > 25.0:
                action_type = "Rapid Action / Scene Change"
                desc = f"Major visual change detected (delta={motion_score}); inspect for entry/action."
            elif motion_score > 12.0:
                action_type = "Moderate Motion"
                desc = f"Noticeable movement between frames (delta={motion_score})."
            else:
                action_type = "Steady Interval"
                desc = f"Low frame-to-frame change (delta={motion_score})."
            meta["video_events"].append({
                "timestamp_sec": ts_sec,
                "action_type": action_type,
                "motion_score": motion_score,
                "description": desc,
            })
            if motion_score > 18.0:
                meta["motion_peaks"].append({"timestamp_sec": ts_sec, "motion_delta": motion_score})
    except Exception as e:
        meta["error"] = f"Video inspection warning: {str(e)[:200]}"
    finally:
        cap.release()
    return meta


def analyze_audio_forensics(path: Path, artifacts_dir: Path | None = None, evidence_id: str = "") -> dict[str, Any]:
    """Extract audio stream metadata, waveform amplitude peaks, speech segments, and STFT spectrogram."""
    meta: dict[str, Any] = {
        "kind": "audio",
        "waveform_peaks": [],
        "speech_segments": [],
        "waveform_exact": False,
        "tampering_signals": [],
        "artifacts": {},
    }
    ext = path.suffix.lower()
    if ext == ".wav":
        try:
            with wave.open(str(path), "rb") as w:
                channels = w.getnchannels()
                rate = w.getframerate()
                frames = w.getnframes()
                sampwidth = w.getsampwidth()
                duration = round(frames / float(rate or 1), 2)
                meta.update({
                    "channels": channels,
                    "sample_rate": rate,
                    "sample_width_bytes": sampwidth,
                    "duration_sec": duration,
                    "waveform_exact": True,
                })
                raw = w.readframes(min(frames, rate * 180))
                if sampwidth == 2 and raw:
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                    if channels > 1:
                        samples = samples[::channels]
                    bins = 72
                    step = max(1, len(samples) // bins)
                    peaks = [
                        round(float(np.max(np.abs(samples[i : i + step])) / 32768.0), 3)
                        for i in range(0, len(samples), step)
                    ][:bins]
                    meta["waveform_peaks"] = peaks
                    # Detect active acoustic / voice segments (0.25s windows)
                    win = max(1, int(rate * 0.25))
                    active = False
                    seg_start = 0.0
                    for idx_s in range(0, len(samples), win):
                        rms = float(np.sqrt(np.mean((samples[idx_s : idx_s + win] / 32768.0) ** 2)))
                        t_sec = round(idx_s / float(rate or 1), 2)
                        if rms > 0.04 and not active:
                            active = True
                            seg_start = t_sec
                        elif rms <= 0.04 and active:
                            active = False
                            meta["speech_segments"].append({"start_sec": seg_start, "end_sec": t_sec, "rms": round(rms, 3)})
                    if active:
                        meta["speech_segments"].append({"start_sec": seg_start, "end_sec": duration, "rms": 0.1})
                    # Generate STFT Spectrogram PNG via scipy.signal
                    if artifacts_dir and evidence_id and len(samples) >= 256:
                        try:
                            from scipy import signal as sp_signal
                            _, _, sxx = sp_signal.spectrogram(samples, fs=rate, nperseg=min(256, len(samples)))
                            spec_db = np.log10(np.maximum(sxx, 1e-6))
                            spec_norm = (spec_db - spec_db.min()) / max(1e-6, (spec_db.max() - spec_db.min()))
                            spec_u8 = np.flipud((spec_norm * 255).astype(np.uint8))
                            spec_color = cv2.applyColorMap(spec_u8, cv2.COLORMAP_INFERNO)
                            spec_resized = cv2.resize(spec_color, (640, 180), interpolation=cv2.INTER_NEAREST)
                            spec_name = f"{evidence_id}_spec.png"
                            cv2.imencode(".png", spec_resized)[1].tofile(str(artifacts_dir / spec_name))
                            meta["artifacts"]["spectrogram_image"] = f"/api/artifacts/{spec_name}"
                        except Exception:
                            pass
        except Exception as e:
            meta["error"] = f"WAV parse warning: {str(e)[:150]}"

    if not meta["waveform_peaks"]:
        # Fallback byte-energy profile for compressed formats (MP3/M4A/OGG)
        try:
            data = path.read_bytes()
            bins = 72
            step = max(1, len(data) // bins)
            peaks = []
            for i in range(0, min(len(data), bins * step), step):
                chunk = np.frombuffer(data[i : i + step], dtype=np.uint8)
                peaks.append(round(float(np.std(chunk) / 90.0), 3))
            meta["waveform_peaks"] = [min(1.0, p) for p in peaks[:bins]]
        except Exception:
            meta["waveform_peaks"] = [0.2] * 32
    return meta


def analyze_document_forensics(path: Path, mime: str) -> dict[str, Any]:
    """Extract readable text preview and forensic entities from documents, logs, JSON, CSV, or PDFs."""
    meta: dict[str, Any] = {
        "kind": "document",
        "line_count": 0,
        "word_count": 0,
        "text_preview": "",
        "entities": {},
        "tampering_signals": [],
    }
    text = ""
    try:
        raw = path.read_bytes()
        if path.suffix.lower() == ".pdf" or mime == "application/pdf":
            # Pure-Python safe readable text extraction from PDF streams/literals when no PDF parser is installed
            decoded = raw.decode("latin-1", errors="ignore")
            literals = re.findall(r"\(([^()]{3,200})\)", decoded)
            cleaned = [re.sub(r"\\[nrt]", " ", s).strip() for s in literals]
            text = "\n".join([c for c in cleaned if sum(ch.isalnum() for ch in c) >= 3])
            if not text:
                text = "[Binary/compressed PDF content — upload or run AI multimodal analysis for full visual/OCR inspection.]"
        else:
            text = raw.decode("utf-8", errors="replace")
    except Exception as e:
        meta["error"] = f"Document parse warning: {str(e)[:180]}"

    if text:
        meta["line_count"] = text.count("\n") + 1
        meta["word_count"] = len(text.split())
        meta["text_preview"] = text[:4000]
        meta["entities"] = extract_entities(text[:50000])
    return meta


def inspect_file_signature(path: Path, claimed_mime: str) -> dict[str, Any]:
    """Verify binary magic-byte header against claimed file extension/MIME type."""
    header = b""
    try:
        with path.open("rb") as f:
            header = f.read(32)
    except Exception:
        return {"detected": "unknown", "magic_hex": "", "mismatch": False}

    magic_hex = " ".join(f"{b:02X}" for b in header[:12])
    detected = "unknown"
    if header.startswith(b"\xFF\xD8\xFF"):
        detected = "image/jpeg"
    elif header.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif header.startswith((b"GIF87a", b"GIF89a")):
        detected = "image/gif"
    elif header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        detected = "image/webp"
    elif header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        detected = "audio/wav"
    elif header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        detected = "video/avi"
    elif header.startswith(b"BM"):
        detected = "image/bmp"
    elif header.startswith((b"II*\x00", b"MM\x00*")):
        detected = "image/tiff"
    elif header.startswith(b"%PDF"):
        detected = "application/pdf"
    elif header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        detected = "audio/mpeg"
    elif header.startswith(b"OggS"):
        detected = "audio/ogg"
    elif header.startswith(b"fLaC"):
        detected = "audio/flac"
    elif len(header) >= 8 and header[4:8] == b"ftyp":
        detected = "video/mp4"
    elif header.startswith(b"\x1A\x45\xDF\xA3"):
        detected = "video/webm"
    elif header.startswith(b"PK\x03\x04"):
        detected = "application/zip"
    elif header and all(b in (9, 10, 13) or 32 <= b <= 126 or b >= 128 for b in header):
        detected = "text/plain"

    claimed_cat = (claimed_mime or "").split("/")[0]
    det_cat = detected.split("/")[0] if detected != "unknown" else ""
    mismatch = bool(det_cat and claimed_cat and det_cat != claimed_cat and not (claimed_mime == "application/json" and det_cat == "text"))
    return {"detected": detected, "magic_hex": magic_hex, "mismatch": mismatch}


def read_hex_dump(path: Path, offset: int = 0, length: int = 512) -> dict[str, Any]:
    """Return paginated hex + ASCII dump rows for forensic binary inspection."""
    size = path.stat().st_size if path.exists() else 0
    safe_off = max(0, min(offset, max(0, size - 1))) if size else 0
    safe_len = max(16, min(length, 2048))
    rows = []
    with path.open("rb") as f:
        f.seek(safe_off)
        chunk = f.read(safe_len)
    for i in range(0, len(chunk), 16):
        slice_b = chunk[i : i + 16]
        hex_part = " ".join(f"{b:02X}" for b in slice_b)
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in slice_b)
        rows.append({
            "offset": f"0x{safe_off + i:08X}",
            "hex": hex_part,
            "ascii": ascii_part,
        })
    return {"offset": safe_off, "length": len(chunk), "total_size": size, "rows": rows}


def run_local_forensics(path: Path, mime: str, artifacts_dir: Path, evidence_id: str) -> dict[str, Any]:
    """Run deterministic local forensic inspection regardless of AI API availability."""
    hashes = compute_file_hashes(path)
    sig = inspect_file_signature(path, mime)
    if mime.startswith("image/"):
        details = analyze_image_forensics(path, artifacts_dir, evidence_id)
    elif mime.startswith("video/"):
        details = analyze_video_forensics(path, artifacts_dir, evidence_id)
    elif mime.startswith("audio/"):
        details = analyze_audio_forensics(path, artifacts_dir, evidence_id)
    else:
        details = analyze_document_forensics(path, mime)

    details["hashes"] = hashes
    details["signature"] = sig
    if sig.get("mismatch"):
        details.setdefault("tampering_signals", []).append(
            f"Magic-byte signature mismatch: claimed '{mime}' but binary header matches '{sig['detected']}'."
        )
    return details


def build_offline_analysis_summary(filename: str, mime: str, forensics: dict[str, Any], gemini_reason: str) -> dict[str, Any]:
    """Construct rich local forensic observations even when Gemini API is offline or unconfigured."""
    observations = []
    limitations = [gemini_reason, "Automated local forensic heuristics require qualified human verification."]
    possible_relevance = []

    hashes = forensics.get("hashes", {})
    if hashes.get("sha256"):
        observations.append(f"Ingestion cryptographic fingerprint recorded (SHA-256: {hashes['sha256'][:16]}…).")

    kind = forensics.get("kind")
    if kind == "image":
        w, h = forensics.get("width"), forensics.get("height")
        if w and h:
            observations.append(f"Image dimensions: {w}×{h} px ({forensics.get('format', 'Unknown')} / {forensics.get('mode', '')}).")
        if forensics.get("capture_timestamp"):
            observations.append(f"EXIF capture timestamp found: {forensics['capture_timestamp']} (camera clock unverified).")
        if forensics.get("gps"):
            g = forensics["gps"]
            observations.append(f"Embedded EXIF GPS coordinates found: {g['lat']}, {g['lon']}.")
            possible_relevance.append("Embedded geolocation metadata may assist spatial corroboration if EXIF authenticity is verified.")
        exif = forensics.get("exif", {})
        cam = " ".join(str(x) for x in [exif.get("Make", ""), exif.get("Model", "")] if x).strip()
        if cam:
            observations.append(f"Device metadata tag: {cam}.")
        q = forensics.get("quality", {})
        if "sharpness_laplacian" in q:
            observations.append(f"Sharpness score (Laplacian var): {q['sharpness_laplacian']}; ELA p99: {q.get('ela_p99', 'n/a')}.")
    elif kind == "video":
        observations.append(
            f"Video stream: {forensics.get('width', '?')}×{forensics.get('height', '?')} @ {forensics.get('fps', '?')} fps, "
            f"duration ~{forensics.get('duration_sec', '?')}s, codec '{forensics.get('codec', 'unknown')}'."
        )
        kfs = forensics.get("keyframes", [])
        if kfs:
            observations.append(f"Extracted {len(kfs)} representative keyframes across stream.")
        peaks = forensics.get("motion_peaks", [])
        if peaks:
            pts = ", ".join(f"{p['timestamp_sec']}s" for p in peaks)
            observations.append(f"Elevated inter-frame motion deltas detected near: {pts}.")
            possible_relevance.append("Motion spike timestamps indicate intervals warranting manual frame-by-frame review.")
    elif kind == "audio":
        if forensics.get("duration_sec") is not None:
            observations.append(
                f"Audio stream: {forensics['duration_sec']}s, {forensics.get('sample_rate', '?')} Hz, {forensics.get('channels', '?')} ch."
            )
        else:
            observations.append("Audio container ingested; waveform amplitude profile generated for investigator review.")
    elif kind == "document":
        observations.append(
            f"Document/log parsed: {forensics.get('line_count', 0)} lines, {forensics.get('word_count', 0)} words."
        )
        ents = forensics.get("entities", {})
        for k, vals in ents.items():
            observations.append(f"Extracted {len(vals)} {k} indicator(s): {', '.join(vals[:4])}{'…' if len(vals) > 4 else ''}.")
        if ents:
            possible_relevance.append("Extracted identifiers (IPs, phones, emails, coordinates, dates) can be cross-referenced in the Link Graph.")

    for sig in forensics.get("tampering_signals", []):
        limitations.append(sig)

    return {
        "status": "local_forensics_only",
        "summary": f"Local deterministic forensic inspection completed for {filename} ({mime}). Configure GEMINI_API_KEY for multimodal AI semantic analysis.",
        "observations": observations,
        "possible_relevance": possible_relevance,
        "limitations": limitations,
        "entities": forensics.get("entities", {}),
        "scene_analysis": forensics.get("scene_analysis", {}),
        "transcript": "",
    }


CRIME_TAXONOMY: dict[str, tuple[str, ...]] = {
    "Robbery / Burglary": ("robbery", "burglary", "theft", "stolen", "vault", "heist", "break-in", "seal broken", "safe", "cash", "jewel", "loot", "forced entry"),
    "Assault / Altercation": ("assault", "attack", "fight", "injury", "weapon", "knife", "gun", "firearm", "blood", "hit", "struggle", "threat", "violence"),
    "Traffic / Accident": ("accident", "collision", "crash", "vehicle", "car", "license plate", "highway", "dashcam", "speed", "traffic", "pedestrian", "brake"),
    "Cyber / Intrusion": ("ip", "login", "keycard", "override", "outbound", "server", "firewall", "malware", "phishing", "spoof", "hash", "https", "breach", "unauthorized"),
    "Trespass / Tampering": ("trespass", "tamper", "photoshop", "metadata", "exif", "perimeter", "gate", "dome", "alarm", "cctv", "surveillance", "intruder"),
    "Vandalism / Property Damage": ("vandal", "graffiti", "broken", "shattered", "damage", "arson", "fire", "burn", "smashed"),
}


def classify_case_incident(case: dict[str, Any], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Classify incident leads across standard crime categories using evidence & case indicators."""
    corpus_parts = [
        case.get("title") or "",
        case.get("location") or "",
        case.get("notes") or "",
    ]
    ai_cats: list[str] = []
    for e in evidence:
        a = e.get("analysis_obj") or {}
        f = e.get("forensics") or {}
        corpus_parts.extend([
            e.get("filename") or "",
            e.get("tags") or "",
            e.get("investigator_notes") or "",
            e.get("transcript") or "",
            a.get("summary") or "",
            a.get("transcript") or "",
            " ".join(str(x) for x in (a.get("observations") or [])),
            f.get("text_preview") or "",
        ])
        if a.get("crime_category"):
            ai_cats.append(str(a["crime_category"]))

    corpus = " ".join(corpus_parts).lower()
    scores: list[dict[str, Any]] = []
    for cat, kws in CRIME_TAXONOMY.items():
        hits = [kw for kw in kws if kw in corpus]
        raw_score = len(hits) * 18
        if any(cat.split("/")[0].strip().lower() in ac.lower() for ac in ai_cats):
            raw_score += 35
        if raw_score > 0:
            scores.append({"category": cat, "confidence": min(96, 28 + raw_score), "signals": hits[:5]})

    scores.sort(key=lambda x: x["confidence"], reverse=True)
    if not scores:
        return {
            "primary_category": "Unclassified / Preliminary Review",
            "confidence": 0,
            "scores": [],
            "advisory": "Upload evidence or add case notes to compute incident classification leads.",
        }
    return {
        "primary_category": scores[0]["category"],
        "confidence": scores[0]["confidence"],
        "scores": scores[:4],
        "advisory": "Automated classification lead only — must be verified by an authorized investigator.",
    }
