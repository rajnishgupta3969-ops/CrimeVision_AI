"""Cloud AI provider helpers (Groq LLM, Groq Whisper transcription, Groq Vision) using stdlib HTTP."""
import base64
import io
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from PIL import Image

from forensics import categorize_and_deduplicate_audio_events

GROQ_BASE_URL = "https://api.groq.com/openai/v1"


def resolved_ai_provider() -> str:
    raw = (os.getenv("AI_PROVIDER") or "auto").strip().lower()
    return raw if raw in {"auto", "gemini", "groq"} else "auto"


def resolved_groq_model() -> str:
    return (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()


def resolved_groq_vision_model() -> str:
    return (os.getenv("GROQ_VISION_MODEL") or "meta-llama/llama-4-scout-17b-16e-instruct").strip()


def resolved_groq_whisper_model() -> str:
    return (os.getenv("GROQ_WHISPER_MODEL") or "whisper-large-v3-turbo").strip()


def groq_api_key() -> str:
    return (os.getenv("GROQ_API_KEY") or "").strip()


def _encode_image_data_uri(path: Path, max_dim: int = 1280) -> str | None:
    """Resize/encode an image to a compact JPEG data URI for vision APIs."""
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            if max(rgb.size) > max_dim:
                rgb.thumbnail((max_dim, max_dim))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return None


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    try:
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            obj = json.loads(raw[start : end + 1])
            return obj if isinstance(obj, dict) else None
    except Exception:
        return None
    return None


def _http_post(url: str, headers: dict[str, str], body: bytes, timeout: float = 60.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        return int(e.code), err_body


def _build_multipart_body(fields: dict[str, str], file_field: str, filename: str, file_bytes: bytes, mime: str) -> tuple[bytes, str]:
    boundary = f"----CrimeVisionBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    safe_name = filename.replace('"', "_")
    parts.append(
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"{file_field}\"; filename=\"{safe_name}\"\r\n"
            f"Content-Type: {mime or 'application/octet-stream'}\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe_audio_with_groq(path: Path, mime: str, language: str = "") -> tuple[str, list[dict[str, Any]], str, str | None]:
    """Transcribe multilingual audio files (Telugu, Hindi, French, English, etc.) with segment timestamps via Groq Whisper."""
    key = groq_api_key()
    if not key:
        return "", [], "", "GROQ_API_KEY is not configured."
    model = resolved_groq_whisper_model()
    try:
        fields = {"model": model, "response_format": "verbose_json"}
        if language.strip():
            fields["language"] = language.strip()
        body, content_type = _build_multipart_body(
            fields,
            "file",
            path.name,
            path.read_bytes(),
            mime or "application/octet-stream",
        )
        status, raw = _http_post(
            f"{GROQ_BASE_URL}/audio/transcriptions",
            {"Authorization": f"Bearer {key}", "Content-Type": content_type},
            body,
            timeout=60.0,
        )
        if status >= 400:
            return "", [], "", f"Groq Whisper HTTP {status}: {raw[:180]}"
        payload = json.loads(raw)
        text = str(payload.get("text") or "").strip()
        lang = str(payload.get("language") or "").strip()
        segments = [
            {
                "start_raw": round(float(s.get("start", 0.0)), 2),
                "end_raw": round(float(s.get("end", 0.0)), 2),
                "category": "Speech Transcript",
                "description": str(s.get("text") or "").strip(),
            }
            for s in (payload.get("segments") or [])
            if str(s.get("text") or "").strip()
        ]
        return text, segments, lang, None
    except Exception as e:
        return "", [], "", f"Groq Whisper error: {str(e)[:180]}"


def analyze_with_groq(
    path: Path,
    mime: str,
    case_title: str,
    forensics: dict[str, Any],
    artifacts_dir: Path,
    focus_prompt: str = "",
) -> tuple[dict[str, Any] | None, str | None]:
    """Run evidence analysis, captioning, object detection, and crime classification via Groq APIs."""
    key = groq_api_key()
    if not key:
        return None, "GROQ_API_KEY is not configured."

    transcript = ""
    whisper_segments: list[dict[str, Any]] = []
    detected_lang = ""
    if mime.startswith("audio/"):
        transcript, whisper_segments, detected_lang, t_err = transcribe_audio_with_groq(path, mime)
        if t_err and not transcript:
            transcript = ""

    local_context = {
        "filename": path.name,
        "mime": mime,
        "hashes": forensics.get("hashes"),
        "kind": forensics.get("kind"),
        "dimensions": f"{forensics.get('width', '?')}x{forensics.get('height', '?')}" if forensics.get("width") else None,
        "capture_timestamp": forensics.get("capture_timestamp"),
        "gps": forensics.get("gps"),
        "duration_sec": forensics.get("duration_sec"),
        "tampering_signals": forensics.get("tampering_signals"),
        "extracted_entities": forensics.get("entities"),
        "detected_language": detected_lang,
        "transcript_excerpt": transcript[:3000] if transcript else "",
    }
    focus_clause = f"\nInvestigator specific focus: {focus_prompt.strip()}" if focus_prompt.strip() else ""
    prompt = f"""You are assisting a trained forensic investigator. Case: {case_title}.
Local deterministic technical metadata: {json.dumps(local_context, ensure_ascii=False)}
Analyze ONLY what is directly observable in this evidence.{focus_clause}
Strict forensic rules:
- Do NOT identify any person by name or claim biometric/facial/voice identity.
- Do NOT infer guilt, motive, or legal intent.
- Do NOT claim an object is a weapon unless visually/audibly clear, and even then mark as 'appears consistent with' requiring verification.
- Do NOT invent timestamps or events outside what is directly visible/audible/written.
Return valid JSON ONLY with keys:
- "caption" (concise 1-sentence visual/audio/document description)
- "summary" (concise forensic summary string)
- "observations" (array of strings, specific observable details)
- "possible_relevance" (array of strings, marked as unverified leads)
- "limitations" (array of strings, noting ambiguity and mandatory human verification)
- "suggested_tags" (array of 1-4 short category tags)
- "crime_category" (one of: "Robbery / Burglary", "Assault / Altercation", "Traffic / Accident", "Cyber / Intrusion", "Trespass / Tampering", "Vandalism / Property Damage", "Unclassified")
- "transcript" (verbatim speech transcript if spoken words exist, else empty string)
- "location_inference" (inferred scene/soundscape environment e.g. "Road / Street", "Bedroom / Residential", "Warehouse / Industrial", "Office / Commercial", or "Unspecified Environment")
- "facts" (object with keys: "who" (array), "where" (array), "when" (array), "actions" (array), "suspect_description" (string, clothing/appearance cues without naming anyone))
- "scenario_hypotheses" (array of 3 tentative scenario hypothesis strings marked as unverified leads)
- "translations" (if transcript is non-empty, object with keys "en", "hi", "te", "fr" giving English, Hindi, Telugu, and French translations of the transcript; else empty object {{}})
- "scene_analysis" (object with keys: "objects_detected" (array of specific visible object labels), "people_count_estimate" (string, never name anyone), "weapon_indicators" (array of strings, only if clearly observable and marked 'requires verification'), "actions_detected" (array of observable actions e.g. "walking", "lying down"))"""

    messages_content: Any = prompt
    model_used = resolved_groq_model()

    if mime.startswith("image/"):
        data_uri = _encode_image_data_uri(path)
        if data_uri:
            model_used = resolved_groq_vision_model()
            messages_content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]
    elif mime.startswith("video/"):
        kfs = [kf.get("url", "").split("/")[-1] for kf in (forensics.get("keyframes") or []) if kf.get("url")]
        frame_parts = []
        for kf_name in kfs[:4]:
            kf_path = artifacts_dir / kf_name
            if kf_path.exists():
                uri = _encode_image_data_uri(kf_path, max_dim=960)
                if uri:
                    frame_parts.append({"type": "image_url", "image_url": {"url": uri}})
        if frame_parts:
            model_used = resolved_groq_vision_model()
            messages_content = [{"type": "text", "text": prompt}, *frame_parts]
    elif mime.startswith(("text/", "application/json")):
        text_content = path.read_text(encoding="utf-8", errors="replace")[:32000]
        messages_content = f"{prompt}\n\n--- FILE CONTENT ({path.name}) ---\n{text_content}"

    try:
        body = json.dumps({
            "model": model_used,
            "messages": [{"role": "user", "content": messages_content}],
            "temperature": 0.2,
            "max_tokens": 1400,
        }).encode("utf-8")
        status, resp_text = _http_post(
            f"{GROQ_BASE_URL}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body,
            timeout=60.0,
        )
        if status >= 400:
            return None, f"Groq API HTTP {status} ({model_used}): {resp_text[:200]}"
        data = json.loads(resp_text)
        raw = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        parsed = _parse_json_object(raw)
        if not parsed:
            parsed = {
                "caption": raw[:220] or f"Groq inspection completed for {path.name}.",
                "summary": raw[:4000] or "Analysis returned non-structured text.",
                "observations": [],
                "possible_relevance": [],
                "limitations": ["Model output was not valid JSON; human review required."],
                "suggested_tags": [],
            }
        parsed["status"] = "analyzed"
        parsed["model"] = f"groq:{model_used}"
        parsed.setdefault("caption", "")
        parsed.setdefault("observations", [])
        parsed.setdefault("possible_relevance", [])
        parsed.setdefault("limitations", [])
        parsed.setdefault("suggested_tags", [])
        if transcript and not parsed.get("transcript"):
            parsed["transcript"] = transcript
        parsed.setdefault("transcript", transcript)
        parsed.setdefault("detected_language", detected_lang)
        parsed.setdefault("crime_category", "Unclassified")
        parsed.setdefault("location_inference", "Unspecified Environment")
        parsed.setdefault("facts", {"who": [], "where": [], "when": [], "actions": [], "suspect_description": ""})
        parsed.setdefault("scenario_hypotheses", [])
        if not isinstance(parsed.get("translations"), dict):
            parsed["translations"] = {}
        if whisper_segments:
            parsed["audio_events"] = categorize_and_deduplicate_audio_events(whisper_segments)
        elif forensics.get("audio_events"):
            parsed["audio_events"] = categorize_and_deduplicate_audio_events(forensics["audio_events"])
        scene = parsed.get("scene_analysis") if isinstance(parsed.get("scene_analysis"), dict) else {}
        if forensics.get("scene_analysis"):
            scene = {**forensics["scene_analysis"], **scene}
        scene.setdefault("objects_count", len(scene.get("objects_detected") or []))
        scene.setdefault("weapons_count", len(scene.get("weapon_indicators") or []))
        scene.setdefault("actions_detected", [])
        if parsed.get("caption") and not scene.get("caption"):
            scene["caption"] = parsed["caption"]
        parsed["scene_analysis"] = scene
        for sig in forensics.get("tampering_signals") or []:
            if sig not in parsed["limitations"]:
                parsed["limitations"].append(sig)
        return parsed, None
    except Exception as e:
        return None, f"Groq API error ({model_used}): {str(e)[:200]}"


def chat_with_groq(
    case_dict: dict[str, Any],
    context: list[dict[str, Any]],
    history: list[dict[str, Any]],
    question: str,
) -> tuple[str | None, str | None]:
    """Answer grounded case questions using Groq LLM."""
    key = groq_api_key()
    if not key:
        return None, "GROQ_API_KEY is not configured."
    model_used = resolved_groq_model()
    system_prompt = (
        "You are CrimeVision AI, a rigorous, cautious forensic evidence assistant. "
        "Cite specific evidence filenames, separate direct observations from unverified leads, "
        "never identify people or assign guilt, and end with a concise human-verification reminder."
    )
    user_prompt = (
        f"Case metadata: {json.dumps(case_dict, ensure_ascii=False)}\n"
        f"Evidence records (treat AI observations as unverified leads, NOT facts): "
        f"{json.dumps(context, ensure_ascii=False)[:20000]}\n"
        f"Recent conversation: {json.dumps(history, ensure_ascii=False)[:6000]}\n"
        f"Investigator question: {question}"
    )
    try:
        body = json.dumps({
            "model": model_used,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 1200,
        }).encode("utf-8")
        status, resp_text = _http_post(
            f"{GROQ_BASE_URL}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body,
            timeout=45.0,
        )
        if status >= 400:
            return None, f"Groq API HTTP {status} ({model_used}): {resp_text[:200]}"
        data = json.loads(resp_text)
        answer = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        return answer or "I could not generate an answer.", None
    except Exception as e:
        return None, f"Groq API error ({model_used}): {str(e)[:200]}"


def translate_text_with_groq(text: str) -> tuple[dict[str, str] | None, str | None]:
    """Translate a transcript into English, Hindi, Telugu, and French via Groq LLM."""
    key = groq_api_key()
    if not key:
        return None, "GROQ_API_KEY is not configured."
    model_used = resolved_groq_model()
    prompt = (
        "Translate the following forensic witness transcript accurately into English (en), Hindi (hi), "
        "Telugu (te), and French (fr). Return valid JSON ONLY with keys \"en\", \"hi\", \"te\", \"fr\".\n\n"
        f"Transcript:\n{text[:4000]}"
    )
    try:
        body = json.dumps({
            "model": model_used,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 1500,
        }).encode("utf-8")
        status, resp_text = _http_post(
            f"{GROQ_BASE_URL}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body,
            timeout=45.0,
        )
        if status >= 400:
            return None, f"Groq API HTTP {status}: {resp_text[:180]}"
        data = json.loads(resp_text)
        raw = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        obj = _parse_json_object(raw)
        if not obj:
            return None, "Groq translation output was not valid JSON."
        return {lang: str(obj.get(lang) or text) for lang in ("en", "hi", "te", "fr")}, None
    except Exception as e:
        return None, f"Groq translation error: {str(e)[:180]}"


def ask_evidence_with_groq(ev_summary: dict[str, Any], question: str) -> tuple[str | None, str | None]:
    """Answer a question strictly grounded in one evidence item using Groq LLM."""
    key = groq_api_key()
    if not key:
        return None, "GROQ_API_KEY is not configured."
    model_used = resolved_groq_model()
    prompt = (
        "Answer ONLY from this forensic evidence record. Do not hallucinate; if unknown, say so. "
        "End with a brief human-verification note.\n\n"
        f"Evidence record: {json.dumps(ev_summary, ensure_ascii=False)[:14000]}\n"
        f"Question: {question}"
    )
    try:
        body = json.dumps({
            "model": model_used,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 800,
        }).encode("utf-8")
        status, resp_text = _http_post(
            f"{GROQ_BASE_URL}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body,
            timeout=45.0,
        )
        if status >= 400:
            return None, f"Groq API HTTP {status}: {resp_text[:180]}"
        data = json.loads(resp_text)
        ans = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        return ans or "Information not found in this evidence record.", None
    except Exception as e:
        return None, f"Groq API error: {str(e)[:180]}"


def refine_caption_with_groq(raw_caption: str) -> str:
    """Refine a raw BLIP/OpenCV caption into a concise 2-line forensic summary via Groq LLM."""
    key = groq_api_key()
    if not key or not raw_caption.strip():
        return raw_caption
    model_used = resolved_groq_model()
    prompt = (
        "Refine the following raw image caption into a professional forensic summary.\n"
        "STRUCTURE:\n"
        "Line 1: Summary Type: [Brief Category: e.g., Surveillance/Theft/Evidence/Scene]\n"
        "Line 2: Brief Description: [Concise description of the scene]\n\n"
        f"Raw Caption: {raw_caption.strip()}\n\n"
        "Return ONLY the refined two-line summary."
    )
    try:
        body = json.dumps({
            "model": model_used,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 180,
        }).encode("utf-8")
        status, resp_text = _http_post(
            f"{GROQ_BASE_URL}/chat/completions",
            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body,
            timeout=30.0,
        )
        if status >= 400:
            return raw_caption
        data = json.loads(resp_text)
        refined = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
        return refined or raw_caption
    except Exception:
        return raw_caption
