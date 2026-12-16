import json
import mimetypes
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ai_engines import (
    analyze_with_groq,
    ask_evidence_with_groq,
    chat_with_groq,
    groq_api_key,
    refine_caption_with_groq,
    resolved_ai_provider,
    resolved_groq_model,
    resolved_groq_whisper_model,
    transcribe_audio_with_groq,
    translate_text_with_groq,
)
from celestial import compute_celestial_context
from forensics import (
    build_offline_analysis_summary,
    build_offline_scenario_hypotheses,
    categorize_and_deduplicate_audio_events,
    check_multimodal_consistency,
    classify_case_incident,
    compute_audit_hash,
    compute_file_hashes,
    extract_entities,
    extract_offline_facts,
    lookup_event_at_time,
    parse_time_from_question,
    read_hex_dump,
    run_local_forensics,
    utc_now_iso,
)
from ml_pipeline import (
    caption_image_blip,
    classify_scene_clip,
    detect_objects_rtdetr,
    ml_capabilities,
    transcribe_whisper_local,
)
from pdf_report import build_case_pdf_report

load_dotenv()
ROOT = Path(__file__).parent
DATA = ROOT / "data"
UPLOADS = DATA / "evidence"
ARTIFACTS = DATA / "artifacts"
REPORTS = DATA / "reports"
for p in (DATA, UPLOADS, ARTIFACTS, REPORTS):
    p.mkdir(parents=True, exist_ok=True)

DB = DATA / "crimevision.db"
MAX_MB = int(os.getenv("MAX_UPLOAD_MB", "100"))

ALLOWED_DOC_EXTS = {".pdf", ".txt", ".csv", ".tsv", ".json", ".log", ".md", ".xml", ".html", ".yaml", ".yml", ".ini", ".cfg", ".eml"}
ALLOWED_DOC_MIMES = {
    "application/pdf",
    "text/plain",
    "text/csv",
    "text/tab-separated-values",
    "application/json",
    "text/markdown",
    "application/xml",
    "text/xml",
    "text/html",
}

app = FastAPI(title="CrimeVision AI", version="3.5.0")


@app.middleware("http")
async def no_cache_static(request, call_next):
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def resolved_gemini_model() -> str:
    raw = (os.getenv("GEMINI_MODEL") or "gemini-4-hydrogen").strip()
    if raw.startswith(("gemini-2.5", "gemini-2.0", "gemini-1.5", "gemini-4-argon")):
        return "gemini-4-hydrogen"
    return raw


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def _ensure_column(c: sqlite3.Connection, table: str, col: str, ddl: str) -> None:
    cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db() -> None:
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases(
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              location TEXT DEFAULT '',
              incident_date TEXT DEFAULT '',
              notes TEXT DEFAULT '',
              status TEXT DEFAULT 'Open',
              priority TEXT DEFAULT 'Standard',
              investigator TEXT DEFAULT 'Lead Investigator',
              created_at TEXT NOT NULL,
              updated_at TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS evidence(
              id TEXT PRIMARY KEY,
              case_id TEXT NOT NULL,
              filename TEXT NOT NULL,
              stored_name TEXT NOT NULL,
              media_type TEXT NOT NULL,
              size INTEGER NOT NULL,
              uploaded_at TEXT NOT NULL,
              sha256 TEXT DEFAULT '',
              md5 TEXT DEFAULT '',
              forensics_json TEXT DEFAULT '{}',
              analysis TEXT DEFAULT '',
              status TEXT DEFAULT 'Uploaded',
              verification_status TEXT DEFAULT 'Pending Review',
              tags TEXT DEFAULT '',
              investigator_notes TEXT DEFAULT '',
              bookmarks_json TEXT DEFAULT '[]',
              verified_observations_json TEXT DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS messages(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              case_id TEXT NOT NULL,
              role TEXT NOT NULL,
              content TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS timeline_events(
              id TEXT PRIMARY KEY,
              case_id TEXT NOT NULL,
              event_time TEXT NOT NULL,
              title TEXT NOT NULL,
              detail TEXT DEFAULT '',
              source TEXT DEFAULT 'INVESTIGATOR',
              evidence_id TEXT DEFAULT '',
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              case_id TEXT NOT NULL,
              action TEXT NOT NULL,
              actor TEXT NOT NULL,
              details TEXT NOT NULL,
              prev_hash TEXT NOT NULL,
              record_hash TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS hypotheses(
              id TEXT PRIMARY KEY,
              case_id TEXT NOT NULL,
              title TEXT NOT NULL,
              rationale TEXT DEFAULT '',
              status TEXT DEFAULT 'Active Lead',
              confidence INTEGER DEFAULT 50,
              linked_evidence TEXT DEFAULT '',
              created_at TEXT NOT NULL
            );
            """
        )
        # Forward-migrate existing v1 databases smoothly
        for col, ddl in [
            ("status", "TEXT DEFAULT 'Open'"),
            ("priority", "TEXT DEFAULT 'Standard'"),
            ("investigator", "TEXT DEFAULT 'Lead Investigator'"),
            ("updated_at", "TEXT DEFAULT ''"),
            ("board_json", "TEXT DEFAULT '{}'"),
        ]:
            _ensure_column(c, "cases", col, ddl)
        for col, ddl in [
            ("sha256", "TEXT DEFAULT ''"),
            ("md5", "TEXT DEFAULT ''"),
            ("forensics_json", "TEXT DEFAULT '{}'"),
            ("verification_status", "TEXT DEFAULT 'Pending Review'"),
            ("tags", "TEXT DEFAULT ''"),
            ("investigator_notes", "TEXT DEFAULT ''"),
            ("bookmarks_json", "TEXT DEFAULT '[]'"),
            ("verified_observations_json", "TEXT DEFAULT '{}'"),
            ("transcript", "TEXT DEFAULT ''"),
        ]:
            _ensure_column(c, "evidence", col, ddl)


init_db()
JSON_STORE = DATA / "cases_store.json"


def sync_json_store() -> None:
    """Persist lightweight JSON Store mirror alongside SQLite (matching Data Storage architecture)."""
    try:
        with db() as c:
            cases = [dict(r) for r in c.execute("SELECT id,title,location,incident_date,status,priority,investigator,created_at FROM cases ORDER BY created_at DESC").fetchall()]
            evs = [dict(r) for r in c.execute("SELECT id,case_id,filename,media_type,size,sha256,verification_status,uploaded_at FROM evidence").fetchall()]
        JSON_STORE.write_text(
            json.dumps({"updated_at": utc_now_iso(), "cases": cases, "evidence_index": evs}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def log_audit(case_id: str, action: str, details: str, actor: str = "Investigator") -> None:
    created_at = utc_now_iso()
    with db() as c:
        prev = c.execute(
            "SELECT record_hash FROM audit_log WHERE case_id=? ORDER BY id DESC LIMIT 1",
            (case_id,),
        ).fetchone()
        prev_hash = prev["record_hash"] if prev else "GENESIS"
        rec_hash = compute_audit_hash(prev_hash, case_id, action, actor, details, created_at)
        c.execute(
            "INSERT INTO audit_log(case_id,action,actor,details,prev_hash,record_hash,created_at) VALUES(?,?,?,?,?,?,?)",
            (case_id, action, actor, details[:1000], prev_hash, rec_hash, created_at),
        )


def gemini_client() -> tuple[Any, str | None]:
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        return None, "GEMINI_API_KEY is not configured in .env."
    try:
        from google import genai
        return genai.Client(api_key=key), None
    except ImportError:
        return None, "google-genai SDK is not installed. Run: pip install -U google-genai"
    except Exception as e:
        return None, f"Gemini client initialization error: {str(e)[:150]}"


def evidence_rows(case_id: str) -> list[dict[str, Any]]:
    with db() as c:
        rows = c.execute("SELECT * FROM evidence WHERE case_id=? ORDER BY uploaded_at", (case_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["forensics"] = json.loads(d.get("forensics_json") or "{}")
        except Exception:
            d["forensics"] = {}
        try:
            d["analysis_obj"] = json.loads(d.get("analysis") or "{}")
        except Exception:
            d["analysis_obj"] = {}
        try:
            d["bookmarks"] = json.loads(d.get("bookmarks_json") or "[]")
        except Exception:
            d["bookmarks"] = []
        try:
            d["verified_observations"] = json.loads(d.get("verified_observations_json") or "{}")
        except Exception:
            d["verified_observations"] = {}
        out.append(d)
    return out


def _normalize_iso_guess(ts_str: str) -> str:
    """Convert EXIF 'YYYY:MM:DD HH:MM:SS' or ISO strings into sortable ISO-like text."""
    s = str(ts_str or "").strip()
    m = re.match(r"^(\d{4}):(\d{2}):(\d{2})\s+(\d{2}:\d{2}:\d{2})(.*)$", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}{m.group(5)}"
    return s


def build_unified_timeline(case: dict[str, Any], evidence: list[dict[str, Any]], manual_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if case.get("incident_date"):
        items.append({
            "id": "case-incident-date",
            "timestamp": _normalize_iso_guess(case["incident_date"]),
            "source": "CASE_ANCHOR",
            "title": "Reported incident date",
            "detail": f"Case '{case['title']}' incident reference date (investigator-entered).",
            "evidence_id": "",
            "deletable": False,
        })
    for e in evidence:
        f = e.get("forensics") or {}
        if f.get("capture_timestamp"):
            items.append({
                "id": f"meta-{e['id']}",
                "timestamp": _normalize_iso_guess(f["capture_timestamp"]),
                "source": "METADATA_UNVERIFIED",
                "title": f"EXIF capture timestamp — {e['filename']}",
                "detail": "Extracted from file EXIF metadata. Device clock accuracy and integrity must be independently verified.",
                "evidence_id": e["id"],
                "deletable": False,
            })
        for vev in f.get("video_events") or []:
            if vev.get("action_type") != "Steady Interval":
                items.append({
                    "id": f"va-{e['id']}-{vev.get('timestamp_sec')}",
                    "timestamp": f"{e['uploaded_at'][:19]}+{vev.get('timestamp_sec', 0)}s",
                    "source": "VIDEO_ACTION",
                    "title": f"{vev.get('action_type')} @ {vev.get('timestamp_sec')}s — {e['filename']}",
                    "detail": vev.get("description") or "",
                    "evidence_id": e["id"],
                    "deletable": False,
                })
        a_obj = e.get("analysis_obj") or {}
        audio_evs = a_obj.get("audio_events") or f.get("audio_events") or []
        for idx_ae, aev in enumerate(audio_evs[:8]):
            items.append({
                "id": f"ae-{e['id']}-{idx_ae}",
                "timestamp": f"{e['uploaded_at'][:19]}+{aev.get('start_raw', 0)}s",
                "source": "AUDIO_EVENT",
                "title": f"{aev.get('category', 'Audio Event')} @ {aev.get('start_raw', 0)}s–{aev.get('end_raw', 0)}s — {e['filename']}",
                "detail": aev.get("description") or "",
                "evidence_id": e["id"],
                "deletable": False,
            })
        items.append({
            "id": f"ingest-{e['id']}",
            "timestamp": e["uploaded_at"],
            "source": "INGESTION",
            "title": f"Evidence ingested — {e['filename']}",
            "detail": f"Uploaded to local vault ({e['size'] // 1024} KB). SHA-256: {(e.get('sha256') or '')[:16]}…",
            "evidence_id": e["id"],
            "deletable": False,
        })
    for ev in manual_events:
        items.append({
            "id": ev["id"],
            "timestamp": _normalize_iso_guess(ev["event_time"]),
            "source": ev.get("source") or "INVESTIGATOR",
            "title": ev["title"],
            "detail": ev.get("detail") or "",
            "evidence_id": ev.get("evidence_id") or "",
            "deletable": True,
        })
    items.sort(key=lambda x: str(x.get("timestamp") or ""))
    for it in items:
        src = it.get("source") or ""
        if src in {"INGESTION", "CASE_ANCHOR", "INVESTIGATOR"}:
            conf, tu = 0.92, "known"
        elif src in {"VIDEO_ACTION", "AUDIO_EVENT"}:
            conf, tu = 0.72, "relative"
        else:
            conf, tu = 0.50, "unverified"
        it["confidence_score"] = conf
        it["certainty"] = "high" if conf >= 0.8 else ("medium" if conf >= 0.6 else "low")
        it["temporal_uncertainty"] = tu
    return items


def detect_case_anomalies(evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    anomalies: list[dict[str, str]] = []
    seen_hashes: dict[str, str] = {}
    for e in evidence:
        sha = e.get("sha256")
        if sha:
            if sha in seen_hashes:
                anomalies.append({
                    "severity": "warning",
                    "evidence_id": e["id"],
                    "title": "Duplicate cryptographic file detected",
                    "detail": f"'{e['filename']}' has the exact same SHA-256 hash as '{seen_hashes[sha]}'.",
                })
            else:
                seen_hashes[sha] = e["filename"]
        f = e.get("forensics") or {}
        for sig in f.get("tampering_signals") or []:
            anomalies.append({
                "severity": "caution",
                "evidence_id": e["id"],
                "title": f"Forensic signal on {e['filename']}",
                "detail": sig,
            })
    return anomalies


def build_link_graph(case: dict[str, Any], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Build cross-evidence entity & metadata correlation graph."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, str]] = []
    edge_set: set[tuple[str, str, str]] = set()

    def add_node(nid: str, label: str, kind: str, meta: str = "") -> None:
        if nid not in nodes:
            nodes[nid] = {"id": nid, "label": label[:42], "kind": kind, "meta": meta}

    def add_edge(src: str, dst: str, rel: str) -> None:
        key = (src, dst, rel)
        if key not in edge_set:
            edge_set.add(key)
            edges.append({"source": src, "target": dst, "relation": rel})

    case_node = f"case:{case['id']}"
    add_node(case_node, case["title"], "case", case.get("location") or "")

    for e in evidence:
        ev_node = f"ev:{e['id']}"
        add_node(ev_node, e["filename"], "evidence", e["media_type"])
        add_edge(case_node, ev_node, "CONTAINS")

        f = e.get("forensics") or {}
        exif = f.get("exif") or {}
        cam = " ".join(str(x) for x in [exif.get("Make", ""), exif.get("Model", "")] if x).strip()
        if cam:
            dev_node = f"device:{cam.lower()}"
            add_node(dev_node, cam, "device", "Capture device")
            add_edge(ev_node, dev_node, "CAPTURED_BY")

        if exif.get("Software"):
            sw = str(exif["Software"])
            sw_node = f"software:{sw.lower()}"
            add_node(sw_node, sw, "software", "EXIF Software")
            add_edge(ev_node, sw_node, "PROCESSED_WITH")

        if f.get("gps"):
            g = f["gps"]
            gps_label = f"{g['lat']}, {g['lon']}"
            gps_node = f"gps:{gps_label}"
            add_node(gps_node, gps_label, "location", "EXIF GPS")
            add_edge(ev_node, gps_node, "GEOTAGGED_AT")

        a = e.get("analysis_obj") or {}
        combined_text = " ".join([
            a.get("summary") or "",
            " ".join(str(x) for x in (a.get("observations") or [])),
            e.get("investigator_notes") or "",
        ])
        ents = dict(f.get("entities") or {})
        extra = extract_entities(combined_text)
        for k, vals in extra.items():
            ents.setdefault(k, [])
            for v in vals:
                if v not in ents[k]:
                    ents[k].append(v)

        for ent_type, vals in ents.items():
            for val in vals[:8]:
                ent_node = f"ent:{ent_type}:{val.lower()}"
                add_node(ent_node, val, ent_type, ent_type.upper())
                add_edge(ev_node, ent_node, f"MENTIONS_{ent_type.upper()}")

        for tag in [t.strip() for t in (e.get("tags") or "").split(",") if t.strip()]:
            tag_node = f"tag:{tag.lower()}"
            add_node(tag_node, f"#{tag}", "tag", "Investigator Tag")
            add_edge(ev_node, tag_node, "TAGGED")

    return {"nodes": list(nodes.values()), "edges": edges}


def analyze_with_gemini(
    path: Path,
    mime: str,
    case_title: str,
    forensics: dict[str, Any],
    focus_prompt: str = "",
) -> dict[str, Any]:
    client, err_reason = gemini_client()
    if not client:
        return build_offline_analysis_summary(path.name, mime, forensics, err_reason or "Gemini unavailable.")

    model_name = resolved_gemini_model()
    local_context = {
        "hashes": forensics.get("hashes"),
        "kind": forensics.get("kind"),
        "dimensions": f"{forensics.get('width', '?')}x{forensics.get('height', '?')}" if forensics.get("width") else None,
        "capture_timestamp": forensics.get("capture_timestamp"),
        "gps": forensics.get("gps"),
        "duration_sec": forensics.get("duration_sec"),
        "tampering_signals": forensics.get("tampering_signals"),
        "extracted_entities": forensics.get("entities"),
    }
    focus_clause = f"\nInvestigator specific focus: {focus_prompt.strip()}" if focus_prompt.strip() else ""
    prompt = f"""You are assisting a trained forensic investigator. Case: {case_title}.
Local deterministic technical metadata for this file: {json.dumps(local_context, ensure_ascii=False)}
Analyze ONLY what is directly observable in this evidence file.{focus_clause}
Strict forensic rules:
- Do NOT identify any person by name or claim biometric/facial/voice identity.
- Do NOT infer guilt, motive, or legal intent.
- Do NOT claim an object is a weapon unless visually/audibly clear, and even then mark as 'appears consistent with' requiring verification.
- Do NOT invent timestamps or events outside what is directly visible/audible/written.
- Separate direct observations from tentative investigative leads.
Return valid JSON ONLY with keys:
- "caption" (concise 1-sentence visual/audio/document description)
- "summary" (concise string)
- "observations" (array of strings, specific observable details)
- "possible_relevance" (array of strings, marked as unverified leads)
- "limitations" (array of strings, noting ambiguity, quality issues, and mandatory human verification)
- "suggested_tags" (array of 1-4 short category tags)
- "crime_category" (one of: "Robbery / Burglary", "Assault / Altercation", "Traffic / Accident", "Cyber / Intrusion", "Trespass / Tampering", "Vandalism / Property Damage", "Unclassified")
- "transcript" (verbatim audio/video speech transcript if spoken words exist, else empty string)
- "location_inference" (inferred scene/soundscape environment e.g. "Road / Street", "Bedroom / Residential", "Warehouse / Industrial", "Office / Commercial", or "Unspecified Environment")
- "facts" (object with keys: "who" (array), "where" (array), "when" (array), "actions" (array), "suspect_description" (string, clothing/appearance cues without naming anyone))
- "scenario_hypotheses" (array of 3 tentative scenario hypothesis strings marked as unverified leads)
- "translations" (if transcript is non-empty, object with keys "en", "hi", "te", "fr" giving English, Hindi, Telugu, and French translations of the transcript; else {{}})
- "scene_analysis" (object with keys: "objects_detected" (array of strings), "people_count_estimate" (string, never name anyone), "weapon_indicators" (array of strings, only if clearly observable and marked 'requires verification'), "actions_detected" (array of observable action strings))"""

    try:
        # For text/log/JSON/CSV files, pass text directly if small or upload file for media/PDF
        if mime.startswith(("text/", "application/json")):
            text_content = path.read_text(encoding="utf-8", errors="replace")[:60000]
            contents: Any = f"{prompt}\n\n--- FILE CONTENT ({path.name}) ---\n{text_content}"
        else:
            uploaded = client.files.upload(file=str(path), config={"mime_type": mime})
            contents = [uploaded, prompt]

        response = client.models.generate_content(model=model_name, contents=contents)
        raw = (getattr(response, "text", None) or "").strip()
        parsed = None
        try:
            start, end = raw.find("{"), raw.rfind("}")
            if start >= 0 and end > start:
                parsed = json.loads(raw[start : end + 1])
        except Exception:
            parsed = None

        if not isinstance(parsed, dict):
            parsed = {
                "summary": raw[:4000] or "Analysis returned non-structured text.",
                "observations": [],
                "possible_relevance": [],
                "limitations": ["Model output was not valid JSON; human review required."],
                "suggested_tags": [],
            }
        parsed["status"] = "analyzed"
        parsed["model"] = model_name
        parsed.setdefault("caption", "")
        parsed.setdefault("observations", [])
        parsed.setdefault("possible_relevance", [])
        parsed.setdefault("limitations", [])
        parsed.setdefault("suggested_tags", [])
        parsed.setdefault("transcript", "")
        parsed.setdefault("crime_category", "Unclassified")
        local_facts = extract_offline_facts(parsed.get("transcript", ""), forensics)
        if not isinstance(parsed.get("facts"), dict):
            parsed["facts"] = local_facts
        if not parsed.get("location_inference"):
            parsed["location_inference"] = parsed["facts"].get("location_inference") or local_facts.get("location_inference", "Unspecified Environment")
        if not parsed.get("scenario_hypotheses"):
            parsed["scenario_hypotheses"] = build_offline_scenario_hypotheses(path.name, forensics.get("kind", "file"), forensics, parsed["facts"])
        if forensics.get("audio_events") and not parsed.get("audio_events"):
            parsed["audio_events"] = forensics["audio_events"]
        if not isinstance(parsed.get("translations"), dict):
            parsed["translations"] = {}
        scene = parsed.get("scene_analysis") if isinstance(parsed.get("scene_analysis"), dict) else {}
        if forensics.get("scene_analysis"):
            scene = {**forensics["scene_analysis"], **scene}
        scene.setdefault("objects_count", len(scene.get("objects_detected") or []))
        scene.setdefault("weapons_count", len(scene.get("weapon_indicators") or []))
        scene.setdefault("actions_detected", [])
        if parsed.get("caption") and not scene.get("caption"):
            scene["caption"] = parsed["caption"]
        parsed["scene_analysis"] = scene
        # Merge local tampering signals so they are never hidden
        for sig in forensics.get("tampering_signals") or []:
            if sig not in parsed["limitations"]:
                parsed["limitations"].append(sig)
        return parsed
    except Exception as e:
        return build_offline_analysis_summary(
            path.name,
            mime,
            forensics,
            f"Gemini API error ({model_name}): {str(e)[:240]}. Showing local forensic inspection instead.",
        )


def _enrich_forensics_with_local_ml(path: Path, mime: str, forensics: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Run optional local RT-DETR, BLIP, and Whisper models if ENABLE_LOCAL_ML=1 and torch is installed."""
    local_transcript = ""
    local_audio_events: list[dict[str, Any]] = []
    if mime.startswith("image/"):
        det, _ = detect_objects_rtdetr(path)
        clip_loc, _ = classify_scene_clip(path)
        cap, _ = caption_image_blip(path)
        if det or cap or clip_loc:
            sc = dict(forensics.get("scene_analysis") or {})
            if det:
                sc.update(det)
            if clip_loc:
                sc["location_inference"] = clip_loc
            if cap:
                refined = refine_caption_with_groq(cap)
                sc["caption"] = refined
                sc["blip_caption"] = cap
            forensics["scene_analysis"] = sc
    elif mime.startswith("video/"):
        agg_objs: list[str] = []
        max_people = 0
        all_weapons: list[str] = []
        frame_captions: list[dict[str, Any]] = []
        for kf in (forensics.get("keyframes") or [])[:4]:
            kf_name = str(kf.get("url") or "").split("/")[-1]
            kf_path = ARTIFACTS / kf_name
            if not kf_name or not kf_path.exists():
                continue
            det, _ = detect_objects_rtdetr(kf_path)
            cap, _ = caption_image_blip(kf_path)
            if det:
                for lbl in det.get("objects_detected") or []:
                    if lbl not in agg_objs:
                        agg_objs.append(lbl)
                max_people = max(max_people, int(det.get("people_count_estimate") or 0))
                all_weapons.extend(det.get("weapon_indicators") or [])
            if cap:
                frame_captions.append({"timestamp_sec": kf.get("timestamp_sec", 0), "caption": cap})
        if agg_objs or frame_captions:
            sc = dict(forensics.get("scene_analysis") or {})
            sc["objects_detected"] = agg_objs
            sc["objects_count"] = len(agg_objs)
            sc["people_count_estimate"] = str(max_people)
            sc["weapon_indicators"] = all_weapons
            sc["weapons_count"] = len(all_weapons)
            if frame_captions:
                sc["caption"] = refine_caption_with_groq(frame_captions[0]["caption"])
                forensics["frame_captions"] = frame_captions
            forensics["scene_analysis"] = sc
    elif mime.startswith("audio/"):
        t_txt, t_segs, _ = transcribe_whisper_local(path)
        if t_txt:
            local_transcript = t_txt
            local_audio_events = t_segs
    return local_transcript, local_audio_events


def analyze_evidence_ai(
    path: Path,
    mime: str,
    case_title: str,
    forensics: dict[str, Any],
    focus_prompt: str = "",
) -> dict[str, Any]:
    """Route multimodal analysis, object detection, captioning, and Whisper transcription across Gemini, Groq & optional local ML."""
    local_tr, local_ae = _enrich_forensics_with_local_ml(path, mime, forensics)
    provider = resolved_ai_provider()
    has_gemini = bool((os.getenv("GEMINI_API_KEY") or "").strip())
    has_groq = bool(groq_api_key())

    if provider == "groq" or (provider == "auto" and has_groq and not has_gemini):
        res, err = analyze_with_groq(path, mime, case_title, forensics, ARTIFACTS, focus_prompt=focus_prompt)
        if res:
            if local_tr and not res.get("transcript"):
                res["transcript"] = local_tr
            if local_ae and not res.get("audio_events"):
                res["audio_events"] = local_ae
            return res
        if has_gemini and provider == "auto":
            return analyze_with_gemini(path, mime, case_title, forensics, focus_prompt=focus_prompt)
        out = build_offline_analysis_summary(path.name, mime, forensics, err or "Groq unavailable.")
    elif has_gemini:
        res = analyze_with_gemini(path, mime, case_title, forensics, focus_prompt=focus_prompt)
        if res.get("status") == "analyzed":
            if mime.startswith("audio/") and not res.get("transcript"):
                if has_groq:
                    t_text, t_segs, t_lang, _ = transcribe_audio_with_groq(path, mime)
                    if t_text:
                        res["transcript"] = t_text
                    if t_segs:
                        res["audio_events"] = categorize_and_deduplicate_audio_events(t_segs)
                    if t_lang:
                        res["detected_language"] = t_lang
                elif local_tr:
                    res["transcript"] = local_tr
                    if local_ae:
                        res["audio_events"] = categorize_and_deduplicate_audio_events(local_ae)
            return res
        if has_groq and provider == "auto":
            gres, _ = analyze_with_groq(path, mime, case_title, forensics, ARTIFACTS, focus_prompt=focus_prompt)
            if gres:
                return gres
        out = res
    elif has_groq:
        res, err = analyze_with_groq(path, mime, case_title, forensics, ARTIFACTS, focus_prompt=focus_prompt)
        if res:
            return res
        out = build_offline_analysis_summary(path.name, mime, forensics, err or "Groq unavailable.")
    else:
        out = build_offline_analysis_summary(path.name, mime, forensics, "No cloud AI key configured (Gemini/Groq).")

    if local_tr and not out.get("transcript"):
        out["transcript"] = local_tr
        out["facts"] = extract_offline_facts(local_tr, forensics)
        out["location_inference"] = out["facts"].get("location_inference", "Unspecified Environment")
        out["scenario_hypotheses"] = build_offline_scenario_hypotheses(path.name, forensics.get("kind", "audio"), forensics, out["facts"])
    elif (forensics.get("scene_analysis") or {}).get("location_inference"):
        out["location_inference"] = forensics["scene_analysis"]["location_inference"]
    if local_ae and not out.get("audio_events"):
        out["audio_events"] = categorize_and_deduplicate_audio_events(local_ae)
    return out


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict[str, Any]:
    client, err = gemini_client()
    groq_on = bool(groq_api_key())
    ml_info = ml_capabilities()
    return {
        "ok": True,
        "ai_provider": resolved_ai_provider(),
        "gemini_enabled": bool(os.getenv("GEMINI_API_KEY")),
        "gemini_sdk_ready": client is not None,
        "gemini_message": err or "Connected",
        "model": resolved_gemini_model(),
        "groq_enabled": groq_on,
        "groq_model": resolved_groq_model(),
        "groq_whisper_model": resolved_groq_whisper_model(),
        "ml_local": ml_info,
        "capabilities": {
            "sha256_custody": True,
            "exif_gps": True,
            "ela_tampering": True,
            "video_keyframes": True,
            "audio_waveform": True,
            "document_entities": True,
            "link_graph": True,
            "threejs_3d_graph": True,
            "groq_llm": groq_on,
            "groq_whisper": groq_on,
            "local_pytorch_ml": ml_info["ready"],
        },
    }


@app.post("/api/settings")
def update_settings(payload: dict[str, Any]) -> dict[str, Any]:
    provider = str(payload.get("ai_provider", "")).strip().lower()
    if provider in {"auto", "gemini", "groq"}:
        os.environ["AI_PROVIDER"] = provider

    api_key = str(payload.get("gemini_api_key", "")).strip()
    model = str(payload.get("gemini_model", "")).strip() or "gemini-4-hydrogen"
    if api_key:
        os.environ["GEMINI_API_KEY"] = api_key
    elif payload.get("clear_key"):
        os.environ.pop("GEMINI_API_KEY", None)
    os.environ["GEMINI_MODEL"] = model

    groq_key = str(payload.get("groq_api_key", "")).strip()
    groq_model = str(payload.get("groq_model", "")).strip() or resolved_groq_model()
    if groq_key:
        os.environ["GROQ_API_KEY"] = groq_key
    elif payload.get("clear_key"):
        os.environ.pop("GROQ_API_KEY", None)
    os.environ["GROQ_MODEL"] = groq_model

    env_path = ROOT / ".env"
    lines = [
        f"AI_PROVIDER={resolved_ai_provider()}",
        f"GEMINI_API_KEY={os.environ.get('GEMINI_API_KEY', '')}",
        f"GEMINI_MODEL={resolved_gemini_model()}",
        f"GROQ_API_KEY={os.environ.get('GROQ_API_KEY', '')}",
        f"GROQ_MODEL={resolved_groq_model()}",
        f"MAX_UPLOAD_MB={MAX_MB}",
    ]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    client, err = gemini_client()
    groq_on = bool(groq_api_key())
    return {
        "ok": True,
        "ai_provider": resolved_ai_provider(),
        "gemini_enabled": bool(os.getenv("GEMINI_API_KEY")),
        "gemini_sdk_ready": client is not None,
        "gemini_message": err or "Connected",
        "model": resolved_gemini_model(),
        "groq_enabled": groq_on,
        "groq_model": resolved_groq_model(),
        "groq_whisper_model": resolved_groq_whisper_model(),
    }


@app.get("/api/cases")
def list_cases(q: str = "", status: str = "") -> list[dict[str, Any]]:
    with db() as c:
        rows = c.execute(
            """SELECT ca.*,
              (SELECT COUNT(*) FROM evidence e WHERE e.case_id=ca.id) AS evidence_count,
              (SELECT COUNT(*) FROM evidence e WHERE e.case_id=ca.id AND e.verification_status='Human Verified') AS verified_count
              FROM cases ca ORDER BY ca.created_at DESC"""
        ).fetchall()
    out = [dict(r) for r in rows]
    ql = q.strip().lower()
    if ql:
        out = [
            ca
            for ca in out
            if ql in (ca.get("title") or "").lower()
            or ql in (ca.get("location") or "").lower()
            or ql in (ca.get("notes") or "").lower()
            or ql in (ca.get("investigator") or "").lower()
        ]
    if status.strip():
        out = [ca for ca in out if (ca.get("status") or "").lower() == status.strip().lower()]
    return out


@app.post("/api/cases")
def create_case(payload: dict[str, Any]) -> dict[str, str]:
    title = str(payload.get("title", "")).strip()
    if not title:
        raise HTTPException(400, "Case title is required")
    cid = str(uuid.uuid4())
    ts = utc_now_iso()
    location = str(payload.get("location", ""))[:300]
    incident_date = str(payload.get("incident_date", ""))[:100]
    notes = str(payload.get("notes", ""))[:4000]
    status = str(payload.get("status", "Open"))[:40] or "Open"
    priority = str(payload.get("priority", "Standard"))[:40] or "Standard"
    investigator = str(payload.get("investigator", "Lead Investigator"))[:120] or "Lead Investigator"

    with db() as c:
        c.execute(
            "INSERT INTO cases(id,title,location,incident_date,notes,status,priority,investigator,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (cid, title, location, incident_date, notes, status, priority, investigator, ts, ts),
        )
    log_audit(cid, "CASE_CREATED", f"Created case '{title}' (Priority: {priority})", actor=investigator)
    return {"id": cid, "title": title}


@app.patch("/api/cases/{case_id}")
def update_case(case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with db() as c:
        row = c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Case not found")
        cur = dict(row)
        title = str(payload.get("title", cur["title"])).strip() or cur["title"]
        location = str(payload.get("location", cur["location"]))[:300]
        incident_date = str(payload.get("incident_date", cur["incident_date"]))[:100]
        notes = str(payload.get("notes", cur["notes"]))[:4000]
        status = str(payload.get("status", cur.get("status", "Open")))[:40]
        priority = str(payload.get("priority", cur.get("priority", "Standard")))[:40]
        investigator = str(payload.get("investigator", cur.get("investigator", "Lead Investigator")))[:120]
        ts = utc_now_iso()
        c.execute(
            "UPDATE cases SET title=?,location=?,incident_date=?,notes=?,status=?,priority=?,investigator=?,updated_at=? WHERE id=?",
            (title, location, incident_date, notes, status, priority, investigator, ts, case_id),
        )
    log_audit(case_id, "CASE_UPDATED", f"Updated metadata (Status: {status}, Priority: {priority})", actor=investigator)
    return {"ok": True}


@app.delete("/api/cases/{case_id}")
def delete_case(case_id: str) -> dict[str, bool]:
    with db() as c:
        case = c.execute("SELECT id FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise HTTPException(404, "Case not found")
        evs = c.execute("SELECT id, stored_name FROM evidence WHERE case_id=?", (case_id,)).fetchall()
        for e in evs:
            fp = UPLOADS / e["stored_name"]
            if fp.exists():
                fp.unlink(missing_ok=True)
            for art in ARTIFACTS.glob(f"{e['id']}_*"):
                art.unlink(missing_ok=True)
        (REPORTS / f"CrimeVision_{case_id[:8]}.pdf").unlink(missing_ok=True)
        c.execute("DELETE FROM evidence WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM messages WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM timeline_events WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM audit_log WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM hypotheses WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM cases WHERE id=?", (case_id,))
    return {"ok": True}


@app.get("/api/cases/{case_id}")
def get_case(case_id: str) -> dict[str, Any]:
    with db() as c:
        case_row = c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case_row:
            raise HTTPException(404, "Case not found")
        msgs = c.execute("SELECT role,content,created_at FROM messages WHERE case_id=? ORDER BY id", (case_id,)).fetchall()
        manual_tl = c.execute("SELECT * FROM timeline_events WHERE case_id=? ORDER BY event_time", (case_id,)).fetchall()
        audit_logs = c.execute("SELECT * FROM audit_log WHERE case_id=? ORDER BY id", (case_id,)).fetchall()
        hyps = c.execute("SELECT * FROM hypotheses WHERE case_id=? ORDER BY created_at DESC", (case_id,)).fetchall()

    case = dict(case_row)
    ev = evidence_rows(case_id)
    timeline = build_unified_timeline(case, ev, [dict(x) for x in manual_tl])
    anomalies = detect_case_anomalies(ev)
    graph = build_link_graph(case, ev)

    breakdown = {"image": 0, "video": 0, "audio": 0, "document": 0}
    gps_points = []
    verified_count = 0
    for item in ev:
        mt = item.get("media_type") or ""
        if mt.startswith("image/"):
            breakdown["image"] += 1
        elif mt.startswith("video/"):
            breakdown["video"] += 1
        elif mt.startswith("audio/"):
            breakdown["audio"] += 1
        else:
            breakdown["document"] += 1
        if item.get("verification_status") == "Human Verified":
            verified_count += 1
        g = (item.get("forensics") or {}).get("gps")
        if g:
            gps_points.append({"filename": item["filename"], "evidence_id": item["id"], "lat": g["lat"], "lon": g["lon"]})

    analytics = {
        "total_evidence": len(ev),
        "verified_count": verified_count,
        "verification_pct": round((verified_count / len(ev)) * 100) if ev else 0,
        "breakdown": breakdown,
        "anomaly_count": len(anomalies),
        "entity_nodes": sum(1 for n in graph["nodes"] if n["kind"] not in ("case", "evidence")),
        "gps_points": gps_points,
    }
    try:
        board = json.loads(case.get("board_json") or "{}")
    except Exception:
        board = {}
    celestial = compute_celestial_context(case.get("incident_date") or case.get("created_at"))
    classification = classify_case_incident(case, ev)
    consistency = check_multimodal_consistency(ev)
    sync_json_store()
    return {
        "case": case,
        "evidence": ev,
        "messages": [dict(m) for m in msgs],
        "timeline": timeline,
        "audit_logs": [dict(a) for a in audit_logs],
        "hypotheses": [dict(h) for h in hyps],
        "anomalies": anomalies,
        "graph": graph,
        "analytics": analytics,
        "celestial": celestial,
        "classification": classification,
        "consistency": consistency,
        "board": board,
    }


@app.get("/api/celestial")
def get_celestial(ts: str = "") -> dict[str, Any]:
    return compute_celestial_context(ts or None)


@app.patch("/api/cases/{case_id}/board")
def save_board(case_id: str, payload: dict[str, Any]) -> dict[str, bool]:
    with db() as c:
        row = c.execute("SELECT id FROM cases WHERE id=?", (case_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Case not found")
        c.execute("UPDATE cases SET board_json=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), case_id))
    return {"ok": True}


@app.post("/api/demo-case")
def create_demo_case() -> dict[str, str]:
    """Generate a rich, 100%-working interactive thriller investigation with multimodal evidence."""
    import io
    import wave
    import numpy as np
    from PIL import Image, ImageDraw

    cid = str(uuid.uuid4())
    ts = utc_now_iso()
    title = "Operation Midnight Observatory"
    with db() as c:
        c.execute(
            "INSERT INTO cases(id,title,location,incident_date,notes,status,priority,investigator,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                cid,
                title,
                "Jantar Mantar Observatory Wing, New Delhi",
                "2026-12-14T22:40:00",
                "Vault alarm triggered during lunar eclipse prep. Review camera metadata, audio dispatch, and access logs.",
                "Active Analysis",
                "Critical",
                "Insp. Vikramaditya",
                ts,
                ts,
            ),
        )
    log_audit(cid, "CASE_CREATED", "Initialized Demo Thriller Case 'Operation Midnight Observatory'", actor="Insp. Vikramaditya")

    # 1. Generate synthetic scene image with EXIF + GPS + Photoshop tag for ELA/EXIF demo
    img = Image.new("RGB", (520, 340), (14, 22, 44))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 60, 480, 290], outline=(88, 175, 240), width=3)
    draw.ellipse([360, 35, 430, 105], fill=(245, 196, 81))
    draw.rectangle([170, 125, 310, 275], fill=(34, 52, 92), outline=(251, 113, 133), width=3)
    draw.text((62, 78), "OBSERVATORY VAULT CAM #04 // 22:41:08", fill=(159, 247, 239))
    draw.text((185, 190), "SEAL BROKEN", fill=(255, 138, 152))
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS R5"
    exif[0x0131] = "Adobe Photoshop 25.4"
    exif[0x0132] = "2026:12:14 22:41:08"
    img_buf = io.BytesIO()
    img.save(img_buf, format="JPEG", exif=exif, quality=90)
    img_bytes = img_buf.getvalue()

    # 2. Generate synthetic WAV dispatch audio clip
    wav_buf = io.BytesIO()
    rate = 8000
    t = np.linspace(0, 2.2, int(rate * 2.2), endpoint=False)
    sig = 0.4 * np.sin(2 * np.pi * 520 * t) * (np.sin(2 * np.pi * 2.5 * t) > 0) + 0.15 * np.sin(2 * np.pi * 880 * t)
    samples = (np.clip(sig, -1, 1) * 28000).astype(np.int16)
    with wave.open(wav_buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    wav_bytes = wav_buf.getvalue()

    # 3. Generate security access log with rich entities
    log_bytes = (
        "2026-12-14T22:38:12Z KEYCARD_PING gate=EAST_DOME badge=OP-774 user=arjun.mehta@observatory.org ip=10.44.19.88\n"
        "2026-12-14T22:41:08Z VAULT_SENSOR_TRIP sector=ASTRO_RELIC_02 gps=28.6271, 77.2166\n"
        "2026-12-14T22:43:51Z OUTBOUND_SYNC url=https://relay-node.example.org/upload phone=+91-98110-44219\n"
        "2026-12-14T22:45:00Z ALARM_OVERRIDE hash=9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08\n"
    ).encode("utf-8")

    # 4. Generate synthetic CCTV video clip with motion spike for Video Action Timeline demo
    import tempfile
    import cv2
    tmp_vid = Path(tempfile.gettempdir()) / f"demo_{cid[:8]}.mp4"
    vw = cv2.VideoWriter(str(tmp_vid), cv2.VideoWriter_fourcc(*"mp4v"), 8.0, (320, 180))
    for fi in range(24):
        frame = np.full((180, 320, 3), (24, 18, 12), dtype=np.uint8)
        if 8 <= fi <= 16:
            x0 = 40 + (fi - 8) * 24
            cv2.rectangle(frame, (x0, 55), (x0 + 55, 145), (80, 210, 250), -1)
        cv2.putText(frame, f"CAM-02 22:41:{fi:02d}", (14, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 230, 255), 1)
        vw.write(frame)
    vw.release()
    vid_bytes = tmp_vid.read_bytes() if tmp_vid.exists() else b""
    tmp_vid.unlink(missing_ok=True)

    demo_files = [
        ("vault_cam_04.jpg", "image/jpeg", img_bytes),
        ("security_dispatch.wav", "audio/wav", wav_bytes),
        ("observatory_access.log", "text/plain", log_bytes),
    ]
    if vid_bytes:
        demo_files.insert(1, ("perimeter_cctv_02.mp4", "video/mp4", vid_bytes))
    ev_map: dict[str, str] = {}
    for fname, mime, data in demo_files:
        eid = str(uuid.uuid4())
        stored = f"{eid}{Path(fname).suffix}"
        fp = UPLOADS / stored
        fp.write_bytes(data)
        forensics = run_local_forensics(fp, mime, ARTIFACTS, eid)
        if mime == "image/jpeg":
            forensics["gps"] = {"lat": 28.6271, "lon": 77.2166}
        analysis = build_offline_analysis_summary(fname, mime, forensics, "Demo case local deterministic forensics active (configure Gemini API Key in AI Settings for cloud multimodal pass).")
        transcript_text = ""
        if mime == "audio/wav":
            transcript_text = "[00:00.2 - 00:01.8] Security Dispatch Unit 4: 'East Dome vault seal triggered at 22:41. Camera #04 feed shows possible metadata edit — requesting forensic check.'"
            analysis["transcript"] = transcript_text
        hashes = forensics.get("hashes", {})
        with db() as c:
            c.execute(
                """INSERT INTO evidence(
                  id,case_id,filename,stored_name,media_type,size,uploaded_at,
                  sha256,md5,forensics_json,analysis,status,verification_status,tags,transcript
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (eid, cid, fname, stored, mime, len(data), utc_now_iso(), hashes.get("sha256", ""), hashes.get("md5", ""), json.dumps(forensics, ensure_ascii=False), json.dumps(analysis, ensure_ascii=False), "local_forensics_only", "Pending Review", "Demo, Observatory", transcript_text),
            )
        ev_map[fname] = eid
        log_audit(cid, "EVIDENCE_INGESTED", f"Ingested '{fname}' ({mime}, SHA-256: {hashes.get('sha256', '')[:16]}…)", actor="Insp. Vikramaditya")

    img_id = ev_map["vault_cam_04.jpg"]
    aud_id = ev_map["security_dispatch.wav"]
    log_id = ev_map["observatory_access.log"]
    vid_id = ev_map.get("perimeter_cctv_02.mp4")

    with db() as c:
        c.execute(
            "INSERT INTO timeline_events(id,case_id,event_time,title,detail,source,evidence_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), cid, "2026-12-14T22:38:12", "East Dome Keycard Ping", "Badge OP-774 accessed East Dome 3 minutes before vault sensor trip.", "INVESTIGATOR", log_id, utc_now_iso()),
        )
        c.execute(
            "INSERT INTO hypotheses(id,case_id,title,rationale,status,confidence,linked_evidence,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), cid, "Image Metadata Altered After Capture", "EXIF Software tag shows Adobe Photoshop 25.4 on vault_cam_04.jpg; check ELA split-slider.", "Active Lead", 82, img_id, utc_now_iso()),
        )
        c.execute(
            "INSERT INTO hypotheses(id,case_id,title,rationale,status,confidence,linked_evidence,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), cid, "Coordinated External Relay Upload", "Access log records outbound HTTPS upload 163s after vault sensor triggered.", "Needs Verification", 68, log_id, utc_now_iso()),
        )
        positions = {
            img_id: {"x": 45, "y": 45},
            aud_id: {"x": 340, "y": 45},
            log_id: {"x": 195, "y": 245},
        }
        threads = [
            {"from": img_id, "to": log_id, "color": "crimson", "label": "22:41:08 Sync"},
            {"from": aud_id, "to": log_id, "color": "gold", "label": "Dispatch Alert"},
        ]
        if vid_id:
            positions[vid_id] = {"x": 610, "y": 65}
            threads.append({"from": vid_id, "to": img_id, "color": "cyan", "label": "Motion Match"})
        board_init = {"positions": positions, "threads": threads}
        c.execute("UPDATE cases SET board_json=? WHERE id=?", (json.dumps(board_init), cid))
    sync_json_store()
    return {"id": cid, "title": title}


def _is_supported_evidence(filename: str, mime: str) -> tuple[bool, str]:
    ext = Path(filename or "").suffix.lower()
    if mime.startswith(("image/", "video/", "audio/")):
        return True, mime
    if mime in ALLOWED_DOC_MIMES or ext in ALLOWED_DOC_EXTS:
        guessed = mimetypes.guess_type(filename)[0] or mime or "text/plain"
        return True, guessed
    return False, mime


@app.post("/api/cases/{case_id}/evidence")
async def upload_evidence(case_id: str, files: list[UploadFile] = File(...)) -> dict[str, Any]:
    with db() as c:
        case_row = c.execute("SELECT title, investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case_row:
            raise HTTPException(404, "Case not found")
        case_title = case_row["title"]
        actor = case_row["investigator"] or "Investigator"

    results = []
    for f in files:
        content = await f.read()
        if not content:
            continue
        if len(content) > MAX_MB * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} exceeds {MAX_MB} MB limit")
        raw_mime = f.content_type or mimetypes.guess_type(f.filename or "")[0] or "application/octet-stream"
        ok, mime = _is_supported_evidence(f.filename or "evidence", raw_mime)
        if not ok:
            raise HTTPException(415, f"Unsupported evidence type: {mime}")

        eid = str(uuid.uuid4())
        ext = Path(f.filename or "evidence").suffix[:12]
        stored = f"{eid}{ext}"
        path = UPLOADS / stored
        path.write_bytes(content)

        forensics = run_local_forensics(path, mime, ARTIFACTS, eid)
        hashes = forensics.get("hashes", {})
        analysis = analyze_evidence_ai(path, mime, case_title, forensics)
        status = analysis.get("status", "local_forensics_only")
        auto_tags = ", ".join(str(t) for t in (analysis.get("suggested_tags") or [])[:4])
        transcript_text = str(analysis.get("transcript") or "")

        with db() as c:
            c.execute(
                """INSERT INTO evidence(
                  id,case_id,filename,stored_name,media_type,size,uploaded_at,
                  sha256,md5,forensics_json,analysis,status,verification_status,tags,transcript
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    eid,
                    case_id,
                    f.filename or "evidence",
                    stored,
                    mime,
                    len(content),
                    utc_now_iso(),
                    hashes.get("sha256", ""),
                    hashes.get("md5", ""),
                    json.dumps(forensics, ensure_ascii=False),
                    json.dumps(analysis, ensure_ascii=False),
                    status,
                    "Pending Review",
                    auto_tags,
                    transcript_text,
                ),
            )
        log_audit(
            case_id,
            "EVIDENCE_INGESTED",
            f"Ingested '{f.filename}' ({mime}, {len(content)} B, SHA-256: {hashes.get('sha256', '')[:16]}…)",
            actor=actor,
        )
        results.append({"id": eid, "filename": f.filename, "analysis": analysis, "forensics": forensics, "status": status})

    return {"uploaded": results}


@app.post("/api/cases/{case_id}/evidence/{evidence_id}/reanalyze")
def reanalyze_evidence(case_id: str, evidence_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    focus = str(payload.get("focus_prompt", ""))[:600]
    with db() as c:
        case_row = c.execute("SELECT title, investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        ev_row = c.execute("SELECT * FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id)).fetchone()
    if not case_row or not ev_row:
        raise HTTPException(404, "Case or evidence not found")

    path = UPLOADS / ev_row["stored_name"]
    if not path.exists():
        raise HTTPException(404, "Stored evidence file is missing on disk")

    forensics = run_local_forensics(path, ev_row["media_type"], ARTIFACTS, evidence_id)
    analysis = analyze_evidence_ai(path, ev_row["media_type"], case_row["title"], forensics, focus_prompt=focus)
    status = analysis.get("status", "local_forensics_only")
    transcript_text = str(analysis.get("transcript") or ev_row["transcript"] or "")
    with db() as c:
        c.execute(
            "UPDATE evidence SET forensics_json=?, analysis=?, status=?, transcript=? WHERE id=?",
            (json.dumps(forensics, ensure_ascii=False), json.dumps(analysis, ensure_ascii=False), status, transcript_text, evidence_id),
        )
    log_audit(
        case_id,
        "EVIDENCE_REANALYZED",
        f"Re-analyzed '{ev_row['filename']}' (status: {status})",
        actor=case_row["investigator"] or "Investigator",
    )
    return {"ok": True, "status": status, "analysis": analysis, "forensics": forensics}


@app.post("/api/cases/{case_id}/evidence/{evidence_id}/translate")
def translate_evidence_transcript(case_id: str, evidence_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Translate an evidence transcript into English, Hindi, Telugu, and French."""
    payload = payload or {}
    with db() as c:
        ev_row = c.execute("SELECT * FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id)).fetchone()
    if not ev_row:
        raise HTTPException(404, "Evidence not found")

    try:
        analysis = json.loads(ev_row["analysis"] or "{}")
    except Exception:
        analysis = {}
    text = str(payload.get("text") or ev_row["transcript"] or analysis.get("transcript") or "").strip()
    if not text:
        raise HTTPException(400, "No transcript text available to translate")

    provider = resolved_ai_provider()
    has_groq = bool(groq_api_key())
    client, _ = gemini_client()
    translations: dict[str, str] | None = None
    note = ""

    if (provider == "groq" or (provider == "auto" and has_groq and not client)) and has_groq:
        translations, err = translate_text_with_groq(text)
        if err:
            note = err
    if translations is None and client and provider != "groq":
        try:
            prompt = (
                "Translate this forensic witness transcript into English (en), Hindi (hi), Telugu (te), and French (fr). "
                "Return valid JSON ONLY with keys \"en\", \"hi\", \"te\", \"fr\".\n\n" + text[:4000]
            )
            r = client.models.generate_content(model=resolved_gemini_model(), contents=prompt)
            raw = (getattr(r, "text", None) or "").strip()
            start, end = raw.find("{"), raw.rfind("}")
            if start >= 0 and end > start:
                obj = json.loads(raw[start : end + 1])
                translations = {lang: str(obj.get(lang) or text) for lang in ("en", "hi", "te", "fr")}
        except Exception as e:
            note = f"Gemini translation error: {str(e)[:150]}"
    if translations is None and has_groq and provider == "auto":
        translations, err = translate_text_with_groq(text)
        if err:
            note = err

    if translations is None:
        translations = {
            "en": text,
            "hi": f"[Cloud AI key needed for Hindi translation] Original: {text}",
            "te": f"[Cloud AI key needed for Telugu translation] Original: {text}",
            "fr": f"[Cloud AI key needed for French translation] Original: {text}",
        }

    analysis["translations"] = translations
    with db() as c:
        c.execute("UPDATE evidence SET analysis=? WHERE id=?", (json.dumps(analysis, ensure_ascii=False), evidence_id))
    return {"ok": True, "translations": translations, "note": note}


@app.post("/api/cases/{case_id}/evidence/{evidence_id}/ask")
def ask_single_evidence(case_id: str, evidence_id: str, payload: dict[str, Any]) -> dict[str, str]:
    """Answer an investigator question strictly grounded in one evidence item."""
    question = str(payload.get("message", "")).strip()
    if not question:
        raise HTTPException(400, "Question is required")
    with db() as c:
        ev_row = c.execute("SELECT * FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id)).fetchone()
    if not ev_row:
        raise HTTPException(404, "Evidence not found")

    try:
        forensics_obj = json.loads(ev_row["forensics_json"] or "{}")
    except Exception:
        forensics_obj = {}
    try:
        analysis_obj = json.loads(ev_row["analysis"] or "{}")
    except Exception:
        analysis_obj = {}

    ev_summary = {
        "filename": ev_row["filename"],
        "media_type": ev_row["media_type"],
        "verification_status": ev_row["verification_status"],
        "transcript": ev_row["transcript"] or analysis_obj.get("transcript") or "",
        "location_inference": analysis_obj.get("location_inference") or "",
        "facts": analysis_obj.get("facts") or {},
        "scene_analysis": analysis_obj.get("scene_analysis") or forensics_obj.get("scene_analysis") or {},
        "video_events": forensics_obj.get("video_events") or [],
        "audio_events": analysis_obj.get("audio_events") or forensics_obj.get("audio_events") or [],
        "scenario_hypotheses": analysis_obj.get("scenario_hypotheses") or [],
        "summary": analysis_obj.get("summary") or "",
        "observations": analysis_obj.get("observations") or [],
        "entities": forensics_obj.get("entities") or {},
    }

    detected_sec = parse_time_from_question(question)
    if detected_sec is not None:
        timed_hit = lookup_event_at_time(ev_summary["video_events"], ev_summary["audio_events"], detected_sec)
        if timed_hit:
            return {"answer": f"[{ev_row['filename']}] {timed_hit} (Verify against media playback.)"}

    provider = resolved_ai_provider()
    has_groq = bool(groq_api_key())
    client, _ = gemini_client()
    answer: str | None = None

    if (provider == "groq" or (provider == "auto" and has_groq and not client)) and has_groq:
        answer, _ = ask_evidence_with_groq(ev_summary, question)
    if answer is None and client and provider != "groq":
        try:
            prompt = (
                "Answer ONLY from this forensic evidence item. If unknown, say so. "
                "End with a brief human-verification note.\n\n"
                f"Evidence: {json.dumps(ev_summary, ensure_ascii=False)[:14000]}\nQuestion: {question}"
            )
            r = client.models.generate_content(model=resolved_gemini_model(), contents=prompt)
            answer = (getattr(r, "text", None) or "").strip() or None
        except Exception:
            answer = None
    if answer is None and has_groq and provider == "auto":
        answer, _ = ask_evidence_with_groq(ev_summary, question)

    if not answer:
        sc = ev_summary["scene_analysis"]
        objs = ", ".join(sc.get("objects_detected") or []) or "none detected"
        parts = [f"[{ev_row['filename']}] {ev_summary['summary']}"]
        ql = question.lower()
        if any(w in ql for w in ("object", "seen", "detect", "weapon", "person", "people", "count")):
            parts.append(
                f"Objects: {objs} (count={sc.get('objects_count', 0)}), "
                f"Persons={sc.get('people_count_estimate', '0')}, Weapons={sc.get('weapons_count', 0)}."
            )
        if ev_summary["location_inference"] and ev_summary["location_inference"] != "Unspecified Environment":
            parts.append(f"Location Inference: {ev_summary['location_inference']}.")
        if ev_summary["transcript"]:
            parts.append(f"Transcript: {ev_summary['transcript'][:400]}")
        parts.append("Note: Local deterministic response — verify against original file.")
        answer = " ".join(parts)

    return {"answer": answer}


@app.patch("/api/cases/{case_id}/evidence/{evidence_id}")
def annotate_evidence(case_id: str, evidence_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with db() as c:
        ev = c.execute("SELECT * FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id)).fetchone()
        case_row = c.execute("SELECT investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not ev or not case_row:
            raise HTTPException(404, "Evidence not found")
        cur = dict(ev)
        v_status = str(payload.get("verification_status", cur.get("verification_status", "Pending Review")))[:60]
        tags = str(payload.get("tags", cur.get("tags", "")))[:300]
        notes = str(payload.get("investigator_notes", cur.get("investigator_notes", "")))[:4000]
        transcript_text = str(payload.get("transcript", cur.get("transcript", "")))[:12000]
        bookmarks = payload.get("bookmarks")
        if bookmarks is None:
            bookmarks_json = cur.get("bookmarks_json") or "[]"
        else:
            bookmarks_json = json.dumps(bookmarks[:50], ensure_ascii=False)
        verified_obs = payload.get("verified_observations")
        if verified_obs is None:
            vo_json = cur.get("verified_observations_json") or "{}"
        else:
            vo_json = json.dumps(verified_obs, ensure_ascii=False)

        c.execute(
            """UPDATE evidence SET verification_status=?, tags=?, investigator_notes=?,
               transcript=?, bookmarks_json=?, verified_observations_json=? WHERE id=?""",
            (v_status, tags, notes, transcript_text, bookmarks_json, vo_json, evidence_id),
        )
    log_audit(
        case_id,
        "EVIDENCE_ANNOTATED",
        f"Updated '{ev['filename']}' review state -> {v_status}",
        actor=case_row["investigator"] or "Investigator",
    )
    return {"ok": True}


@app.delete("/api/cases/{case_id}/evidence/{evidence_id}")
def delete_evidence(case_id: str, evidence_id: str) -> dict[str, bool]:
    with db() as c:
        ev = c.execute("SELECT * FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id)).fetchone()
        case_row = c.execute("SELECT investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not ev or not case_row:
            raise HTTPException(404, "Evidence not found")
        fp = UPLOADS / ev["stored_name"]
        if fp.exists():
            fp.unlink(missing_ok=True)
        for art in ARTIFACTS.glob(f"{evidence_id}_*"):
            art.unlink(missing_ok=True)
        c.execute("DELETE FROM evidence WHERE id=? AND case_id=?", (evidence_id, case_id))
    log_audit(case_id, "EVIDENCE_REMOVED", f"Removed '{ev['filename']}' from locker", actor=case_row["investigator"] or "Investigator")
    sync_json_store()
    return {"ok": True}


@app.post("/api/cases/{case_id}/verify-integrity")
def verify_case_integrity(case_id: str) -> dict[str, Any]:
    with db() as c:
        case_row = c.execute("SELECT investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case_row:
            raise HTTPException(404, "Case not found")
        audit_rows = c.execute("SELECT * FROM audit_log WHERE case_id=? ORDER BY id", (case_id,)).fetchall()

    ev = evidence_rows(case_id)
    file_checks = []
    all_files_ok = True
    for e in ev:
        fp = UPLOADS / e["stored_name"]
        if not fp.exists():
            all_files_ok = False
            file_checks.append({
                "evidence_id": e["id"],
                "filename": e["filename"],
                "expected_sha256": e.get("sha256", ""),
                "current_sha256": "",
                "integrity": "MISSING",
            })
            continue
        current = compute_file_hashes(fp)["sha256"]
        expected = e.get("sha256") or current
        ok = current == expected
        if not ok:
            all_files_ok = False
        file_checks.append({
            "evidence_id": e["id"],
            "filename": e["filename"],
            "expected_sha256": expected,
            "current_sha256": current,
            "integrity": "VERIFIED" if ok else "TAMPERED",
        })

    # Verify audit hash chain
    chain_ok = True
    prev_expected = "GENESIS"
    for row in audit_rows:
        recomputed = compute_audit_hash(
            row["prev_hash"],
            row["case_id"],
            row["action"],
            row["actor"],
            row["details"],
            row["created_at"],
        )
        if row["prev_hash"] != prev_expected or row["record_hash"] != recomputed:
            chain_ok = False
            break
        prev_expected = row["record_hash"]

    log_audit(
        case_id,
        "INTEGRITY_AUDIT",
        f"Batch SHA-256 check across {len(file_checks)} file(s): files_ok={all_files_ok}, chain_ok={chain_ok}",
        actor=case_row["investigator"] or "Investigator",
    )
    return {
        "all_files_ok": all_files_ok,
        "audit_chain_ok": chain_ok,
        "checked_at": utc_now_iso(),
        "files": file_checks,
    }


@app.post("/api/cases/{case_id}/timeline")
def add_timeline_event(case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    event_time = str(payload.get("event_time", "")).strip()
    title = str(payload.get("title", "")).strip()
    if not event_time or not title:
        raise HTTPException(400, "Event timestamp and title are required")
    detail = str(payload.get("detail", ""))[:1000]
    evidence_id = str(payload.get("evidence_id", ""))[:100]
    eid = str(uuid.uuid4())
    with db() as c:
        case_row = c.execute("SELECT investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case_row:
            raise HTTPException(404, "Case not found")
        c.execute(
            "INSERT INTO timeline_events(id,case_id,event_time,title,detail,source,evidence_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (eid, case_id, event_time[:100], title[:200], detail, "INVESTIGATOR", evidence_id, utc_now_iso()),
        )
    log_audit(case_id, "TIMELINE_ADDED", f"Added timeline event '{title}' @ {event_time}", actor=case_row["investigator"] or "Investigator")
    return {"id": eid}


@app.delete("/api/cases/{case_id}/timeline/{event_id}")
def delete_timeline_event(case_id: str, event_id: str) -> dict[str, bool]:
    with db() as c:
        c.execute("DELETE FROM timeline_events WHERE id=? AND case_id=?", (event_id, case_id))
    return {"ok": True}


@app.get("/api/evidence/{evidence_id}/file")
def serve_evidence_file(evidence_id: str):
    with db() as c:
        row = c.execute("SELECT filename, stored_name, media_type FROM evidence WHERE id=?", (evidence_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Evidence not found")
    path = (UPLOADS / row["stored_name"]).resolve()
    if not str(path).startswith(str(UPLOADS.resolve())) or not path.exists():
        raise HTTPException(404, "File missing")
    return FileResponse(path, media_type=row["media_type"], filename=row["filename"])


@app.get("/api/evidence/{evidence_id}/hex")
def get_evidence_hex(evidence_id: str, offset: int = 0, length: int = 512) -> dict[str, Any]:
    with db() as c:
        row = c.execute("SELECT filename, stored_name, media_type FROM evidence WHERE id=?", (evidence_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Evidence not found")
    path = (UPLOADS / row["stored_name"]).resolve()
    if not str(path).startswith(str(UPLOADS.resolve())) or not path.exists():
        raise HTTPException(404, "File missing")
    dump = read_hex_dump(path, offset=offset, length=length)
    dump["filename"] = row["filename"]
    dump["media_type"] = row["media_type"]
    return dump


@app.post("/api/cases/{case_id}/hypotheses")
def create_hypothesis(case_id: str, payload: dict[str, Any]) -> dict[str, str]:
    title = str(payload.get("title", "")).strip()
    if not title:
        raise HTTPException(400, "Hypothesis title is required")
    hid = str(uuid.uuid4())
    rationale = str(payload.get("rationale", ""))[:2000]
    status = str(payload.get("status", "Active Lead"))[:40]
    confidence = max(0, min(100, int(payload.get("confidence", 50) or 50)))
    linked = str(payload.get("linked_evidence", ""))[:400]
    with db() as c:
        case_row = c.execute("SELECT investigator FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case_row:
            raise HTTPException(404, "Case not found")
        c.execute(
            "INSERT INTO hypotheses(id,case_id,title,rationale,status,confidence,linked_evidence,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (hid, case_id, title[:200], rationale, status, confidence, linked, utc_now_iso()),
        )
    log_audit(case_id, "HYPOTHESIS_ADDED", f"Added investigative lead '{title}' ({confidence}%)", actor=case_row["investigator"] or "Investigator")
    return {"id": hid}


@app.patch("/api/cases/{case_id}/hypotheses/{hid}")
def update_hypothesis(case_id: str, hid: str, payload: dict[str, Any]) -> dict[str, bool]:
    with db() as c:
        row = c.execute("SELECT * FROM hypotheses WHERE id=? AND case_id=?", (hid, case_id)).fetchone()
        if not row:
            raise HTTPException(404, "Hypothesis not found")
        cur = dict(row)
        status = str(payload.get("status", cur["status"]))[:40]
        confidence = max(0, min(100, int(payload.get("confidence", cur["confidence"]))))
        rationale = str(payload.get("rationale", cur["rationale"]))[:2000]
        c.execute("UPDATE hypotheses SET status=?, confidence=?, rationale=? WHERE id=?", (status, confidence, rationale, hid))
    return {"ok": True}


@app.delete("/api/cases/{case_id}/hypotheses/{hid}")
def delete_hypothesis(case_id: str, hid: str) -> dict[str, bool]:
    with db() as c:
        c.execute("DELETE FROM hypotheses WHERE id=? AND case_id=?", (hid, case_id))
    return {"ok": True}


@app.get("/api/artifacts/{filename}")
def serve_artifact(filename: str):
    safe_name = Path(filename).name
    path = (ARTIFACTS / safe_name).resolve()
    if not str(path).startswith(str(ARTIFACTS.resolve())) or not path.exists():
        raise HTTPException(404, "Artifact not found")
    mime = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=mime)


def answer_offline_forensic_query(case: dict[str, Any], ev: list[dict[str, Any]], timeline: list[dict[str, Any]], hyps: list[dict[str, Any]], anomalies: list[dict[str, Any]], question: str, err_reason: str) -> str:
    """Provide tailored, evidence-cited deterministic forensic responses even without a cloud LLM key."""
    ql = question.lower()
    cls = classify_case_incident(case, ev)
    lines = [f"[Local Forensic Intelligence — {case['title']}]"]

    if any(w in ql for w in ("tamper", "exif", "red flag", "spoof", "ela", "photoshop", "noise", "lsb", "alert")):
        lines.append("\nTampering, Metadata & Spoof Findings:")
        if anomalies:
            for a in anomalies:
                lines.append(f"• {a['title']}: {a['detail']}")
        else:
            lines.append("• No automated EXIF, ELA, or magic-byte tampering signals were flagged.")
        for e in ev:
            sw = ((e.get("forensics") or {}).get("exif") or {}).get("Software")
            if sw:
                lines.append(f"• {e['filename']}: EXIF Software tag = '{sw}'. Inspect ELA Split-Slider, Noise Residual, and LSB Plane.")

    elif any(w in ql for w in ("timeline", "gap", "contradict", "chronolog", "when", "time", "video", "action")):
        lines.append("\nChronological Events & Video Action Signals:")
        for t in timeline[:12]:
            lines.append(f"• [{t['source']}] {t['timestamp']} — {t['title']}")
        if len(timeline) < 2:
            lines.append("• Gap notice: Fewer than 2 timestamped records exist; cross-corroboration is incomplete.")

    elif any(w in ql for w in ("checklist", "verify", "next", "step", "missing")):
        pending = [e["filename"] for e in ev if e.get("verification_status") != "Human Verified"]
        lines.append("\nInvestigator Verification Checklist:")
        lines.append(f"• Pending manual verification ({len(pending)}): {', '.join(pending) if pending else 'All files verified ✓'}")
        lines.append("• Run Batch SHA-256 Audit in Custody Ledger to confirm zero disk alteration.")
        if anomalies:
            lines.append(f"• Resolve {len(anomalies)} forensic/tampering alert(s) using ELA Split-Slider & Noise Residual.")
        if hyps:
            lines.append(f"• Corroborate or rule out {len(hyps)} active investigative lead(s).")

    elif any(w in ql for w in ("entity", "entities", "ip", "email", "phone", "gps", "location", "soundscape", "map", "transcript", "audio", "witness", "suspect", "who", "where")):
        lines.append("\nExtracted Observables, Locations & Transcripts:")
        for e in ev:
            f = e.get("forensics") or {}
            a = e.get("analysis_obj") or {}
            if f.get("gps"):
                lines.append(f"• {e['filename']} GPS: {f['gps']['lat']}, {f['gps']['lon']}")
            if a.get("location_inference") and a.get("location_inference") != "Unspecified Environment":
                lines.append(f"• {e['filename']} Location Inference: {a['location_inference']}")
            if (a.get("facts") or {}).get("suspect_description"):
                lines.append(f"• {e['filename']} Suspect Cues: {a['facts']['suspect_description']}")
            if f.get("entities"):
                for k, vals in f["entities"].items():
                    lines.append(f"• {e['filename']} [{k}]: {', '.join(vals[:5])}")
            tr = e.get("transcript") or a.get("transcript")
            if tr:
                lines.append(f"• {e['filename']} Transcript: {tr}")

    else:
        lines.append(f"\nClassification Lead: {cls['primary_category']} ({cls['confidence']}% confidence — unverified)")
        lines.append(f"Evidence Locker ({len(ev)} items):")
        for e in ev[:8]:
            lines.append(
                f"• {e['filename']} ({e['media_type']}, {e.get('verification_status')}, SHA-256: {(e.get('sha256') or '')[:12]}…)"
            )
        if anomalies:
            lines.append(f"\nActive Forensic Alerts: {len(anomalies)} (ask about 'red flags' for details).")

    lines.append(f"\nNote: {err_reason} All findings require independent human verification.")
    return "\n".join(lines)


@app.post("/api/cases/{case_id}/chat")
def chat(case_id: str, payload: dict[str, Any]) -> dict[str, str]:
    question = str(payload.get("message", "")).strip()
    if not question:
        raise HTTPException(400, "Message is required")
    with db() as c:
        case = c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise HTTPException(404, "Case not found")
        c.execute("INSERT INTO messages(case_id,role,content,created_at) VALUES(?,?,?,?)", (case_id, "user", question, utc_now_iso()))
        history = c.execute("SELECT role,content FROM messages WHERE case_id=? ORDER BY id DESC LIMIT 12", (case_id,)).fetchall()
        manual_tl = c.execute("SELECT * FROM timeline_events WHERE case_id=? ORDER BY event_time", (case_id,)).fetchall()
        hyps = c.execute("SELECT * FROM hypotheses WHERE case_id=?", (case_id,)).fetchall()

    ev = evidence_rows(case_id)
    case_dict = dict(case)
    context = []
    for e in ev:
        context.append({
            "filename": e["filename"],
            "media_type": e["media_type"],
            "sha256_prefix": (e.get("sha256") or "")[:16],
            "verification_status": e.get("verification_status"),
            "tags": e.get("tags"),
            "investigator_notes": e.get("investigator_notes"),
            "transcript": e.get("transcript"),
            "forensics": {
                k: (e.get("forensics") or {}).get(k)
                for k in ("capture_timestamp", "gps", "tampering_signals", "entities", "duration_sec", "motion_peaks")
                if (e.get("forensics") or {}).get(k)
            },
            "analysis": e.get("analysis_obj") or {},
        })

    detected_sec = parse_time_from_question(question)
    timed_matches: list[str] = []
    if detected_sec is not None:
        for e in ev:
            hit = lookup_event_at_time(
                (e.get("forensics") or {}).get("video_events") or [],
                (e.get("analysis_obj") or {}).get("audio_events") or (e.get("forensics") or {}).get("audio_events") or [],
                detected_sec,
            )
            if hit:
                timed_matches.append(f"• {e['filename']}: {hit}")

    provider = resolved_ai_provider()
    has_groq = bool(groq_api_key())
    client, err_reason = gemini_client()
    answer: str | None = "\n".join(["Temporal Evidence Lookup:", *timed_matches, "\nVerify directly against original playback."]) if timed_matches else None

    if (provider == "groq" or (provider == "auto" and has_groq and not client)) and has_groq:
        answer, g_err = chat_with_groq(case_dict, context, [dict(x) for x in reversed(history)], question)
        if not answer:
            err_reason = g_err or "Groq unavailable"

    if answer is None and client and provider != "groq":
        model_name = resolved_gemini_model()
        prompt = f"""You are CrimeVision AI, a rigorous, cautious forensic evidence assistant.
Case metadata: {dict(case)}
Evidence records (treat AI observations as unverified leads, NOT established facts): {json.dumps(context, ensure_ascii=False)[:24000]}
Recent conversation: {json.dumps([dict(x) for x in reversed(history)], ensure_ascii=False)[:8000]}
Investigator question: {question}
Instructions:
- Cite specific evidence filenames when referencing findings.
- Answer strictly from the supplied case/evidence context; clearly state gaps when evidence is insufficient.
- Separate direct observations from hypotheses.
- Never identify people, assign guilt, or present EXIF/model timestamps as verified facts.
- End with a concise human-verification reminder."""
        try:
            r = client.models.generate_content(model=model_name, contents=prompt)
            answer = (getattr(r, "text", None) or "").strip() or None
        except Exception as e:
            err_reason = f"Gemini service error: {str(e)[:200]}"

    if answer is None and has_groq and provider == "auto":
        answer, g_err = chat_with_groq(case_dict, context, [dict(x) for x in reversed(history)], question)
        if not answer and g_err:
            err_reason = g_err

    if not answer:
        timeline = build_unified_timeline(case_dict, ev, [dict(x) for x in manual_tl])
        anomalies = detect_case_anomalies(ev)
        answer = answer_offline_forensic_query(case_dict, ev, timeline, [dict(h) for h in hyps], anomalies, question, err_reason or "Offline mode")

    with db() as c:
        c.execute("INSERT INTO messages(case_id,role,content,created_at) VALUES(?,?,?,?)", (case_id, "assistant", answer, utc_now_iso()))
    log_audit(case_id, "CHAT_QUERY", f"Investigator asked: {question[:120]}", actor=case["investigator"] or "Investigator")
    return {"answer": answer}


@app.get("/api/cases/{case_id}/report")
def report(case_id: str):
    data = get_case(case_id)
    out = REPORTS / f"CrimeVision_{case_id[:8]}.pdf"
    build_case_pdf_report(
        out,
        data["case"],
        data["evidence"],
        data["timeline"],
        data["audit_logs"],
        data["messages"],
        data.get("hypotheses"),
        data.get("classification"),
    )
    log_audit(case_id, "REPORT_EXPORTED", f"Exported PDF dossier {out.name}", actor=data["case"].get("investigator") or "Investigator")
    return FileResponse(out, media_type="application/pdf", filename=out.name)


@app.get("/api/cases/{case_id}/bundle")
def export_bundle(case_id: str):
    data = get_case(case_id)
    log_audit(case_id, "BUNDLE_EXPORTED", "Exported JSON forensic manifest & link graph", actor=data["case"].get("investigator") or "Investigator")
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": f'attachment; filename="CrimeVision_{case_id[:8]}_manifest.json"'},
    )


if __name__ == "__main__":
    import socket
    import uvicorn

    req_port = int(os.getenv("PORT", "8000"))
    chosen = req_port
    for candidate in [req_port, 8001, 8008, 8080, 8085, 8888]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", candidate))
                chosen = candidate
                break
            except OSError:
                continue
    uvicorn.run("app:app", host="127.0.0.1", port=chosen, reload=True)

