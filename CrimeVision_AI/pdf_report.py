import json
import textwrap
from pathlib import Path
from typing import Any


def _safe_latin1(text: str) -> str:
    return (
        str(text or "")
        .replace("\u2014", "--")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2022", "*")
        .replace("\u2026", "...")
        .encode("latin-1", errors="replace")
        .decode("latin-1")
    )


def _pdf_escape(s: str) -> str:
    return _safe_latin1(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _generate_pure_python_pdf(out_path: Path, lines: list[tuple[str, str]]) -> None:
    """Zero-dependency valid PDF 1.4 multi-page report writer fallback."""
    page_w, page_h = 595, 842  # A4 points
    margin_x, top_y, bottom_y = 48, 792, 54
    pages: list[list[str]] = []
    cmds: list[str] = []
    y = top_y

    def new_page() -> None:
        nonlocal cmds, y
        if cmds:
            pages.append(cmds)
        cmds = []
        y = top_y

    for style, text in lines:
        if style == "title":
            size, lead, font, wrap_w = 18, 22, "F2", 62
        elif style == "h2":
            size, lead, font, wrap_w = 13, 18, "F2", 78
            y -= 6
        elif style == "h3":
            size, lead, font, wrap_w = 10.5, 14, "F2", 88
            y -= 3
        elif style == "spacer":
            y -= 8
            if y < bottom_y:
                new_page()
            continue
        else:
            size, lead, font, wrap_w = 9.5, 13, "F1", 94

        wrapped = textwrap.wrap(_safe_latin1(text), width=wrap_w) or [""]
        for wline in wrapped:
            if y < bottom_y:
                new_page()
            cmds.append(f"BT /{font} {size} Tf {margin_x} {y} Td ({_pdf_escape(wline)}) Tj ET")
            y -= lead

    if cmds or not pages:
        pages.append(cmds)

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    pages_id_placeholder = 3
    objects.append(b"")  # placeholder for /Pages

    page_ids: list[int] = []
    for idx, page_cmds in enumerate(pages, start=1):
        footer = f"BT /F1 8 Tf {margin_x} 30 Td (CrimeVision AI Forensic Dossier -- Page {idx} of {len(pages)} -- Unverified Investigative Support) Tj ET"
        stream_bytes = "\n".join(page_cmds + [footer]).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
            f"/MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id_placeholder - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id_placeholder} 0 R >>".encode("ascii"))

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("ascii"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    out_path.write_bytes(bytes(buf))


def build_case_pdf_report(
    out_path: Path,
    case: dict[str, Any],
    evidence: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    audit_logs: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    hypotheses: list[dict[str, Any]] | None = None,
    classification: dict[str, Any] | None = None,
) -> Path:
    """Build a forensic case dossier PDF using ReportLab if installed, or built-in pure-Python PDF fallback."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        from xml.sax.saxutils import escape

        doc = SimpleDocTemplate(
            str(out_path),
            pagesize=A4,
            rightMargin=16 * mm,
            leftMargin=16 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
        )
        styles = getSampleStyleSheet()
        story = [
            Paragraph("CRIMEVISION AI — FORENSIC INTELLIGENCE DOSSIER", styles["Title"]),
            Paragraph(
                "<b>SAFEGUARD NOTICE:</b> AI observations and local heuristics are investigative decision support only. "
                "They do not establish identity, guilt, authenticity, or a certified timeline without independent human verification.",
                styles["BodyText"],
            ),
            Spacer(1, 10),
            Paragraph("1. Case Metadata", styles["Heading2"]),
            Paragraph(f"<b>Case Title:</b> {escape(case.get('title', ''))}", styles["BodyText"]),
            Paragraph(
                f"<b>Status / Priority:</b> {escape(case.get('status', 'Open'))} / {escape(case.get('priority', 'Standard'))}",
                styles["BodyText"],
            ),
            Paragraph(f"<b>Lead Investigator:</b> {escape(case.get('investigator') or 'Unassigned')}", styles["BodyText"]),
            Paragraph(f"<b>Location:</b> {escape(case.get('location') or 'Not provided')}", styles["BodyText"]),
            Paragraph(f"<b>Incident Date:</b> {escape(case.get('incident_date') or 'Not provided')}", styles["BodyText"]),
            Paragraph(f"<b>Created (UTC):</b> {escape(case.get('created_at', ''))}", styles["BodyText"]),
            Paragraph(f"<b>Notes:</b> {escape(case.get('notes') or 'None')}", styles["BodyText"]),
            Spacer(1, 8),
            Paragraph(
                f"<b>Crime Classification Lead (Unverified):</b> {escape((classification or {}).get('primary_category', 'Unclassified'))} "
                f"({(classification or {}).get('confidence', 0)}% indicator confidence)",
                styles["BodyText"],
            ),
            Spacer(1, 10),
            Paragraph("2. Cryptographic Evidence Register", styles["Heading2"]),
        ]

        ev_rows = [["File", "Type / Size", "Verification", "SHA-256 Prefix"]]
        for e in evidence:
            ev_rows.append([
                Paragraph(escape(e["filename"]), styles["BodyText"]),
                f"{escape(e['media_type'])}\n{e['size'] // 1024} KB",
                escape(e.get("verification_status", "Pending Review")),
                escape((e.get("sha256") or "")[:20] + "..."),
            ])
        if len(ev_rows) == 1:
            ev_rows.append(["No evidence uploaded", "-", "-", "-"])
        t = Table(ev_rows, colWidths=[58 * mm, 44 * mm, 36 * mm, 40 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#101d31")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([t, Spacer(1, 10), Paragraph("3. Forensic & Multimodal Analysis", styles["Heading2"])])

        for e in evidence:
            try:
                a = json.loads(e.get("analysis") or "{}")
            except Exception:
                a = {}
            story.append(Paragraph(
                f"<b>{escape(e['filename'])}</b> [{escape(e.get('verification_status', 'Pending'))}]",
                styles["Heading3"],
            ))
            story.append(Paragraph(f"<b>Full SHA-256:</b> {escape(e.get('sha256') or 'N/A')}", styles["BodyText"]))
            if e.get("tags"):
                story.append(Paragraph(f"<b>Tags:</b> {escape(e.get('tags', ''))}", styles["BodyText"]))
            if e.get("investigator_notes"):
                story.append(Paragraph(f"<b>Investigator Notes:</b> {escape(e['investigator_notes'])}", styles["BodyText"]))
            if e.get("transcript") or a.get("transcript"):
                story.append(Paragraph(f"<b>Audio/Witness Transcript:</b> {escape(e.get('transcript') or a.get('transcript'))}", styles["BodyText"]))
            if a.get("location_inference") and a.get("location_inference") != "Unspecified Environment":
                story.append(Paragraph(f"<b>Location / Soundscape Inference:</b> {escape(str(a['location_inference']))}", styles["BodyText"]))
            if (a.get("facts") or {}).get("suspect_description"):
                story.append(Paragraph(f"<b>Suspect Cues (Unverified):</b> {escape(str(a['facts']['suspect_description']))}", styles["BodyText"]))
            sc = a.get("scene_analysis") or (e.get("forensics") or {}).get("scene_analysis") or {}
            if sc:
                story.append(Paragraph(
                    f"<b>Crime Scene Analysis:</b> Lighting={escape(str(sc.get('lighting_profile', 'n/a')))}, "
                    f"Regions={sc.get('salient_regions', 'n/a')}, Objects={escape(', '.join(sc.get('objects_detected', [])[:6]))}",
                    styles["BodyText"],
                ))
            story.append(Paragraph(escape(a.get("summary") or "No summary."), styles["BodyText"]))
            for heading, key in [
                ("Observations", "observations"),
                ("Scenario Hypotheses (Unverified)", "scenario_hypotheses"),
                ("Possible Relevance (Unverified)", "possible_relevance"),
                ("Limitations & Tampering Signals", "limitations"),
            ]:
                vals = a.get(key) or []
                if vals:
                    story.append(Paragraph(f"<b>{heading}:</b>", styles["BodyText"]))
                    for v in vals:
                        story.append(Paragraph("• " + escape(str(v)), styles["BodyText"]))
            story.append(Spacer(1, 6))

        story.append(Paragraph("4. Unified Timeline", styles["Heading2"]))
        for item in timeline[:40]:
            story.append(Paragraph(
                f"<b>[{escape(item.get('source', 'EVENT'))}] {escape(item.get('timestamp', ''))}</b> — "
                f"{escape(item.get('title', ''))}: {escape(item.get('detail', ''))}",
                styles["BodyText"],
            ))

        story.extend([Spacer(1, 8), Paragraph("5. Chain-of-Custody Audit Log", styles["Heading2"])])
        for log in audit_logs[-30:]:
            story.append(Paragraph(
                f"{escape(log['created_at'])} | <b>{escape(log['action'])}</b> | {escape(log['actor'])} | "
                f"{escape(log['details'])} | Chain: {escape(log['record_hash'][:14])}...",
                styles["BodyText"],
            ))

        story.extend([Spacer(1, 8), Paragraph("6. Investigative Leads & Hypotheses", styles["Heading2"])])
        for h in (hypotheses or []):
            story.append(Paragraph(
                f"<b>{escape(h['title'])}</b> [{escape(h['status'])} · Confidence {h.get('confidence', 50)}%] — {escape(h.get('rationale', ''))}",
                styles["BodyText"],
            ))

        story.extend([Spacer(1, 8), Paragraph("7. Investigator AI Chat Log", styles["Heading2"])])
        for m in messages:
            story.append(Paragraph(f"<b>{escape(m['role'].title())} ({escape(m['created_at'])}):</b>", styles["BodyText"]))
            story.append(Paragraph(escape(m["content"]).replace("\n", "<br/>"), styles["BodyText"]))
            story.append(Spacer(1, 4))

        doc.build(story)
        return out_path
    except ImportError:
        pass

    # Pure-Python PDF fallback
    lines: list[tuple[str, str]] = [
        ("title", "CRIMEVISION AI - FORENSIC INTELLIGENCE DOSSIER"),
        ("body", "SAFEGUARD: AI outputs and automated heuristics are unverified investigative leads only. Independent human verification is mandatory."),
        ("h2", "1. Case Information"),
        ("body", f"Title: {case.get('title', '')}"),
        ("body", f"Status: {case.get('status', 'Open')} | Priority: {case.get('priority', 'Standard')} | Lead: {case.get('investigator') or 'Unassigned'}"),
        ("body", f"Location: {case.get('location') or 'Not provided'} | Incident Date: {case.get('incident_date') or 'Not provided'}"),
        ("body", f"Created: {case.get('created_at', '')}"),
        ("body", f"Notes: {case.get('notes') or 'None'}"),
        ("body", f"Crime Classification Lead: {(classification or {}).get('primary_category', 'Unclassified')} ({(classification or {}).get('confidence', 0)}%)"),
        ("h2", "2. Evidence Register & Cryptographic Hashes"),
    ]
    for e in evidence:
        lines.append(("h3", f"{e['filename']} ({e['media_type']}, {e['size'] // 1024} KB) [{e.get('verification_status', 'Pending')}]"))
        lines.append(("body", f"SHA-256: {e.get('sha256') or 'N/A'}"))
        if e.get("tags"):
            lines.append(("body", f"Tags: {e['tags']}"))
        if e.get("investigator_notes"):
            lines.append(("body", f"Investigator Notes: {e['investigator_notes']}"))
        try:
            a = json.loads(e.get("analysis") or "{}")
        except Exception:
            a = {}
        if a.get("summary"):
            lines.append(("body", f"Summary: {a['summary']}"))
        for obs in a.get("observations") or []:
            lines.append(("body", f"  * {obs}"))
        for lim in a.get("limitations") or []:
            lines.append(("body", f"  ! Limitation: {lim}"))
        lines.append(("spacer", ""))

    lines.append(("h2", "3. Unified Timeline"))
    for item in timeline[:40]:
        lines.append(("body", f"[{item.get('source', '')}] {item.get('timestamp', '')} - {item.get('title', '')}: {item.get('detail', '')}"))

    lines.append(("h2", "4. Chain-of-Custody Audit Log"))
    for log in audit_logs[-30:]:
        lines.append(("body", f"{log['created_at']} | {log['action']} | {log['actor']} | {log['details']} | Hash:{log['record_hash'][:14]}"))

    lines.append(("h2", "5. Investigative Leads & Hypotheses"))
    for h in (hypotheses or []):
        lines.append(("body", f"* {h['title']} [{h['status']} | {h.get('confidence', 50)}%] - {h.get('rationale', '')}"))

    lines.append(("h2", "6. Investigator Chat Log"))
    for m in messages:
        lines.append(("h3", f"{m['role'].title()} ({m['created_at']}):"))
        lines.append(("body", m["content"]))

    _generate_pure_python_pdf(out_path, lines)
    return out_path
