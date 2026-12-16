"""Optional local PyTorch / HuggingFace Transformers pipeline (RT-DETR, BLIP, Whisper-base).

Designed with lazy imports and opt-in activation (`ENABLE_LOCAL_ML=1`) so lightweight cloud
deployments (such as Render's 512 MB free tier) run without loading multi-GB model weights.
"""
import os
from pathlib import Path
from typing import Any

from PIL import Image

WEAPON_LABELS = {"knife", "scissors", "baseball bat", "gun", "rifle", "pistol"}
_MODEL_CACHE: dict[str, Any] = {}


def local_ml_enabled() -> bool:
    return (os.getenv("ENABLE_LOCAL_ML") or "0").strip().lower() in {"1", "true", "yes", "on"}


def ml_capabilities() -> dict[str, Any]:
    """Report availability of local PyTorch / Transformers models without loading weights."""
    torch_ok = False
    cuda_ok = False
    tf_ok = False
    try:
        import torch  # type: ignore

        torch_ok = True
        cuda_ok = bool(torch.cuda.is_available())
    except Exception:
        pass
    try:
        import transformers  # type: ignore  # noqa: F401

        tf_ok = True
    except Exception:
        pass
    return {
        "enabled": local_ml_enabled(),
        "torch_installed": torch_ok,
        "transformers_installed": tf_ok,
        "cuda_available": cuda_ok,
        "ready": local_ml_enabled() and torch_ok and tf_ok,
        "models": {
            "object_detection": os.getenv("LOCAL_RTDETR_MODEL", "PekingU/rtdetr_r50vd"),
            "scene_classification": os.getenv("LOCAL_CLIP_MODEL", "openai/clip-vit-base-patch32"),
            "image_captioning": os.getenv("LOCAL_BLIP_MODEL", "Salesforce/blip-image-captioning-base"),
            "audio_transcription": os.getenv("LOCAL_WHISPER_MODEL", "openai/whisper-base"),
        },
    }


def _check_ready() -> tuple[bool, str | None]:
    if not local_ml_enabled():
        return False, "ENABLE_LOCAL_ML is not enabled (using lightweight OpenCV/API mode)."
    caps = ml_capabilities()
    if not caps["torch_installed"] or not caps["transformers_installed"]:
        return False, "torch/transformers not installed (install CrimeVision_AI/requirements-ml.txt for local inference)."
    return True, None


def detect_objects_rtdetr(image_path: Path, threshold: float = 0.45) -> tuple[dict[str, Any] | None, str | None]:
    """Run local RT-DETR object detection for people, weapons, and scene evidence."""
    ok, reason = _check_ready()
    if not ok:
        return None, reason
    try:
        import torch  # type: ignore
        from transformers import AutoImageProcessor, AutoModelForObjectDetection  # type: ignore

        model_id = os.getenv("LOCAL_RTDETR_MODEL", "PekingU/rtdetr_r50vd")
        if "rtdetr" not in _MODEL_CACHE:
            proc = AutoImageProcessor.from_pretrained(model_id)
            model = AutoModelForObjectDetection.from_pretrained(model_id)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            model.to(device).eval()
            _MODEL_CACHE["rtdetr"] = (proc, model, device)
        proc, model, device = _MODEL_CACHE["rtdetr"]

        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            inputs = proc(images=rgb, return_tensors="pt").to(device)
            with torch.no_grad():
                outputs = model(**inputs)
            results = proc.post_process_object_detection(
                outputs, target_sizes=torch.tensor([rgb.size[::-1]], device=device), threshold=threshold
            )[0]

        labels: list[str] = []
        boxes: list[dict[str, Any]] = []
        people = 0
        weapons: list[str] = []
        for score, label_id, box in zip(results["scores"], results["labels"], results["boxes"]):
            raw_name = str(model.config.id2label[int(label_id)])
            low = raw_name.lower()
            name = "Human" if low == "person" else raw_name
            conf = round(float(score), 3)
            x1, y1, x2, y2 = [int(round(v)) for v in box.tolist()]
            labels.append(name)
            boxes.append({"label": f"{name} ({conf})", "x": x1, "y": y1, "w": max(1, x2 - x1), "h": max(1, y2 - y1)})
            if low == "person":
                people += 1
            if low in WEAPON_LABELS:
                weapons.append(f"{raw_name} ({conf} — requires verification)")

        unique_labels = list(dict.fromkeys(labels))
        return {
            "objects_detected": unique_labels,
            "objects_count": len(labels),
            "people_count_estimate": str(people),
            "weapon_indicators": weapons,
            "weapons_count": len(weapons),
            "region_boxes": boxes[:12],
            "detector_backend": f"RT-DETR ({model_id})",
        }, None
    except Exception as e:
        return None, f"RT-DETR inference error: {str(e)[:180]}"


def classify_scene_clip(image_path: Path) -> tuple[str | None, str | None]:
    """Zero-shot classify crime-scene environment (Hall, Road, Bedroom, Office, etc.) using local CLIP."""
    ok, reason = _check_ready()
    if not ok:
        return None, reason
    try:
        import torch  # type: ignore
        from transformers import CLIPModel, CLIPProcessor  # type: ignore

        model_id = os.getenv("LOCAL_CLIP_MODEL", "openai/clip-vit-base-patch32")
        if "clip" not in _MODEL_CACHE:
            proc = CLIPProcessor.from_pretrained(model_id)
            model = CLIPModel.from_pretrained(model_id)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            model.to(device).eval()
            _MODEL_CACHE["clip"] = (proc, model, device)
        proc, model, device = _MODEL_CACHE["clip"]

        candidates = [
            "Hall / Living Room",
            "Road / Street",
            "Bedroom / Residential",
            "Office / Commercial",
            "Warehouse / Garage",
            "Store / Retail",
        ]
        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            inputs = proc(text=candidates, images=rgb, return_tensors="pt", padding=True).to(device)
            with torch.no_grad():
                logits = model(**inputs).logits_per_image[0]
                best_idx = int(logits.argmax().item())
        return candidates[best_idx], None
    except Exception as e:
        return None, f"CLIP scene classification error: {str(e)[:180]}"


def caption_image_blip(image_path: Path) -> tuple[str | None, str | None]:
    """Generate a natural-language scene caption using local BLIP."""
    ok, reason = _check_ready()
    if not ok:
        return None, reason
    try:
        import torch  # type: ignore
        from transformers import BlipForConditionalGeneration, BlipProcessor  # type: ignore

        model_id = os.getenv("LOCAL_BLIP_MODEL", "Salesforce/blip-image-captioning-base")
        if "blip" not in _MODEL_CACHE:
            proc = BlipProcessor.from_pretrained(model_id)
            model = BlipForConditionalGeneration.from_pretrained(model_id)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            model.to(device).eval()
            _MODEL_CACHE["blip"] = (proc, model, device)
        proc, model, device = _MODEL_CACHE["blip"]

        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            inputs = proc(images=rgb, return_tensors="pt").to(device)
            with torch.no_grad():
                out = model.generate(**inputs, max_new_tokens=50)
            caption = str(proc.decode(out[0], skip_special_tokens=True)).strip()
        return caption or None, None
    except Exception as e:
        return None, f"BLIP captioning error: {str(e)[:180]}"


def _load_wav_16khz(audio_path: Path) -> dict[str, Any] | None:
    """Decode WAV and resample/normalize to mono 16kHz float32 array for Whisper."""
    if audio_path.suffix.lower() != ".wav":
        return None
    try:
        import wave
        import numpy as np

        with wave.open(str(audio_path), "rb") as w:
            ch = w.getnchannels()
            sr = w.getframerate() or 16000
            sw = w.getsampwidth()
            raw = w.readframes(w.getnframes())
        if sw != 2 or not raw:
            return None
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            samples = samples.reshape(-1, ch).mean(axis=1)
        if sr != 16000 and len(samples) > 1:
            target_len = max(1, int(round(len(samples) * 16000.0 / sr)))
            samples = np.interp(
                np.linspace(0.0, len(samples) - 1, target_len, dtype=np.float32),
                np.arange(len(samples), dtype=np.float32),
                samples,
            ).astype(np.float32)
        return {"array": samples, "sampling_rate": 16000}
    except Exception:
        return None


def transcribe_whisper_local(audio_path: Path, language: str = "") -> tuple[str, list[dict[str, Any]], str | None]:
    """Transcribe multilingual audio (Telugu, Hindi, French, etc.) locally at 16kHz using Transformers Whisper-base."""
    ok, reason = _check_ready()
    if not ok:
        return "", [], reason
    try:
        import torch  # type: ignore
        from transformers import pipeline  # type: ignore

        model_id = os.getenv("LOCAL_WHISPER_MODEL", "openai/whisper-base")
        if "whisper" not in _MODEL_CACHE:
            device = 0 if torch.cuda.is_available() else -1
            _MODEL_CACHE["whisper"] = pipeline(
                "automatic-speech-recognition",
                model=model_id,
                device=device,
            )
        pipe = _MODEL_CACHE["whisper"]
        audio_input: Any = _load_wav_16khz(audio_path) or str(audio_path)
        kwargs: dict[str, Any] = {"return_timestamps": True}
        if language.strip():
            kwargs["generate_kwargs"] = {"language": language.strip().lower(), "task": "transcribe"}
        result = pipe(audio_input, **kwargs)
        text = str(result.get("text") or "").strip()
        segments = []
        for ch in result.get("chunks") or []:
            ts = ch.get("timestamp") or (0.0, 0.0)
            start = round(float(ts[0] or 0.0), 2)
            end = round(float(ts[1] if ts[1] is not None else start), 2)
            seg_txt = str(ch.get("text") or "").strip()
            if seg_txt:
                segments.append({
                    "start_raw": start,
                    "end_raw": end,
                    "category": "Local Whisper Speech",
                    "description": seg_txt,
                })
        return text, segments, None
    except Exception as e:
        return "", [], f"Local Whisper error: {str(e)[:180]}"
