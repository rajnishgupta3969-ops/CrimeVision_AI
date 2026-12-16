"""Unit and integration tests covering CrimeVision AI Milestones 1-6."""
import json
import os
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "CrimeVision_AI"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.chdir(APP_DIR)

import ai_engines  # noqa: E402
import app as backend  # noqa: E402
import forensics  # noqa: E402
import ml_pipeline  # noqa: E402


class CrimeVisionMilestoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(backend.app)

    def test_m1_health_and_dashboard(self) -> None:
        r_home = self.client.get("/")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("CrimeVision AI", r_home.text)

        r_health = self.client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        data = r_health.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["capabilities"]["sha256_custody"])
        self.assertTrue(data["capabilities"]["threejs_3d_graph"])
        self.assertIn("ml_local", data)
        self.assertFalse(ml_pipeline.ml_capabilities()["ready"])
        det, reason = ml_pipeline.detect_objects_rtdetr(Path("nonexistent.jpg"))
        self.assertIsNone(det)
        self.assertIn("ENABLE_LOCAL_ML", reason or "")

    def test_m2_local_ml_mock_enrichment(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = Path(td) / "mock.jpg"
            Image.new("RGB", (120, 90), (20, 30, 40)).save(img_path)
            meta = forensics.run_local_forensics(img_path, "image/jpeg", Path(td), "mock_ml")
            with patch.object(backend, "detect_objects_rtdetr", return_value=({
                "objects_detected": ["person", "knife"],
                "objects_count": 2,
                "people_count_estimate": "1",
                "weapon_indicators": ["knife (0.88 — requires verification)"],
                "weapons_count": 1,
                "detector_backend": "RT-DETR (mock)",
            }, None)), patch.object(backend, "classify_scene_clip", return_value=("Office / Commercial", None)), patch.object(backend, "caption_image_blip", return_value=("A person in a dimly lit room.", None)):
                res = backend.analyze_evidence_ai(img_path, "image/jpeg", "ML Test Case", meta)
                self.assertEqual(res["scene_analysis"]["people_count_estimate"], "1")
                self.assertEqual(res["scene_analysis"]["weapons_count"], 1)
                self.assertEqual(res["scene_analysis"]["caption"], "A person in a dimly lit room.")
                self.assertEqual(res["location_inference"], "Office / Commercial")

    def test_m2_image_forensics_caption_and_hypotheses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            img_path = td_path / "scene.jpg"
            arr = np.zeros((180, 260, 3), dtype=np.uint8)
            cv2.rectangle(arr, (30, 40), (140, 140), (220, 200, 180), -1)
            cv2.imwrite(str(img_path), arr)

            meta = forensics.run_local_forensics(img_path, "image/jpeg", td_path, "test_img")
            self.assertEqual(meta["kind"], "image")
            self.assertIn("caption", meta["scene_analysis"])
            self.assertGreaterEqual(meta["scene_analysis"]["salient_regions"], 1)
            self.assertIn("objects_count", meta["scene_analysis"])
            self.assertIn("weapons_count", meta["scene_analysis"])
            self.assertIn("ela_image", meta["artifacts"])

            summary = forensics.build_offline_analysis_summary("scene.jpg", "image/jpeg", meta, "offline")
            self.assertEqual(len(summary["scenario_hypotheses"]), 3)

    def test_m3_audio_forensics_whisper_location_and_facts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            wav_path = td_path / "witness.wav"
            rate = 8000
            with wave.open(str(wav_path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                frames = bytearray()
                for i in range(rate):
                    amp = int(12000 * np.sin(2 * np.pi * 440 * i / rate)) if 1600 <= i <= 5600 else 0
                    frames.extend(struct.pack("<h", amp))
                w.writeframes(bytes(frames))

            meta = forensics.analyze_audio_forensics(wav_path, td_path, "test_wav")
            self.assertEqual(meta["kind"], "audio")
            self.assertTrue(meta["waveform_exact"])
            self.assertGreaterEqual(len(meta["speech_segments"]), 1)
            self.assertGreaterEqual(len(meta["audio_events"]), 1)
            wav16 = ml_pipeline._load_wav_16khz(wav_path)
            self.assertIsNotNone(wav16)
            self.assertEqual(wav16["sampling_rate"], 16000)
            self.assertEqual(len(wav16["array"]), 16000)

            facts = forensics.extract_offline_facts(
                "Witness reported suspect in black hoodie running near street traffic at 2026-12-15T22:10:00",
                meta,
            )
            self.assertEqual(facts["location_inference"], "Road / Street")
            self.assertIn("hoodie", facts["suspect_description"])

            def fake_http(url, headers, body, timeout=60.0):
                if "audio/transcriptions" in url:
                    return 200, json.dumps({
                        "text": "He ran across the street wearing a dark jacket.",
                        "language": "en",
                        "segments": [{"start": 0.2, "end": 1.4, "text": "He ran across the street wearing a dark jacket."}],
                    })
                return 200, json.dumps({"choices": [{"message": {"content": json.dumps({
                    "caption": "Witness street statement.",
                    "summary": "Witness describes suspect fleeing on street.",
                    "observations": ["Suspect wore dark jacket."],
                    "possible_relevance": ["Corroborates street departure."],
                    "limitations": ["Unverified witness statement."],
                    "suggested_tags": ["witness", "street"],
                    "crime_category": "Robbery / Burglary",
                    "location_inference": "Road / Street",
                    "facts": {"who": ["Unidentified male"], "where": ["Road / Street"], "when": [], "actions": ["fleeing"], "suspect_description": "dark jacket"},
                    "scenario_hypotheses": ["H1", "H2", "H3"],
                    "scene_analysis": {"objects_detected": [], "people_count_estimate": "1", "weapon_indicators": []},
                })}}]})

            with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_mock", "AI_PROVIDER": "groq"}), patch.object(ai_engines, "_http_post", side_effect=fake_http):
                res, err = ai_engines.analyze_with_groq(wav_path, "audio/wav", "Test Case", meta, td_path)
                self.assertIsNone(err)
                self.assertEqual(res["location_inference"], "Road / Street")
                self.assertEqual(len(res["audio_events"]), 1)
                self.assertIn(res["audio_events"][0]["category"], ("Identification", "Spatial Movement"))
                self.assertEqual(len(res["scenario_hypotheses"]), 3)

            deduped = forensics.categorize_and_deduplicate_audio_events([
                {"start_raw": 1.0, "end_raw": 2.0, "category": "Speech Transcript", "description": "Suspect threatened victim with knife."},
                {"start_raw": 1.1, "end_raw": 2.0, "category": "Speech Transcript", "description": "Suspect threatened victim with knife."},
                {"start_raw": 3.0, "end_raw": 4.0, "category": "Speech Transcript", "description": "Wore a dark hoodie."},
                {"start_raw": 5.0, "end_raw": 6.0, "category": "Speech Transcript", "description": "Ran across the street."},
            ])
            self.assertEqual(len(deduped), 3)
            self.assertEqual(deduped[0]["category"], "Aggression")
            self.assertEqual(deduped[1]["category"], "Identification")
            self.assertEqual(deduped[2]["category"], "Spatial Movement")

    def test_m4_video_timeline_and_classification(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            vid_path = td_path / "cam.mp4"
            vw = cv2.VideoWriter(str(vid_path), cv2.VideoWriter_fourcc(*"mp4v"), 4.0, (160, 120))
            for i in range(12):
                frame = np.zeros((120, 160, 3), dtype=np.uint8)
                if i >= 6:
                    cv2.rectangle(frame, (20 + i * 5, 20), (80 + i * 5, 90), (255, 255, 255), -1)
                vw.write(frame)
            vw.release()

            meta = forensics.analyze_video_forensics(vid_path, td_path, "test_vid")
            self.assertEqual(meta["kind"], "video")
            self.assertGreaterEqual(len(meta["video_events"]), 2)
            self.assertIn("time_mmss", meta["video_events"][0])
            self.assertGreaterEqual(len(meta["keyframes"]), 2)

            cls = forensics.classify_case_incident(
                {"title": "Warehouse break-in", "location": "Dock", "notes": "forced entry near gate"},
                [],
            )
            self.assertEqual(cls["primary_category"], "Robbery / Burglary")

            self.assertEqual(forensics.parse_time_from_question("What happened at 00:12?"), 12.0)
            self.assertEqual(forensics.parse_time_from_question("Who appeared at 5.5s?"), 5.5)
            hit = forensics.lookup_event_at_time(meta["video_events"], [], 1.0)
            self.assertIsNotNone(hit)

            with patch.object(backend, "detect_objects_rtdetr", return_value=({
                "objects_detected": ["Human", "handbag"],
                "objects_count": 2,
                "people_count_estimate": "1",
                "weapon_indicators": [],
                "weapons_count": 0,
            }, None)), patch.object(backend, "caption_image_blip", return_value=("A person carrying a bag.", None)):
                old_art = backend.ARTIFACTS
                backend.ARTIFACTS = td_path
                try:
                    backend._enrich_forensics_with_local_ml(vid_path, "video/mp4", meta)
                finally:
                    backend.ARTIFACTS = old_art
                self.assertIn("Human", meta["scene_analysis"]["objects_detected"])
                self.assertEqual(meta["scene_analysis"]["people_count_estimate"], "1")

    def test_m5_m6_case_fusion_chat_audit_and_pdf_export(self) -> None:
        create = self.client.post("/api/cases", json={
            "title": "_Integration Test Case_",
            "location": "Main Street",
            "incident_date": "2026-12-16T10:00:00",
            "notes": "Automated test case",
            "priority": "Standard",
            "investigator": "Test Runner",
        })
        self.assertEqual(create.status_code, 200)
        cid = create.json()["id"]
        try:
            with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
                tf.write(b"Log entry 2026-12-16T10:05:00 from 192.168.1.55 contact test@example.com\n")
                tf_path = Path(tf.name)
            try:
                with tf_path.open("rb") as fh:
                    up = self.client.post(f"/api/cases/{cid}/evidence", files={"files": ("server.log", fh, "text/plain")})
                self.assertEqual(up.status_code, 200)
                eid = up.json()["uploaded"][0]["id"]
            finally:
                tf_path.unlink(missing_ok=True)

            case_detail = self.client.get(f"/api/cases/{cid}").json()
            self.assertGreaterEqual(len(case_detail["graph"]["nodes"]), 2)
            self.assertGreaterEqual(len(case_detail["timeline"]), 2)
            self.assertIn("certainty", case_detail["timeline"][0])
            self.assertIn("confidence_score", case_detail["timeline"][0])
            self.assertIn("temporal_uncertainty", case_detail["timeline"][0])
            self.assertIn("consistency", case_detail)

            ask_resp = self.client.post(f"/api/cases/{cid}/evidence/{eid}/ask", json={"message": "What objects were detected?"})
            self.assertEqual(ask_resp.status_code, 200)
            self.assertIn("server.log", ask_resp.json()["answer"])

            tr_resp = self.client.post(
                f"/api/cases/{cid}/evidence/{eid}/translate",
                json={"text": "Witness saw suspect near street."},
            )
            self.assertEqual(tr_resp.status_code, 200)
            self.assertEqual(set(tr_resp.json()["translations"].keys()), {"en", "hi", "te", "fr"})

            cons = forensics.check_multimodal_consistency([
                {"media_type": "audio/wav", "analysis_obj": {"location_inference": "Road / Street", "facts": {"where": ["Road / Street"]}}},
                {"media_type": "image/jpeg", "analysis_obj": {"location_inference": "Road / Street", "facts": {"where": ["Road / Street"]}}},
            ])
            self.assertGreaterEqual(len(cons["matches"]), 1)

            audit = self.client.post(f"/api/cases/{cid}/verify-integrity").json()
            self.assertTrue(audit["audit_chain_ok"])
            self.assertTrue(audit["all_files_ok"])

            chat = self.client.post(f"/api/cases/{cid}/chat", json={"message": "Summarize extracted entities"})
            self.assertEqual(chat.status_code, 200)
            self.assertIn("192.168.1.55", chat.json()["answer"])

            pdf_resp = self.client.get(f"/api/cases/{cid}/report")
            self.assertEqual(pdf_resp.status_code, 200)
            self.assertTrue(pdf_resp.content.startswith(b"%PDF"))

            bundle = self.client.get(f"/api/cases/{cid}/bundle")
            self.assertEqual(bundle.status_code, 200)
            self.assertEqual(bundle.json()["case"]["id"], cid)
        finally:
            self.client.delete(f"/api/cases/{cid}")


if __name__ == "__main__":
    unittest.main()
