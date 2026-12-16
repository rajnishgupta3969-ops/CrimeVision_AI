let currentCase = null;
let caseData = null;
let cachedCases = [];
let liveCelestial = null;
let selectedEvidenceId = null;
let timelineFilter = "ALL";
let graphAnimId = null;
let graphSim = null;
let graphMode = "2d";
let graph3dCleanup = null;
let sfxEnabled = localStorage.getItem("cv_sfx") !== "off";
let audioCtx = null;
let connectMode = false;
let connectSourceId = null;

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function fmtDate(s) {
  if (!s) return "";
  try {
    const d = new Date(s);
    return Number.isNaN(d.getTime()) ? String(s) : d.toLocaleString();
  } catch {
    return String(s);
  }
}

// Mouse-tracking Spotlight Cards
document.addEventListener("mousemove", (e) => {
  document.querySelectorAll(".spotlight-card").forEach((card) => {
    const r = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${e.clientX - r.left}px`);
    card.style.setProperty("--my", `${e.clientY - r.top}px`);
  });
});

// Synthesized Web Audio Micro-SFX
function playSfx(freq = 540, dur = 0.05, type = "sine") {
  if (!sfxEnabled) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
    gain.gain.setValueAtTime(0.04, audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + dur);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start();
    osc.stop(audioCtx.currentTime + dur);
  } catch { }
}

function syncSfxBtn() {
  $("sfxToggle").textContent = sfxEnabled ? "SFX ON" : "SFX OFF";
}
syncSfxBtn();
$("sfxToggle").onclick = () => {
  sfxEnabled = !sfxEnabled;
  localStorage.setItem("cv_sfx", sfxEnabled ? "on" : "off");
  syncSfxBtn();
  if (sfxEnabled) playSfx(660, 0.08, "triangle");
};

function celebrateBurst() {
  const canvas = $("confettiCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;
  const colors = ["#4f7cff", "#38bdf8", "#10b981", "#fbbf24", "#e2e8f0"];
  const parts = Array.from({ length: 42 }, () => ({
    x: canvas.width * (0.35 + Math.random() * 0.3),
    y: canvas.height * 0.35,
    vx: (Math.random() - 0.5) * 10,
    vy: -Math.random() * 8 - 2,
    r: 2.5 + Math.random() * 3.5,
    c: colors[Math.floor(Math.random() * colors.length)],
    life: 52 + Math.random() * 20,
  }));
  function tick() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    let alive = false;
    for (const p of parts) {
      if (p.life-- <= 0) continue;
      alive = true;
      p.x += p.vx;
      p.y += p.vy;
      p.vy += 0.25;
      ctx.globalAlpha = Math.max(0, p.life / 65);
      ctx.fillStyle = p.c;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (alive) requestAnimationFrame(tick);
    else ctx.clearRect(0, 0, canvas.width, canvas.height);
  }
  requestAnimationFrame(tick);
}

function toast(msg) {
  const stack = $("toastStack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity .25s";
    setTimeout(() => el.remove(), 260);
  }, 3000);
}

function animateCount(el, target) {
  const start = Number(el.textContent) || 0;
  if (start === target) { el.textContent = String(target); return; }
  const t0 = performance.now();
  function tick(now) {
    const p = Math.min(1, (now - t0) / 380);
    el.textContent = String(Math.round(start + (target - start) * p));
    if (p < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.detail || "Request failed");
  return d;
}

// Subtle Ambient Network Background
(function initBgMesh() {
  const canvas = $("bgCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  let w = 0, h = 0;
  const pts = Array.from({ length: 34 }, () => ({
    x: Math.random(),
    y: Math.random(),
    vx: (Math.random() - 0.5) * 0.00025,
    vy: (Math.random() - 0.5) * 0.00025,
    r: 1.2 + Math.random() * 1.4,
  }));
  function resize() { w = canvas.width = window.innerWidth; h = canvas.height = window.innerHeight; }
  resize();
  window.addEventListener("resize", resize);
  function frame() {
    ctx.clearRect(0, 0, w, h);
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i];
      a.x = (a.x + a.vx + 1) % 1;
      a.y = (a.y + a.vy + 1) % 1;
      for (let j = i + 1; j < pts.length; j++) {
        const b = pts[j];
        const d = Math.hypot((a.x - b.x) * w, (a.y - b.y) * h);
        if (d < 150) {
          ctx.strokeStyle = `rgba(79, 124, 255, ${(1 - d / 150) * 0.12})`;
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a.x * w, a.y * h); ctx.lineTo(b.x * w, b.y * h); ctx.stroke();
        }
      }
      ctx.beginPath(); ctx.arc(a.x * w, a.y * h, a.r, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(56, 189, 248, 0.35)"; ctx.fill();
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();

// 60fps 3D Wireframe Forensic Sphere Hologram
(function initHoloSphere() {
  const canvas = $("holoCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const size = 270;
  canvas.width = size * dpr;
  canvas.height = size * dpr;
  ctx.scale(dpr, dpr);

  const pts = [];
  for (let lat = -60; lat <= 60; lat += 30) {
    for (let lon = 0; lon < 360; lon += 30) {
      const phi = (lat * Math.PI) / 180;
      const theta = (lon * Math.PI) / 180;
      pts.push({
        x: Math.cos(phi) * Math.cos(theta),
        y: Math.sin(phi),
        z: Math.cos(phi) * Math.sin(theta),
        hi: (lat === 30 && lon === 60) || (lat === -30 && lon === 210) || (lat === 0 && lon === 330),
      });
    }
  }
  let ang = 0;

  function draw() {
    const cx = size / 2, cy = size / 2, R = 96;
    ctx.clearRect(0, 0, size, size);
    ang += 0.008;

    const grad = ctx.createRadialGradient(cx, cy, 10, cx, cy, 118);
    grad.addColorStop(0, "rgba(79, 124, 255, 0.22)");
    grad.addColorStop(0.65, "rgba(56, 189, 248, 0.06)");
    grad.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = grad;
    ctx.beginPath(); ctx.arc(cx, cy, 118, 0, Math.PI * 2); ctx.fill();

    // Outer precision rings
    ctx.strokeStyle = "rgba(56, 189, 248, 0.22)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(cx, cy, 112, 0, Math.PI * 2); ctx.stroke();

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(ang * 0.7);
    ctx.strokeStyle = "rgba(79, 124, 255, 0.45)";
    ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.arc(0, 0, 112, 0, 1.2); ctx.stroke();
    ctx.beginPath(); ctx.arc(0, 0, 112, Math.PI, Math.PI + 1.2); ctx.stroke();
    ctx.restore();

    const cosA = Math.cos(ang), sinA = Math.sin(ang);
    const tilt = 0.35, cosT = Math.cos(tilt), sinT = Math.sin(tilt);

    const projected = pts.map((p) => {
      const rx = p.x * cosA - p.z * sinA;
      const rz = p.x * sinA + p.z * cosA;
      const ry = p.y * cosT - rz * sinT;
      const fz = p.y * sinT + rz * cosT;
      const scale = 1 / (1 - fz * 0.28);
      return { sx: cx + rx * R * scale, sy: cy + ry * R * scale, z: fz, hi: p.hi };
    });

    // Connect nearby lattice points
    for (let i = 0; i < projected.length; i++) {
      for (let j = i + 1; j < projected.length; j++) {
        const a = projected[i], b = projected[j];
        const d = Math.hypot(a.sx - b.sx, a.sy - b.sy);
        if (d < 52) {
          const depthAlpha = Math.max(0.04, ((a.z + b.z) * 0.5 + 1) * 0.14);
          ctx.strokeStyle = `rgba(96, 165, 250, ${depthAlpha})`;
          ctx.lineWidth = 0.8;
          ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
        }
      }
    }

    projected.sort((a, b) => a.z - b.z).forEach((p) => {
      const alpha = 0.25 + (p.z + 1) * 0.35;
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, p.hi ? 4 : 2.1, 0, Math.PI * 2);
      ctx.fillStyle = p.hi ? `rgba(16, 185, 129, ${Math.min(1, alpha + 0.3)})` : `rgba(147, 197, 253, ${alpha})`;
      ctx.fill();
    });

    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
})();

// UTC Clock
function updateClock() {
  if ($("utcClock")) $("utcClock").textContent = new Date().toISOString().slice(11, 19) + " UTC";
}
updateClock();
setInterval(updateClock, 1000);

// Theme Switcher
function syncThemeBtn() {
  const dark = document.body.classList.contains("dark");
  $("themeToggle").textContent = dark ? "LIGHT" : "DARK";
}
if (localStorage.getItem("cv_theme") === "light") document.body.classList.remove("dark");
syncThemeBtn();
$("themeToggle").onclick = () => {
  document.body.classList.toggle("dark");
  localStorage.setItem("cv_theme", document.body.classList.contains("dark") ? "dark" : "light");
  syncThemeBtn();
  playSfx(520, 0.04);
  if (graphSim) graphSim.draw();
};

// Navigation
$("homeNav").onclick = () => {
  currentCase = null;
  selectedEvidenceId = null;
  if (graphAnimId) cancelAnimationFrame(graphAnimId);
  if (graph3dCleanup) { graph3dCleanup(); graph3dCleanup = null; }
  $("workspace").classList.add("hidden");
  $("overview").classList.remove("hidden");
  $("pageTitle").textContent = "Command Center";
  $("caseCrumb").textContent = "COMMAND CENTER";
  document.querySelectorAll(".nav").forEach((n) => n.classList.toggle("active", n === $("homeNav")));
  loadHome();
};

async function loadHome() {
  const q = encodeURIComponent($("caseSearchInput").value.trim());
  const st = encodeURIComponent($("caseStatusFilter").value);
  const [cases, health, celestial] = await Promise.all([
    api(`/api/cases?q=${q}&status=${st}`),
    api("/api/health"),
    api("/api/celestial"),
  ]);
  cachedCases = cases;
  liveCelestial = celestial;
  $("headerStatus").innerHTML = "<i></i> Engine Ready";

  $("sideMoonIcon").textContent = celestial.moon_phase.split(" ")[0].toUpperCase();
  $("statSky").textContent = `${celestial.lunar_illumination_pct}%`;
  $("skyHint").textContent = `${celestial.moon_phase} · ${celestial.visibility_window.split("(")[0].trim()}`;
  $("heroSkyCaption").textContent = `CORE ONLINE // ${celestial.moon_phase.toUpperCase()}`;

  animateCount($("statCases"), cases.length);
  const totalEv = cases.reduce((n, c) => n + (c.evidence_count || 0), 0);
  const verifiedEv = cases.reduce((n, c) => n + (c.verified_count || 0), 0);
  animateCount($("statEvidence"), totalEv);
  $("statVerifiedHint").textContent = `${verifiedEv} human-verified`;

  const score = cases.length * 2 + totalEv + verifiedEv * 3;
  const ranks = [[0, "Field Sleuth"], [5, "Senior Detective"], [12, "Lead Profiler"], [25, "Master Investigator"]];
  let curRank = ranks[0];
  for (const r of ranks) if (score >= r[0]) curRank = r;
  $("rankTitle").textContent = curRank[1];
  $("rankXp").textContent = `${verifiedEv}/${totalEv} verified`;
  $("rankBarFill").style.width = `${Math.min(100, Math.max(12, (score / 25) * 100))}%`;

  const geminiOn = health.gemini_enabled && health.gemini_sdk_ready;
  const groqOn = Boolean(health.groq_enabled);
  const prov = health.ai_provider || "auto";
  if (groqOn && (prov === "groq" || !geminiOn)) {
    $("statAI").textContent = "GROQ + WHISPER";
    $("aiHint").textContent = `${health.groq_model || "llama-3.3-70b"}`;
  } else if (geminiOn) {
    $("statAI").textContent = groqOn ? "GEMINI + GROQ" : "GEMINI AI";
    $("aiHint").textContent = `Model: ${health.model}`;
  } else {
    $("statAI").textContent = "LOCAL LAB";
    $("aiHint").textContent = "EXIF · ELA · HEX · SHA-256";
  }

  $("caseList").innerHTML = cases
    .map(
      (c) => `<button class="case-link ${c.id === currentCase ? "active" : ""}" data-id="${c.id}">
        <span>${esc(c.title)}</span>
        <span class="prio-dot ${esc(c.priority || "Standard")}" title="${esc(c.priority || "Standard")}"></span>
      </button>`
    )
    .join("");

  $("recentCases").innerHTML = cases.length
    ? cases
      .map(
        (c, i) => `<div class="case-card" style="animation-delay:${i * 40}ms" data-id="${c.id}">
            <div class="case-card-top">
              <b>${esc(c.title)}</b>
              <span class="badge priority ${esc(c.priority || "Standard")}">${esc(c.priority || "Standard")}</span>
            </div>
            <p>${esc(c.location || "Location unspecified")} · ${esc(c.status || "Open")}</p>
            <small>${c.evidence_count} evidence items · ${c.verified_count || 0} verified · ${fmtDate(c.created_at)}</small>
          </div>`
      )
      .join("")
    : '<div class="empty-state">No investigations yet. Click <b>Launch Interactive Demo Case</b> above to explore immediately.</div>';

  document.querySelectorAll("[data-id]").forEach((el) => {
    el.onclick = () => { playSfx(620, 0.04); openCase(el.dataset.id); };
  });
}

$("caseSearchInput").oninput = () => loadHome().catch(console.error);
$("caseStatusFilter").onchange = () => loadHome().catch(console.error);

// Demo Case
async function launchDemoCase() {
  try {
    playSfx(740, 0.07, "triangle");
    toast("Launching Interactive Demo Case…");
    const res = await api("/api/demo-case", { method: "POST" });
    await loadHome();
    await openCase(res.id);
    celebrateBurst();
    toast(`Loaded '${res.title}'`);
  } catch (err) {
    toast("Demo error: " + err.message);
  }
}
["demoHeroBtn", "demoTopBtn", "demoNav"].forEach((id) => {
  if ($(id)) $(id).onclick = launchDemoCase;
});

// Command Palette (Ctrl+K)
function openCmdPalette() {
  $("cmdModal").classList.remove("hidden");
  $("cmdInput").value = "";
  renderCmdList("");
  $("cmdInput").focus();
}
function renderCmdList(query) {
  const q = query.trim().toLowerCase();
  const actions = [
    { label: "Launch Interactive Demo Case", tag: "DEMO", run: launchDemoCase },
    { label: "Command Center", tag: "NAV", run: () => $("homeNav").click() },
    { label: "Create New Investigation", tag: "NEW", run: () => openCaseModal(false) },
    { label: "Switch Obsidian / Light Theme", tag: "THEME", run: () => $("themeToggle").click() },
  ];
  if (currentCase) {
    actions.push(
      { label: "Forensic Lab", tag: "TAB", run: () => switchTab("evidence") },
      { label: "Detective Board", tag: "TAB", run: () => switchTab("pinboard") },
      { label: "Timeline", tag: "TAB", run: () => switchTab("timeline") },
      { label: "Link Graph", tag: "TAB", run: () => switchTab("graph") },
      { label: "Leads & Theories", tag: "TAB", run: () => switchTab("hypotheses") },
      { label: "Custody Ledger", tag: "TAB", run: () => switchTab("custody") },
      { label: "AI Assistant", tag: "TAB", run: () => switchTab("chat") },
      { label: "Compare Two Artifacts", tag: "TOOL", run: openCompareModal },
      { label: "Verify SHA-256 Integrity", tag: "AUDIT", run: () => $("quickAuditBtn").click() },
      { label: "Export PDF Dossier", tag: "PDF", run: () => $("reportBtn").click() }
    );
  }
  for (const c of cachedCases) {
    actions.push({ label: `Open Case: ${c.title}`, tag: c.priority || "CASE", run: () => openCase(c.id) });
  }
  const filtered = q ? actions.filter((a) => a.label.toLowerCase().includes(q) || a.tag.toLowerCase().includes(q)) : actions;
  $("cmdList").innerHTML = filtered.slice(0, 12).map((a, idx) =>
    `<div class="cmd-item" data-cmd-idx="${idx}"><span>${esc(a.label)}</span><span class="badge">${esc(a.tag)}</span></div>`
  ).join("") || '<div class="empty-state">No matching commands</div>';
  $("cmdList").querySelectorAll("[data-cmd-idx]").forEach((el) => {
    el.onclick = () => {
      $("cmdModal").classList.add("hidden");
      filtered[Number(el.dataset.cmdIdx)].run();
    };
  });
}
$("cmdPaletteBtn").onclick = openCmdPalette;
$("cmdInput").oninput = (e) => renderCmdList(e.target.value);
$("cmdModal").onclick = (e) => { if (e.target === $("cmdModal")) $("cmdModal").classList.add("hidden"); };
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    openCmdPalette();
  } else if (e.key === "Escape") {
    $("cmdModal").classList.add("hidden");
    $("modal").classList.add("hidden");
    $("compareModal").classList.add("hidden");
    $("settingsModal").classList.add("hidden");
  }
});

function formatAiEngineStatus(h) {
  const parts = [];
  if (h.gemini_enabled) parts.push(h.gemini_sdk_ready ? `Gemini (${h.model})` : `Gemini: ${h.gemini_message}`);
  if (h.groq_enabled) parts.push(`Groq (${h.groq_model || "llama-3.3-70b-versatile"}) + Whisper`);
  return parts.length ? `Connected: ${parts.join(" · ")}` : "No API key configured (Local Forensics Active)";
}

// AI Settings Modal
$("settingsBtn").onclick = async () => {
  $("settingsModal").classList.remove("hidden");
  try {
    const h = await api("/api/health");
    $("sProvider").value = h.ai_provider || "auto";
    $("sModel").value = h.model || "gemini-4-hydrogen";
    if (h.groq_model) $("sGroqModel").value = h.groq_model;
    $("settingsStatus").textContent = formatAiEngineStatus(h);
  } catch { }
};
$("closeSettings").onclick = () => $("settingsModal").classList.add("hidden");
$("settingsForm").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ai_provider: $("sProvider").value,
        gemini_api_key: $("sApiKey").value,
        gemini_model: $("sModel").value,
        groq_api_key: $("sGroqKey").value,
        groq_model: $("sGroqModel").value,
      }),
    });
    $("sApiKey").value = "";
    $("sGroqKey").value = "";
    $("settingsStatus").textContent = formatAiEngineStatus(res);
    await loadHome();
    toast(res.gemini_sdk_ready || res.groq_enabled ? "AI engine settings connected" : "Settings saved");
  } catch (err) {
    toast("Settings error: " + err.message);
  }
};
$("clearKeyBtn").onclick = async () => {
  await api("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      clear_key: true,
      ai_provider: $("sProvider").value,
      gemini_model: $("sModel").value,
      groq_model: $("sGroqModel").value,
    }),
  });
  $("settingsStatus").textContent = "API keys cleared (Local Mode)";
  await loadHome();
  toast("API keys cleared");
};

// Case Modal
function openCaseModal(editing = false) {
  $("modal").classList.remove("hidden");
  if (editing && caseData) {
    const c = caseData.case;
    $("modalEyebrow").textContent = "UPDATE DOSSIER";
    $("modalTitle").textContent = "Edit Case Details";
    $("modalCaseId").value = c.id;
    $("fTitle").value = c.title || "";
    $("fStatus").value = c.status || "Open";
    $("fPriority").value = c.priority || "Standard";
    $("fInvestigator").value = c.investigator || "Lead Investigator";
    $("fLocation").value = c.location || "";
    $("fIncidentDate").value = c.incident_date || "";
    $("fNotes").value = c.notes || "";
    $("modalSubmitBtn").textContent = "Save Changes";
    $("deleteCaseBtn").classList.remove("hidden");
  } else {
    $("modalEyebrow").textContent = "NEW INVESTIGATION";
    $("modalTitle").textContent = "Open Case File";
    $("caseForm").reset();
    $("modalCaseId").value = "";
    $("fInvestigator").value = "Lead Investigator";
    $("modalSubmitBtn").textContent = "Create Case";
    $("deleteCaseBtn").classList.add("hidden");
  }
}
["newCaseBtn", "newCaseNav", "startCase"].forEach((id) => { $(id).onclick = () => openCaseModal(false); });
$("editCaseBtn").onclick = () => openCaseModal(true);
$("closeModal").onclick = () => $("modal").classList.add("hidden");

$("deleteCaseBtn").onclick = async () => {
  const cid = $("modalCaseId").value;
  if (!cid || !confirm("Permanently delete this case and all evidence files?")) return;
  try {
    await api(`/api/cases/${cid}`, { method: "DELETE" });
    $("modal").classList.add("hidden");
    toast("Case deleted");
    $("homeNav").click();
  } catch (err) {
    toast("Error: " + err.message);
  }
};

$("caseForm").onsubmit = async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target));
  const cid = payload.id;
  delete payload.id;
  try {
    if (cid) {
      await api(`/api/cases/${cid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("modal").classList.add("hidden");
      toast("Case updated");
      await openCase(cid);
      await loadHome();
    } else {
      const created = await api("/api/cases", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("modal").classList.add("hidden");
      toast(`Created '${created.title}'`);
      await loadHome();
      await openCase(created.id);
    }
  } catch (err) {
    toast("Error: " + err.message);
  }
};

// Open Investigation
async function openCase(id) {
  currentCase = id;
  caseData = await api(`/api/cases/${id}`);
  $("overview").classList.add("hidden");
  $("workspace").classList.remove("hidden");
  $("pageTitle").textContent = caseData.case.title;
  $("caseCrumb").textContent = caseData.case.title.toUpperCase();
  document.querySelectorAll(".nav").forEach((n) => n.classList.remove("active"));

  const c = caseData.case;
  $("activeTitle").textContent = c.title;
  $("activeStatusBadge").textContent = c.status || "Open";
  $("activePriorityBadge").textContent = c.priority || "Standard";
  $("activePriorityBadge").className = `badge priority ${esc(c.priority || "Standard")}`;
  $("activeMeta").textContent = [
    c.investigator ? `Lead: ${c.investigator}` : "",
    c.location || "",
    c.incident_date ? `Incident: ${c.incident_date}` : "",
  ].filter(Boolean).join(" · ") || "Case metadata pending";
  $("globalCaseSearch").value = "";
  $("globalSearchResults").classList.add("hidden");

  // Auto-select first evidence item so workbench is immediately populated
  const ev = caseData.evidence || [];
  if (!selectedEvidenceId || !ev.some((x) => x.id === selectedEvidenceId)) {
    selectedEvidenceId = ev.length ? ev[0].id : null;
  }

  renderCase();
  loadHome().catch(() => { });
}

// Global Search Inside Case
$("globalCaseSearch").oninput = () => {
  const q = $("globalCaseSearch").value.trim().toLowerCase();
  const box = $("globalSearchResults");
  if (!q || !caseData) { box.classList.add("hidden"); return; }
  const hits = [];
  for (const e of caseData.evidence || []) {
    const a = e.analysis_obj || {};
    const hay = `${e.filename} ${e.tags} ${e.investigator_notes} ${e.transcript} ${a.summary || ""} ${(a.observations || []).join(" ")} ${JSON.stringify((e.forensics || {}).entities || {})}`.toLowerCase();
    if (hay.includes(q)) {
      hits.push(`<div class="bm-row" data-hit-ev="${e.id}"><span><b>[EVIDENCE]</b> ${esc(e.filename)} — ${esc((a.summary || "").slice(0, 80))}…</span><span class="badge">Inspect</span></div>`);
    }
  }
  for (const h of caseData.hypotheses || []) {
    if (`${h.title} ${h.rationale}`.toLowerCase().includes(q)) {
      hits.push(`<div class="bm-row" data-hit-tab="hypotheses"><span><b>[LEAD]</b> ${esc(h.title)}</span><span class="badge">${esc(h.status)}</span></div>`);
    }
  }
  for (const t of caseData.timeline || []) {
    if (`${t.title} ${t.detail}`.toLowerCase().includes(q)) {
      hits.push(`<div class="bm-row" data-hit-tab="timeline"><span><b>[TIMELINE]</b> ${esc(t.title)}</span><span class="badge">${esc(t.source)}</span></div>`);
    }
  }
  box.classList.remove("hidden");
  box.innerHTML = `<div class="card-head"><b>Search Matches (${hits.length})</b><button class="btn subtle sm" onclick="document.getElementById('globalSearchResults').classList.add('hidden')">Close</button></div>` +
    (hits.length ? `<div style="display:grid;gap:6px;">${hits.slice(0, 8).join("")}</div>` : '<div class="muted">No matches found.</div>');
  box.querySelectorAll("[data-hit-ev]").forEach((el) => {
    el.onclick = () => { switchTab("evidence"); openInspector(el.dataset.hitEv); };
  });
  box.querySelectorAll("[data-hit-tab]").forEach((el) => {
    el.onclick = () => switchTab(el.dataset.hitTab);
  });
};

function renderTelemetry() {
  const a = caseData.analytics || {};
  const cel = caseData.celestial || {};
  const pct = a.verification_pct || 0;
  const circ = 163.36;
  $("verifyRingArc").style.strokeDashoffset = String(circ - (circ * pct) / 100);
  $("telVerifyPct").textContent = `${pct}%`;
  $("telVerifyRatio").textContent = `${a.verified_count || 0} / ${a.total_evidence || 0} clues`;
  $("telEntitiesAlerts").textContent = `${a.entity_nodes || 0} nodes · ${a.anomaly_count || 0} alerts`;

  $("caseMoonPhase").textContent = `${cel.moon_phase || "Moon"} · ${cel.lunar_illumination_pct ?? "--"}%`;
  $("caseVisibility").textContent = cel.visibility_window || "";

  const bd = a.breakdown || { image: 0, video: 0, audio: 0, document: 0 };
  const total = Math.max(1, a.total_evidence || 1);
  $("telMediaBars").innerHTML = [
    ["IMG", bd.image],
    ["VID", bd.video],
    ["AUD", bd.audio],
    ["DOC", bd.document],
  ]
    .map(([lbl, cnt]) => {
      const w = Math.round((cnt / total) * 100);
      return `<div class="mbar-row"><span>${lbl}</span><div class="mbar-track"><div class="mbar-fill" style="width:${w}%"></div></div><span>${cnt}</span></div>`;
    })
    .join("");
}

function renderClassification() {
  const cls = caseData.classification || {};
  if (!cls.primary_category || !(cls.scores && cls.scores.length)) {
    $("classPrimaryTitle").textContent = "Pending Evidence";
    $("classPrimaryBadge").classList.add("hidden");
    $("classBarsGrid").innerHTML = '<small class="muted">Upload evidence to classify incident leads.</small>';
    return;
  }
  $("classPrimaryTitle").textContent = cls.primary_category;
  $("classPrimaryBadge").textContent = `${cls.primary_category} · ${cls.confidence || 0}%`;
  $("classPrimaryBadge").classList.remove("hidden");
  $("classBarsGrid").innerHTML = (cls.scores || []).slice(0, 2)
    .map(
      (s) => `<div class="class-bar-item">
        <div class="class-bar-top"><span>${esc(s.category)}</span><span class="mono">${s.confidence}%</span></div>
        <div class="conf-bar"><div class="conf-fill" style="width:${s.confidence}%"></div></div>
      </div>`
    )
    .join("");
}

function renderCase() {
  const ev = caseData.evidence || [];
  $("evidenceCount").textContent = `${ev.length} file${ev.length === 1 ? "" : "s"}`;
  renderTelemetry();
  renderClassification();

  const anomalies = caseData.anomalies || [];
  if (anomalies.length) {
    $("anomalyBanner").classList.remove("hidden");
    $("anomalyBanner").innerHTML =
      `<b>${anomalies.length} Integrity / Forensic Alert(s):</b>` +
      anomalies.slice(0, 3).map((a) => `<div>• <b>${esc(a.title)}:</b> ${esc(a.detail)}</div>`).join("");
  } else {
    $("anomalyBanner").classList.add("hidden");
  }

  renderEvidenceRegister();
  renderTimeline();
  renderHypotheses();
  renderAuditLog();
  renderChat();
  renderGpsPanel();
  populateTimelineEvidenceSelect();

  if (selectedEvidenceId && ev.some((x) => x.id === selectedEvidenceId)) {
    openInspector(selectedEvidenceId);
  } else {
    $("inspectorPanel").classList.add("hidden");
    $("inspectorEmpty").classList.remove("hidden");
  }

  if (!$("tab-graph").classList.contains("hidden")) renderLinkGraph();
  if (!$("tab-pinboard").classList.contains("hidden")) renderPinboard();
}

function fileBadge(mime) {
  if (mime.startsWith("image/")) return "IMG";
  if (mime.startsWith("video/")) return "VID";
  if (mime.startsWith("audio/")) return "AUD";
  return "DOC";
}

function pillClass(vs) {
  if (vs === "Human Verified") return "pill";
  if (vs === "Disputed") return "pill disputed";
  return "pill pending";
}

function renderEvidenceRegister() {
  const ev = caseData.evidence || [];
  const q = ($("evidenceSearch").value || "").trim().toLowerCase();
  const filtered = q
    ? ev.filter(
      (e) =>
        e.filename.toLowerCase().includes(q) ||
        (e.tags || "").toLowerCase().includes(q) ||
        (e.sha256 || "").toLowerCase().includes(q) ||
        (e.verification_status || "").toLowerCase().includes(q)
    )
    : ev;

  $("evidenceList").innerHTML = filtered.length
    ? filtered
      .map(
        (e) => `<div class="evidence-row ${e.id === selectedEvidenceId ? "selected" : ""}" data-ev-id="${e.id}">
            <div class="fileicon">${fileBadge(e.media_type)}</div>
            <div class="ev-info">
              <b>${esc(e.filename)}</b>
              <small>${(e.size / 1024).toFixed(1)} KB · <span class="mono">${esc((e.sha256 || "").slice(0, 10))}…</span></small>
            </div>
            <span class="${pillClass(e.verification_status)}">${e.verification_status === "Human Verified" ? "Verified" : e.verification_status === "Disputed" ? "Disputed" : "Review"}</span>
          </div>`
      )
      .join("")
    : '<div class="empty-state">No evidence items match your filter.</div>';

  document.querySelectorAll("[data-ev-id]").forEach((row) => {
    row.onclick = () => { playSfx(580, 0.04); openInspector(row.dataset.evId); };
  });
}

$("evidenceSearch").oninput = () => { if (caseData) renderEvidenceRegister(); };

// Workbench Sub-Tabs
function switchSubTab(name) {
  document.querySelectorAll(".subtab").forEach((x) => x.classList.toggle("active", x.dataset.sub === name));
  document.querySelectorAll(".subtab-panel").forEach((x) => x.classList.add("hidden"));
  $("sub-" + name).classList.remove("hidden");
}
document.querySelectorAll(".subtab").forEach((t) => {
  t.onclick = () => switchSubTab(t.dataset.sub);
});

// Detective Case Board
function renderPinboard() {
  const stage = $("pinboardStage");
  const cardsEl = $("pinboardCards");
  const svg = $("pinboardSvg");
  if (!stage || !caseData) return;

  const board = caseData.board || {};
  const positions = { ...(board.positions || {}) };
  let threads = [...(board.threads || [])];

  const items = [
    ...(caseData.evidence || []).map((e, i) => ({
      id: e.id,
      kind: "EVIDENCE",
      title: e.filename,
      body: (e.analysis_obj || {}).summary || e.media_type,
      defX: 40 + (i % 3) * 260,
      defY: 45 + Math.floor(i / 3) * 185,
    })),
    ...(caseData.hypotheses || []).map((h, i) => ({
      id: "hyp:" + h.id,
      kind: "HYPOTHESIS",
      title: h.title,
      body: `${h.status} (${h.confidence}%) — ${h.rationale || ""}`,
      defX: 560 + (i % 2) * 230,
      defY: 60 + Math.floor(i / 2) * 180,
    })),
  ];

  items.forEach((it) => { if (!positions[it.id]) positions[it.id] = { x: it.defX, y: it.defY }; });

  function drawThreads() {
    const colorHex = { crimson: "#f43f5e", gold: "#fbbf24", cyan: "#38bdf8" };
    svg.innerHTML = threads
      .map((th) => {
        const a = positions[th.from], b = positions[th.to];
        if (!a || !b) return "";
        const x1 = a.x + 112, y1 = a.y + 6;
        const x2 = b.x + 112, y2 = b.y + 6;
        const mx = (x1 + x2) / 2, my = Math.max(y1, y2) + 38;
        const col = colorHex[th.color] || "#f43f5e";
        return `
          <path d="M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}" stroke="${col}" stroke-width="2" fill="none" stroke-opacity="0.85" />
          <rect x="${mx - 46}" y="${my - 26}" width="92" height="19" rx="9" fill="#0d1322" stroke="${col}" stroke-width="1"/>
          <text x="${mx}" y="${my - 13}" fill="#f1f5f9" font-size="9.5" font-family="JetBrains Mono, monospace" text-anchor="middle">${esc((th.label || "LINK").slice(0, 14))}</text>
        `;
      })
      .join("");
  }

  cardsEl.innerHTML = items.length
    ? items
      .map((it) => {
        const pos = positions[it.id];
        return `<div class="pin-card ${connectSourceId === it.id ? "linking-src" : ""}" data-pin-id="${esc(it.id)}" style="left:${pos.x}px;top:${pos.y}px;">
            <div class="pushpin ${it.kind === "HYPOTHESIS" ? "hyp" : ""}"></div>
            <div class="pin-card-tag">${it.kind}</div>
            <b>${esc(it.title)}</b>
            <p>${esc(it.body)}</p>
          </div>`;
      })
      .join("")
    : '<div class="empty-state" style="margin:40px;">Upload evidence or add hypotheses to populate the Case Board.</div>';

  drawThreads();

  let savingTimer = null;
  function persistBoard() {
    caseData.board = { positions, threads };
    clearTimeout(savingTimer);
    savingTimer = setTimeout(() => {
      api(`/api/cases/${currentCase}/board`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ positions, threads }),
      }).catch(() => { });
    }, 220);
  }

  cardsEl.querySelectorAll(".pin-card").forEach((card) => {
    const pid = card.dataset.pinId;
    card.onmousedown = (evt) => {
      if (connectMode) {
        evt.stopPropagation();
        if (!connectSourceId) {
          connectSourceId = pid;
          playSfx(620, 0.04);
          renderPinboard();
        } else if (connectSourceId !== pid) {
          const label = prompt("Connection label:", "Linked Clue") || "Linked";
          threads.push({ from: connectSourceId, to: pid, color: $("threadColorSelect").value, label });
          connectSourceId = null;
          connectMode = false;
          $("connectThreadBtn").classList.remove("active-tool");
          playSfx(780, 0.07, "triangle");
          persistBoard();
          renderPinboard();
        }
        return;
      }

      const startX = evt.clientX, startY = evt.clientY;
      const origX = positions[pid].x, origY = positions[pid].y;

      function onMove(mEvt) {
        const nx = Math.max(8, Math.min(stage.clientWidth - 232, origX + (mEvt.clientX - startX)));
        const ny = Math.max(12, Math.min(stage.clientHeight - 115, origY + (mEvt.clientY - startY)));
        positions[pid] = { x: nx, y: ny };
        card.style.left = nx + "px";
        card.style.top = ny + "px";
        drawThreads();
      }
      function onUp() {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        persistBoard();
      }
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    };
  });

  $("clearThreadsBtn").onclick = () => {
    threads = [];
    persistBoard();
    drawThreads();
    toast("Board threads cleared");
  };
}

$("boardThemeSelect").onchange = (e) => { $("pinboardStage").className = "pinboard-stage " + e.target.value; };
$("connectThreadBtn").onclick = () => {
  connectMode = !connectMode;
  connectSourceId = null;
  $("connectThreadBtn").classList.toggle("active-tool", connectMode);
  $("pinboardHint").textContent = connectMode
    ? "Thread Mode: Select the first card, then select the second card to connect them."
    : "Drag any card freely. Click \"Connect Thread\" then select two cards to string them together.";
  renderPinboard();
};

// Compare Modal
function openCompareModal() {
  const ev = caseData ? caseData.evidence || [] : [];
  if (ev.length < 2) { toast("Upload at least 2 evidence items to compare."); return; }
  $("compareModal").classList.remove("hidden");
  const opts = ev.map((e) => `<option value="${e.id}">${esc(e.filename)}</option>`).join("");
  $("cmpSelectA").innerHTML = opts;
  $("cmpSelectB").innerHTML = opts;
  $("cmpSelectB").selectedIndex = 1;
  renderComparePanes();
}
function renderComparePanes() {
  const ev = caseData.evidence || [];
  [["cmpSelectA", "cmpPaneA"], ["cmpSelectB", "cmpPaneB"]].forEach(([selId, paneId]) => {
    const item = ev.find((x) => x.id === $(selId).value);
    if (!item) return;
    const f = item.forensics || {};
    const url = `/api/evidence/${item.id}/file`;
    let mediaHtml = "";
    if (item.media_type.startsWith("image/")) mediaHtml = `<img src="${url}" alt="${esc(item.filename)}">`;
    else if (item.media_type.startsWith("video/")) mediaHtml = `<video controls src="${url}" style="width:100%;max-height:200px;"></video>`;
    else if (item.media_type.startsWith("audio/")) mediaHtml = `<audio controls src="${url}" style="width:100%;"></audio>`;
    else mediaHtml = `<pre class="doc-preview" style="max-height:170px;">${esc((f.text_preview || "").slice(0, 600))}</pre>`;
    $(paneId).innerHTML = `
      <b>${esc(item.filename)}</b>
      ${mediaHtml}
      <div><b>Type:</b> ${esc(item.media_type)} · ${(item.size / 1024).toFixed(1)} KB</div>
      <div><b>Status:</b> <span class="badge">${esc(item.verification_status)}</span></div>
      <div><b>SHA-256:</b> <code class="mono">${esc((item.sha256 || "").slice(0, 22))}…</code></div>
      <div><b>Signals:</b> ${(f.tampering_signals || []).length ? esc(f.tampering_signals.join(" | ")) : "None flagged"}</div>
    `;
  });
}
$("compareBtn").onclick = openCompareModal;
$("closeCompare").onclick = () => $("compareModal").classList.add("hidden");
$("cmpSelectA").onchange = renderComparePanes;
$("cmpSelectB").onchange = renderComparePanes;

// Image Forensic Canvas Lab
function setupImageForensicLab(ev, fileUrl, elaUrl) {
  const stage = $("inspMediaStage");
  const sub = $("inspSubTools");
  let mode = "canvas";
  let filterType = "none";
  let brightness = 100;
  let contrast = 100;

  const loadedImg = new Image();
  loadedImg.crossOrigin = "anonymous";
  loadedImg.src = fileUrl;

  function renderCanvasLab() {
    stage.innerHTML = `<canvas id="imgLabCanvas" class="lab-canvas"></canvas>`;
    const canvas = $("imgLabCanvas");
    const ctx = canvas.getContext("2d");

    function paint() {
      if (!loadedImg.naturalWidth) return;
      const maxW = 580;
      const scale = Math.min(1, maxW / loadedImg.naturalWidth);
      const w = Math.max(1, Math.round(loadedImg.naturalWidth * scale));
      const h = Math.max(1, Math.round(loadedImg.naturalHeight * scale));
      canvas.width = w;
      canvas.height = h;

      ctx.filter = `brightness(${brightness}%) contrast(${contrast}%)`;
      ctx.drawImage(loadedImg, 0, 0, w, h);
      ctx.filter = "none";

      if (filterType === "sobel" || filterType === "invert") {
        const imgData = ctx.getImageData(0, 0, w, h);
        const src = imgData.data;
        if (filterType === "invert") {
          for (let i = 0; i < src.length; i += 4) {
            src[i] = 255 - src[i]; src[i + 1] = 255 - src[i + 1]; src[i + 2] = 255 - src[i + 2];
          }
          ctx.putImageData(imgData, 0, 0);
        } else {
          const out = ctx.createImageData(w, h);
          const dst = out.data;
          const lum = new Float32Array(w * h);
          for (let i = 0; i < w * h; i++) lum[i] = 0.299 * src[i * 4] + 0.587 * src[i * 4 + 1] + 0.114 * src[i * 4 + 2];
          for (let y = 1; y < h - 1; y++) {
            for (let x = 1; x < w - 1; x++) {
              const p = y * w + x;
              const gx = -lum[p - w - 1] + lum[p - w + 1] - 2 * lum[p - 1] + 2 * lum[p + 1] - lum[p + w - 1] + lum[p + w + 1];
              const gy = -lum[p - w - 1] - 2 * lum[p - w] - lum[p - w + 1] + lum[p + w - 1] + 2 * lum[p + w] + lum[p + w + 1];
              const mag = Math.min(255, Math.hypot(gx, gy));
              const idx = p * 4;
              dst[idx] = mag * 0.3;
              dst[idx + 1] = Math.min(255, mag * 0.85);
              dst[idx + 2] = Math.min(255, mag * 1.25);
              dst[idx + 3] = 255;
            }
          }
          ctx.putImageData(out, 0, 0);
        }
      }

      for (const bm of ev.bookmarks || []) {
        if (bm.px !== undefined && bm.py !== undefined) {
          const px = bm.px * w, py = bm.py * h;
          ctx.beginPath(); ctx.arc(px, py, 7, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(56, 189, 248, 0.3)"; ctx.fill();
          ctx.strokeStyle = "#38bdf8"; ctx.lineWidth = 2; ctx.stroke();
          ctx.fillStyle = "#ffffff"; ctx.font = "600 10px JetBrains Mono, monospace";
          ctx.fillText(bm.note.slice(0, 18), px + 10, py + 4);
        }
      }
    }

    loadedImg.onload = paint;
    if (loadedImg.complete) paint();

    canvas.onclick = async (evt) => {
      const rect = canvas.getBoundingClientRect();
      const px = (evt.clientX - rect.left) / rect.width;
      const py = (evt.clientY - rect.top) / rect.height;
      const label = prompt("Drop marker label at this point:", "Region of interest");
      if (!label) return;
      const updated = [...(ev.bookmarks || []), { time: 0, px: Number(px.toFixed(4)), py: Number(py.toFixed(4)), note: label }];
      ev.bookmarks = updated;
      await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bookmarks: updated }),
      });
      toast("Marker saved on image");
      paint();
      renderImagePins(ev, paint);
    };
    return paint;
  }

  function renderSplitEla() {
    stage.innerHTML = `
      <div style="width:100%;max-width:560px;">
        <div class="split-wrap">
          <img src="${fileUrl}" alt="Original">
          <div class="split-top" id="splitTop" style="clip-path: inset(0 50% 0 0);">
            <img src="${elaUrl}" alt="ELA Heatmap">
          </div>
          <div class="split-line" id="splitLine" style="left:50%;"></div>
          <span class="split-tag left">ELA HEATMAP</span>
          <span class="split-tag right">ORIGINAL</span>
        </div>
        <input id="splitRange" class="split-range" type="range" min="0" max="100" value="50">
      </div>
    `;
    $("splitRange").oninput = (e) => {
      const v = Number(e.target.value);
      $("splitTop").style.clipPath = `inset(0 ${100 - v}% 0 0)`;
      $("splitLine").style.left = `${v}%`;
    };
  }

  let repaint = renderCanvasLab();
  const arts = (ev.forensics && ev.forensics.artifacts) || {};
  const noiseUrl = arts.noise_image;
  const lsbUrl = arts.lsb_image;
  const regionsUrl = arts.regions_image;

  function renderArtifactImage(url, label) {
    mode = "artifact";
    stage.innerHTML = `<div style="text-align:center;width:100%;">
      <img src="${url}" style="max-width:100%;max-height:360px;border-radius:7px;" alt="${esc(label)}">
      <div class="muted" style="margin-top:6px;">${esc(label)}</div>
    </div>`;
  }

  sub.innerHTML = `
    <button class="btn glass sm active-tool" id="fltOrig">Original</button>
    <button class="btn glass sm" id="fltSobel">Sobel Edge</button>
    <button class="btn glass sm" id="fltInvert">Invert</button>
    <button class="btn glass sm" id="fltNight">Night Boost</button>
    ${noiseUrl ? '<button class="btn glass sm" id="fltNoise">Noise Map</button>' : ""}
    ${lsbUrl ? '<button class="btn glass sm" id="fltLsb">LSB Stego</button>' : ""}
    ${regionsUrl ? '<button class="btn glass sm" id="fltRegions">Scene Boxes</button>' : ""}
    ${elaUrl ? '<button class="btn primary sm" id="fltElaSplit">ELA Split-Slider</button>' : ""}
    <div class="slider-inline">Bright <input id="rngBright" type="range" min="50" max="220" value="100"></div>
    <div class="slider-inline">Contrast <input id="rngContrast" type="range" min="50" max="220" value="100"></div>
  `;

  function setToolActive(id) {
    ["fltOrig", "fltSobel", "fltInvert", "fltNight", "fltNoise", "fltLsb", "fltRegions", "fltElaSplit"].forEach((k) => {
      if ($(k)) $(k).classList.toggle("active-tool", k === id);
    });
  }

  $("fltOrig").onclick = () => {
    mode = "canvas"; filterType = "none"; brightness = 100; contrast = 100;
    $("rngBright").value = 100; $("rngContrast").value = 100;
    setToolActive("fltOrig"); repaint = renderCanvasLab();
  };
  $("fltSobel").onclick = () => { mode = "canvas"; filterType = "sobel"; setToolActive("fltSobel"); repaint = renderCanvasLab(); };
  $("fltInvert").onclick = () => { mode = "canvas"; filterType = "invert"; setToolActive("fltInvert"); repaint = renderCanvasLab(); };
  $("fltNight").onclick = () => {
    mode = "canvas"; filterType = "none"; brightness = 175; contrast = 145;
    $("rngBright").value = 175; $("rngContrast").value = 145;
    setToolActive("fltNight"); repaint = renderCanvasLab();
  };
  if ($("fltNoise")) $("fltNoise").onclick = () => { setToolActive("fltNoise"); renderArtifactImage(noiseUrl, "High-Pass Sensor Noise Residual (8x Amplified)"); };
  if ($("fltLsb")) $("fltLsb").onclick = () => { setToolActive("fltLsb"); renderArtifactImage(lsbUrl, "Least Significant Bit (LSB) Steganography Plane"); };
  if ($("fltRegions")) $("fltRegions").onclick = () => { setToolActive("fltRegions"); renderArtifactImage(regionsUrl, "OpenCV Salient Scene Regions (R1..Rn)"); };
  if ($("fltElaSplit")) $("fltElaSplit").onclick = () => { mode = "split"; setToolActive("fltElaSplit"); renderSplitEla(); };
  $("rngBright").oninput = (e) => { brightness = Number(e.target.value); if (mode === "canvas" && repaint) repaint(); };
  $("rngContrast").oninput = (e) => { contrast = Number(e.target.value); if (mode === "canvas" && repaint) repaint(); };

  $("inspBookmarksBox").classList.remove("hidden");
  $("bmBoxTitle").textContent = "Image Region Markers (Click image to drop pin)";
  renderImagePins(ev, () => { if (mode === "canvas" && repaint) repaint(); });
}

function renderImagePins(ev, onUpdate) {
  const list = $("inspBookmarksList");
  const pins = ev.bookmarks || [];
  list.innerHTML = pins.length
    ? pins.map((b, idx) =>
      `<div class="bm-row"><span>(${b.px ?? "?"}, ${b.py ?? "?"}) — ${esc(b.note)}</span>
        <button class="btn danger sm" data-pin-del="${idx}">Remove</button></div>`
    ).join("")
    : '<small class="muted">Click anywhere on the image canvas to drop a coordinate marker.</small>';

  list.querySelectorAll("[data-pin-del]").forEach((btn) => {
    btn.onclick = async () => {
      const updated = pins.filter((_, i) => i !== Number(btn.dataset.pinDel));
      ev.bookmarks = updated;
      await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bookmarks: updated }),
      });
      renderImagePins(ev, onUpdate);
      if (onUpdate) onUpdate();
    };
  });

  $("addBookmarkBtn").onclick = async () => {
    const note = $("bmNote").value.trim();
    if (!note) return;
    const updated = [...(ev.bookmarks || []), { time: 0, px: 0.5, py: 0.5, note }];
    ev.bookmarks = updated;
    $("bmNote").value = "";
    await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bookmarks: updated }),
    });
    renderImagePins(ev, onUpdate);
    if (onUpdate) onUpdate();
  };
}

// Workbench Inspector
function openInspector(evId) {
  const ev = (caseData.evidence || []).find((x) => x.id === evId);
  if (!ev) return;
  selectedEvidenceId = evId;
  renderEvidenceRegister();

  $("inspectorEmpty").classList.add("hidden");
  $("inspectorPanel").classList.remove("hidden");
  $("inspTitle").textContent = ev.filename;
  $("inspSubtitle").textContent = `${ev.media_type} · ${(ev.size / 1024).toFixed(1)} KB · Uploaded ${fmtDate(ev.uploaded_at)}`;
  $("inspVerifyStatus").value = ev.verification_status || "Pending Review";
  $("inspTags").value = ev.tags || "";
  $("inspNotes").value = ev.investigator_notes || "";
  $("inspTranscript").value = ev.transcript || (ev.analysis_obj && ev.analysis_obj.transcript) || "";
  $("saveAnnotationMsg").textContent = "";
  $("inspHexBox").classList.add("hidden");
  $("inspHexBox").innerHTML = "";

  const f = ev.forensics || {};
  const stage = $("inspMediaStage");
  const sub = $("inspSubTools");
  stage.innerHTML = "";
  sub.innerHTML = "";
  $("inspBookmarksBox").classList.add("hidden");

  const fileUrl = `/api/evidence/${ev.id}/file`;

  if (ev.media_type.startsWith("image/")) {
    const elaUrl = f.artifacts && f.artifacts.ela_image;
    setupImageForensicLab(ev, fileUrl, elaUrl);
  } else if (ev.media_type.startsWith("video/")) {
    const kfs = f.keyframes || [];
    stage.innerHTML = `<video id="inspVideo" controls src="${fileUrl}" ${kfs.length ? `poster="${kfs[0].url}"` : ""}></video>`;
    const vidEl = $("inspVideo");
    vidEl.onerror = () => {
      if (kfs.length) {
        stage.innerHTML = `<div style="text-align:center;width:100%;">
          <img src="${kfs[0].url}" style="max-width:100%;max-height:300px;border-radius:7px;" alt="Keyframe preview">
          <div class="muted" style="margin-top:8px;">Browser cannot decode this video codec natively — browse extracted keyframes &amp; action timeline below.</div>
        </div>`;
      }
    };
    const vevs = f.video_events || [];
    let vidHtml = "";
    if (kfs.length) {
      vidHtml += `<div class="keyframes-strip">${kfs
        .map(
          (k) => `<div class="kf-card" data-seek="${k.timestamp_sec}">
            <img src="${k.url}" alt="Keyframe ${k.timestamp_sec}s">
            <span>${k.timestamp_sec}s${k.motion_delta > 18 ? " · Motion" : ""}</span>
          </div>`
        )
        .join("")}</div>`;
    }
    if (vevs.length) {
      vidHtml += `<div class="video-events-list">${vevs
        .map(
          (v) => `<div class="vev-row" data-seek="${v.timestamp_sec}">
            <span><b>${v.timestamp_sec}s</b> · ${esc(v.action_type)}</span>
            <span class="muted">${esc(v.description)}</span>
          </div>`
        )
        .join("")}</div>`;
    }
    if (vidHtml) {
      sub.innerHTML = vidHtml;
      sub.querySelectorAll("[data-seek]").forEach((el) => {
        el.onclick = () => {
          const v = $("inspVideo");
          if (v) { v.currentTime = Number(el.dataset.seek) || 0; v.play().catch(() => { }); }
        };
      });
    }
    $("inspBookmarksBox").classList.remove("hidden");
    $("bmBoxTitle").textContent = "Timestamped Video Markers";
    renderBookmarks(ev, () => ($("inspVideo") ? $("inspVideo").currentTime : 0));
  } else if (ev.media_type.startsWith("audio/")) {
    stage.innerHTML = `
      <canvas id="waveCanvas" class="waveform-canvas" width="540" height="90"></canvas>
      <audio id="inspAudio" controls src="${fileUrl}"></audio>
    `;
    const peaks = f.waveform_peaks || [];
    const aud = $("inspAudio");
    drawWaveform(peaks, 0);
    aud.ontimeupdate = () => {
      const ratio = aud.duration ? aud.currentTime / aud.duration : 0;
      drawWaveform(peaks, ratio);
    };
    $("waveCanvas").onclick = (e) => {
      if (!aud || !aud.duration) return;
      const rect = e.target.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      aud.currentTime = ratio * aud.duration;
      drawWaveform(peaks, ratio);
    };
    const specUrl = f.artifacts && f.artifacts.spectrogram_image;
    if (specUrl) {
      sub.innerHTML = `<div style="width:100%;">
        <div class="eyebrow" style="margin-bottom:6px;">STFT FREQUENCY SPECTROGRAM</div>
        <img src="${specUrl}" style="width:100%;max-height:130px;object-fit:cover;border-radius:8px;border:1px solid var(--border);" alt="Audio Spectrogram">
      </div>`;
    }
    $("inspBookmarksBox").classList.remove("hidden");
    $("bmBoxTitle").textContent = "Timestamped Audio Markers";
    renderBookmarks(ev, () => (aud ? aud.currentTime : 0));
  } else {
    stage.innerHTML = `<pre class="doc-preview">${esc(f.text_preview || "Binary document — open Metadata & Hex or download.")}</pre>`;
    sub.innerHTML = `<a class="btn glass sm" href="${fileUrl}" target="_blank">Download Original</a>`;
  }

  const sig = f.signature || {};
  const techLines = [
    `<div><b>SHA-256:</b> <code>${esc(ev.sha256 || "N/A")}</code></div>`,
    `<div><b>MD5:</b> <code>${esc(ev.md5 || "N/A")}</code></div>`,
  ];
  if (sig.detected) {
    const badge = sig.mismatch ? '<span class="badge bad">SPOOF / MISMATCH</span>' : '<span class="badge ok">SIGNATURE OK</span>';
    techLines.push(`<div><b>Magic-Byte Check:</b> ${badge} Header=<code>${esc(sig.detected)}</code> (${esc(sig.magic_hex || "")})</div>`);
  }
  if (f.width && f.height) techLines.push(`<div><b>Resolution:</b> ${f.width}×${f.height} px</div>`);
  if (f.capture_timestamp) techLines.push(`<div><b>EXIF Timestamp (Unverified):</b> ${esc(f.capture_timestamp)}</div>`);
  if (f.gps) {
    const mapUrl = `https://www.openstreetmap.org/?mlat=${f.gps.lat}&mlon=${f.gps.lon}#map=16/${f.gps.lat}/${f.gps.lon}`;
    techLines.push(`<div><b>EXIF GPS:</b> ${f.gps.lat}, ${f.gps.lon} · <a href="${mapUrl}" target="_blank" style="color:var(--accent-2)">Open Map ↗</a></div>`);
  }
  const exif = f.exif || {};
  if (exif.Make || exif.Model) techLines.push(`<div><b>Device:</b> ${esc([exif.Make, exif.Model].filter(Boolean).join(" "))}</div>`);
  if (exif.Software) techLines.push(`<div><b>Software Tag:</b> ${esc(exif.Software)}</div>`);
  if (f.quality && f.quality.sharpness_laplacian !== undefined) {
    techLines.push(`<div><b>Sharpness (Laplacian):</b> ${f.quality.sharpness_laplacian} · <b>ELA p99:</b> ${f.quality.ela_p99}</div>`);
  }
  const a = ev.analysis_obj || {};
  const sc = a.scene_analysis || f.scene_analysis || {};
  const cap = a.caption || sc.caption || "";
  if (cap) techLines.push(`<div><b>Scene Caption:</b> ${esc(cap)}</div>`);
  if (sc && Object.keys(sc).length) {
    const objs = (sc.objects_detected || []).length ? sc.objects_detected.map(esc).join(", ") : "Contour scan only";
    const weap = (sc.weapon_indicators || []).length ? ` · <span class="badge bad">Weapon Indicator: ${esc(sc.weapon_indicators.join(", "))}</span>` : "";
    techLines.push(`<div><b>Object &amp; Scene Analysis:</b> ${esc(sc.lighting_profile || "")} · Regions: ${sc.salient_regions ?? "?"} · Edges: ${sc.edge_density_pct ?? "?"}% · Objects: ${objs}${weap}</div>`);
  }
  if ((f.speech_segments || []).length) {
    const segStr = f.speech_segments.slice(0, 6).map((s) => `${s.start_sec}s–${s.end_sec}s`).join(", ");
    techLines.push(`<div><b>Audio Activity Segments:</b> ${esc(segStr)}</div>`);
  }
  const locInf = a.location_inference || (a.facts && a.facts.location_inference);
  if (locInf && locInf !== "Unspecified Environment") {
    techLines.push(`<div><b>Inferred Location / Soundscape:</b> ${esc(locInf)}</div>`);
  }
  const facts = a.facts || {};
  const factParts = [];
  if ((facts.who || []).length) factParts.push(`<b>Who:</b> ${facts.who.map(esc).join(", ")}`);
  if ((facts.where || []).length) factParts.push(`<b>Where:</b> ${facts.where.map(esc).join(", ")}`);
  if ((facts.when || []).length) factParts.push(`<b>When:</b> ${facts.when.map(esc).join(", ")}`);
  if (facts.suspect_description) factParts.push(`<b>Suspect Cues:</b> ${esc(facts.suspect_description)}`);
  if (factParts.length) techLines.push(`<div>${factParts.join(" · ")}</div>`);
  if (f.entities && Object.keys(f.entities).length) {
    const entHtml = Object.entries(f.entities)
      .map(([k, vals]) => `<b>${esc(k)}:</b> ${vals.map(esc).join(", ")}`)
      .join(" | ");
    techLines.push(`<div><b>Extracted Entities:</b> ${entHtml}</div>`);
  }
  $("inspTechMeta").innerHTML = techLines.join("");

  $("toggleHexBtn").onclick = async () => {
    const box = $("inspHexBox");
    if (!box.classList.contains("hidden")) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    box.innerHTML = "Reading bytes…";
    try {
      const dump = await api(`/api/evidence/${ev.id}/hex?offset=0&length=512`);
      box.innerHTML =
        `<div style="margin-bottom:6px;color:#60a5fa;">HEX DUMP (${dump.length} / ${dump.total_size} bytes)</div>` +
        dump.rows.map((r) => `<div class="hex-row"><span class="hex-off">${esc(r.offset)}</span><span>${esc(r.hex.padEnd(47, " "))}</span><span class="hex-asc">${esc(r.ascii)}</span></div>`).join("");
    } catch (err) {
      box.textContent = err.message;
    }
  };

  const aObj = ev.analysis_obj || {};
  const obs = aObj.observations || [];
  const vo = ev.verified_observations || {};
  const obsHtml = obs.length
    ? obs
      .map((text, idx) => {
        const state = vo[String(idx)] || "";
        return `<div class="obs-item">
            <span>${esc(text)}</span>
            <div class="obs-btns">
              <button class="obs-btn ${state === "verified" ? "verified" : ""}" data-obs="${idx}" data-val="verified">Verify</button>
              <button class="obs-btn ${state === "disputed" ? "disputed" : ""}" data-obs="${idx}" data-val="disputed">Dispute</button>
            </div>
          </div>`;
      })
      .join("")
    : `<p class="muted">${esc(aObj.summary || "No observations yet.")}</p>`;

  const scObj = aObj.scene_analysis || f.scene_analysis || {};
  const objList = scObj.objects_detected || [];
  const objCount = scObj.objects_count !== undefined ? scObj.objects_count : objList.length;
  const peopleCnt = scObj.people_count_estimate || "0";
  const weapCnt = scObj.weapons_count !== undefined ? scObj.weapons_count : (scObj.weapon_indicators || []).length;
  const locCard = aObj.location_inference && aObj.location_inference !== "Unspecified Environment"
    ? aObj.location_inference
    : (f.gps ? `${f.gps.lat}, ${f.gps.lon}` : (caseData.case.location || "Unverified"));
  const actList = scObj.actions_detected || ((aObj.facts || {}).actions) || [];
  const rawTr = ev.transcript || aObj.transcript || "";
  const trMap = aObj.translations || {};
  const scens = aObj.scenario_hypotheses || [];
  const timelineRows = ev.media_type.startsWith("video/")
    ? (f.video_events || []).map((v) => ({ time: v.time_mmss || `${v.timestamp_sec}s`, text: `${v.action_type}: ${v.description}` }))
    : (aObj.audio_events || f.audio_events || []).map((ae) => {
        const s = Number(ae.start_raw || 0);
        const mm = String(Math.floor(s / 60)).padStart(2, "0");
        const ss = String(Math.floor(s % 60)).padStart(2, "0");
        return { time: `${mm}:${ss}`, text: ae.description || ae.category || "Audio marker" };
      });

  const capBanner = cap
    ? `<div class="scenario-card" style="margin:0 0 10px;"><b>AI Scene Summary:</b> <span style="white-space:pre-line;">${esc(cap)}</span></div>`
    : "";

  const tilesHtml = `
    ${capBanner}
    <div class="intel-tiles">
      <div class="intel-tile"><span>Objects</span><b>${esc(String(objCount))}</b></div>
      <div class="intel-tile"><span>Persons</span><b>${esc(String(peopleCnt))}</b></div>
      <div class="intel-tile"><span>Weapons</span><b>${esc(String(weapCnt))}</b></div>
      <div class="intel-tile"><span>Location</span><b>${esc(locCard)}</b></div>
    </div>
    ${actList.length ? `<div style="margin-bottom:8px;font-size:12px;"><b>Actions Detected:</b> ${actList.map((x) => `<span class="badge">${esc(x)}</span>`).join(" ")}</div>` : ""}
    ${objList.length ? `<div style="margin-bottom:8px;font-size:12px;"><b>Evidence Facts:</b> ${objList.map(esc).join(", ")}</div>` : ""}
    ${aObj.crime_category && aObj.crime_category !== "Unclassified" ? `<div style="margin-bottom:8px;font-size:12px;"><b>Crime Classification:</b> <span class="badge">${esc(aObj.crime_category)}</span></div>` : ""}
  `;

  const scenariosHtml = scens.length
    ? `<div class="eyebrow" style="margin-top:8px;">AI SCENARIO HYPOTHESES (UNVERIFIED)</div>
       <div class="scenario-grid">${scens.slice(0, 3).map((s, idx) => `<div class="scenario-card"><b>Scenario ${idx + 1}:</b> ${esc(String(s).replace(/^Hypothesis\s*\d+:\s*/i, ""))}</div>`).join("")}</div>`
    : "";

  const transHtml = rawTr
    ? `<div class="trans-box">
         <div class="trans-head">
           <div class="trans-tabs">
             <button type="button" class="trans-tab active" data-tr-lang="en">English</button>
             <button type="button" class="trans-tab" data-tr-lang="hi">Hindi</button>
             <button type="button" class="trans-tab" data-tr-lang="te">Telugu</button>
             <button type="button" class="trans-tab" data-tr-lang="fr">French</button>
           </div>
           <button type="button" class="btn glass sm" id="translateEvBtn">Translate EN/HI/TE/FR</button>
         </div>
         <p id="inspTransText" class="trans-body">${esc(trMap.en || rawTr)}</p>
       </div>`
    : "";

  const evTlHtml = timelineRows.length
    ? `<div class="eyebrow" style="margin-top:8px;">EVENT TIMELINE</div>
       <div class="ev-timeline-wrap">
         <table class="ev-timeline-table">
           <thead><tr><th>Time</th><th>Event</th></tr></thead>
           <tbody>${timelineRows.slice(0, 24).map((r) => `<tr><td>${esc(r.time)}</td><td>${esc(r.text)}</td></tr>`).join("")}</tbody>
         </table>
       </div>`
    : "";

  $("inspAnalysisBody").innerHTML = `
    ${tilesHtml}
    <p style="font-size:13px;line-height:1.6;margin:0 0 10px;"><b>Summary:</b> ${esc(aObj.summary || "")}</p>
    ${obsHtml}
    ${scenariosHtml}
    ${transHtml}
    ${evTlHtml}
    ${arr("Possible Relevance (Unverified)", aObj.possible_relevance)}
    ${arr("Limitations & Tampering Signals", aObj.limitations || aObj.cautions)}
    <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
      <button type="button" class="btn glass sm" id="inspPdfBtn">Download PDF Report</button>
    </div>
    <div class="insp-ask-box">
      <div class="eyebrow">ASK AI ABOUT THIS ${esc(ev.media_type.startsWith("image/") ? "IMAGE" : ev.media_type.startsWith("audio/") ? "AUDIO" : ev.media_type.startsWith("video/") ? "VIDEO" : "EVIDENCE")}</div>
      <div id="inspAskLog" class="insp-ask-log"></div>
      <form id="inspAskForm" class="insp-ask-form">
        <input id="inspAskInput" class="input" placeholder="Ask about objects, transcript, or timeline…" autocomplete="off">
        <button class="btn primary sm">Ask</button>
      </form>
    </div>
  `;

  if ($("inspPdfBtn")) $("inspPdfBtn").onclick = () => { if (currentCase) window.open(`/api/cases/${currentCase}/report`, "_blank"); };
  $("inspAnalysisBody").querySelectorAll("[data-tr-lang]").forEach((tbtn) => {
    tbtn.onclick = () => {
      $("inspAnalysisBody").querySelectorAll("[data-tr-lang]").forEach((x) => x.classList.toggle("active", x === tbtn));
      const lang = tbtn.dataset.trLang;
      const latestMap = (ev.analysis_obj && ev.analysis_obj.translations) || {};
      $("inspTransText").textContent = latestMap[lang] || (lang === "en" ? rawTr : `Click "Translate EN/HI/TE/FR" to translate into ${lang.toUpperCase()}.`);
    };
  });
  if ($("translateEvBtn")) {
    $("translateEvBtn").onclick = async () => {
      $("translateEvBtn").disabled = true;
      $("translateEvBtn").textContent = "Translating…";
      try {
        const res = await api(`/api/cases/${currentCase}/evidence/${ev.id}/translate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        ev.analysis_obj = { ...(ev.analysis_obj || {}), translations: res.translations || {} };
        const activeBtn = $("inspAnalysisBody").querySelector("[data-tr-lang].active");
        const lang = activeBtn ? activeBtn.dataset.trLang : "en";
        $("inspTransText").textContent = (res.translations || {})[lang] || rawTr;
        toast("Translations ready (EN/HI/TE/FR)");
      } catch (err) {
        toast("Translate error: " + err.message);
      } finally {
        $("translateEvBtn").disabled = false;
        $("translateEvBtn").textContent = "Translate EN/HI/TE/FR";
      }
    };
  }
  if ($("inspAskForm")) {
    $("inspAskForm").onsubmit = async (e) => {
      e.preventDefault();
      const q = $("inspAskInput").value.trim();
      if (!q) return;
      $("inspAskInput").value = "";
      const log = $("inspAskLog");
      log.innerHTML += `<div class="bubble user" style="max-width:100%">${esc(q)}</div>`;
      try {
        const res = await api(`/api/cases/${currentCase}/evidence/${ev.id}/ask`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: q }),
        });
        log.innerHTML += `<div class="bubble assistant" style="max-width:100%">${esc(res.answer)}</div>`;
        log.scrollTop = log.scrollHeight;
      } catch (err) {
        toast("Ask error: " + err.message);
      }
    };
  }

  $("inspAnalysisBody").querySelectorAll("[data-obs]").forEach((btn) => {
    btn.onclick = async () => {
      const idx = btn.dataset.obs, val = btn.dataset.val;
      const next = { ...(ev.verified_observations || {}) };
      next[idx] = next[idx] === val ? "" : val;
      ev.verified_observations = next;
      await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ verified_observations: next }),
      });
      playSfx(640, 0.04);
      toast("Observation status updated");
      openInspector(ev.id);
    };
  });
}

function drawWaveform(peaks, progress = 0) {
  const canvas = $("waveCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#091020";
  ctx.fillRect(0, 0, w, h);
  const bars = peaks.length ? peaks : [0.2];
  const barW = w / bars.length;
  bars.forEach((p, i) => {
    const ratio = i / bars.length;
    ctx.fillStyle = ratio <= progress ? "#38bdf8" : "#263759";
    const bh = Math.max(4, p * (h - 18));
    ctx.fillRect(i * barW + 1, (h - bh) / 2, Math.max(2, barW - 2), bh);
  });
  if (progress > 0) {
    const px = progress * w;
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, h); ctx.stroke();
  }
}

function renderBookmarks(ev, getTimeFn) {
  const list = $("inspBookmarksList");
  const bms = ev.bookmarks || [];
  list.innerHTML = bms.length
    ? bms
      .map(
        (b, idx) => `<div class="bm-row" data-bm-time="${b.time}">
            <span><b>${Number(b.time || 0).toFixed(1)}s</b> — ${esc(b.note)}</span>
            <button class="btn danger sm" data-bm-del="${idx}">Remove</button>
          </div>`
      )
      .join("")
    : '<small class="muted">No timestamp markers yet.</small>';

  list.querySelectorAll("[data-bm-time]").forEach((row) => {
    row.onclick = (e) => {
      if (e.target.dataset.bmDel !== undefined) return;
      const media = $("inspVideo") || $("inspAudio");
      if (media) { media.currentTime = Number(row.dataset.bmTime) || 0; media.play().catch(() => { }); }
    };
  });
  list.querySelectorAll("[data-bm-del]").forEach((btn) => {
    btn.onclick = async () => {
      const updated = bms.filter((_, i) => i !== Number(btn.dataset.bmDel));
      ev.bookmarks = updated;
      await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bookmarks: updated }),
      });
      renderBookmarks(ev, getTimeFn);
    };
  });

  $("addBookmarkBtn").onclick = async () => {
    const note = $("bmNote").value.trim();
    if (!note) return;
    const t = Number(getTimeFn() || 0);
    const updated = [...(ev.bookmarks || []), { time: t, note }];
    ev.bookmarks = updated;
    $("bmNote").value = "";
    await api(`/api/cases/${currentCase}/evidence/${ev.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bookmarks: updated }),
    });
    renderBookmarks(ev, getTimeFn);
  };
}

$("closeInspector").onclick = () => {
  selectedEvidenceId = null;
  $("inspectorPanel").classList.add("hidden");
  $("inspectorEmpty").classList.remove("hidden");
  renderEvidenceRegister();
};

$("saveAnnotationBtn").onclick = async () => {
  if (!selectedEvidenceId || !currentCase) return;
  try {
    await api(`/api/cases/${currentCase}/evidence/${selectedEvidenceId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        verification_status: $("inspVerifyStatus").value,
        tags: $("inspTags").value,
        investigator_notes: $("inspNotes").value,
        transcript: $("inspTranscript").value,
      }),
    });
    caseData = await api(`/api/cases/${currentCase}`);
    renderCase();
    $("saveAnnotationMsg").textContent = "Saved ✓";
    playSfx(720, 0.05);
    if ($("inspVerifyStatus").value === "Human Verified") celebrateBurst();
    toast("Verification & notes saved");
  } catch (err) {
    toast("Error: " + err.message);
  }
};

$("reanalyzeBtn").onclick = async () => {
  if (!selectedEvidenceId || !currentCase) return;
  const focus = prompt("Optional focus prompt for AI re-analysis:", "") || "";
  $("reanalyzeBtn").disabled = true;
  $("reanalyzeBtn").textContent = "Analyzing…";
  try {
    await api(`/api/cases/${currentCase}/evidence/${selectedEvidenceId}/reanalyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ focus_prompt: focus }),
    });
    caseData = await api(`/api/cases/${currentCase}`);
    renderCase();
    toast("Analysis updated");
  } catch (err) {
    toast("Error: " + err.message);
  } finally {
    $("reanalyzeBtn").disabled = false;
    $("reanalyzeBtn").textContent = "Re-Scan AI";
  }
};

$("deleteEvBtn").onclick = async () => {
  if (!selectedEvidenceId || !currentCase) return;
  if (!confirm("Remove this evidence artifact from the case locker?")) return;
  try {
    await api(`/api/cases/${currentCase}/evidence/${selectedEvidenceId}`, { method: "DELETE" });
    selectedEvidenceId = null;
    caseData = await api(`/api/cases/${currentCase}`);
    renderCase();
    await loadHome();
    toast("Evidence artifact removed");
  } catch (err) {
    toast("Error: " + err.message);
  }
};

function arr(title, a) {
  return Array.isArray(a) && a.length
    ? `<div style="margin-top:10px;"><b>${title}</b><ul style="padding-left:18px;margin:6px 0;color:var(--muted);font-size:12.5px;line-height:1.6;">${a.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
    : "";
}

// Timeline
function populateTimelineEvidenceSelect() {
  const ev = caseData.evidence || [];
  $("tlEvidenceSelect").innerHTML =
    '<option value="">No linked file</option>' +
    ev.map((e) => `<option value="${e.id}">${esc(e.filename)}</option>`).join("");
}

function renderTimeline() {
  const cons = (caseData && caseData.consistency) || {};
  const banner = $("consistencyBanner");
  if (banner) {
    if ((cons.matches || []).length || (cons.conflicts || []).length) {
      const mTxt = (cons.matches || []).map((m) => `${m.type}: ${m.values.join(", ")} (${m.sources.join(" ↔ ")})`).join(" · ");
      const cTxt = (cons.conflicts || []).join(" ");
      banner.classList.remove("hidden");
      banner.classList.toggle("warn", Boolean(cTxt));
      banner.innerHTML = `<b>Cross-Modal Consistency (${Math.round((cons.overall_score || 0) * 100)}%):</b> ${esc(mTxt || cTxt)}`;
    } else {
      banner.classList.add("hidden");
    }
  }
  const tl = caseData.timeline || [];
  const filtered = timelineFilter === "ALL" ? tl : tl.filter((x) => x.source === timelineFilter);
  $("timelineList").innerHTML = filtered.length
    ? filtered
      .map(
        (item) => `<div class="time-item ${esc(item.source)}">
            <div class="time-head">
              <span class="badge">${esc(item.source)}</span>
              ${item.certainty ? `<span class="badge">${esc(String(item.certainty).toUpperCase())} (${Math.round((item.confidence_score || 0) * 100)}%)</span>` : ""}
              <b>${esc(fmtDate(item.timestamp))} · ${esc(item.title)}</b>
              ${item.deletable ? `<button class="btn danger sm" data-tl-del="${item.id}">Delete</button>` : ""}
            </div>
            <p>${esc(item.detail)}</p>
          </div>`
      )
      .join("")
    : '<div class="empty-state">No timeline events match this filter.</div>';

  $("timelineList").querySelectorAll("[data-tl-del]").forEach((btn) => {
    btn.onclick = async () => {
      await api(`/api/cases/${currentCase}/timeline/${btn.dataset.tlDel}`, { method: "DELETE" });
      caseData = await api(`/api/cases/${currentCase}`);
      renderCase();
      toast("Timeline event removed");
    };
  });
}

document.querySelectorAll("[data-tl]").forEach((chip) => {
  chip.onclick = () => {
    timelineFilter = chip.dataset.tl;
    document.querySelectorAll("[data-tl]").forEach((c) => c.classList.toggle("active", c === chip));
    renderTimeline();
  };
});

$("timelineForm").onsubmit = async (e) => {
  e.preventDefault();
  if (!currentCase) return;
  try {
    await api(`/api/cases/${currentCase}/timeline`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        event_time: $("tlTime").value,
        title: $("tlTitle").value,
        detail: $("tlDetail").value,
        evidence_id: $("tlEvidenceSelect").value,
      }),
    });
    e.target.reset();
    caseData = await api(`/api/cases/${currentCase}`);
    renderCase();
    toast("Timeline event added");
  } catch (err) {
    toast("Error: " + err.message);
  }
};

// Leads & Hypotheses
function renderHypotheses() {
  const hyps = caseData.hypotheses || [];
  $("hypothesesList").innerHTML = hyps.length
    ? hyps
      .map(
        (h) => `<div class="hyp-card">
            <div class="case-card-top">
              <b>${esc(h.title)}</b>
              <span class="badge">${esc(h.status)}</span>
            </div>
            <p class="muted" style="margin:0;">${esc(h.rationale || "No rationale provided.")}</p>
            <div>
              <div style="display:flex;justify-content:space-between;font:10.5px 'JetBrains Mono',monospace;margin-bottom:4px;">
                <span>CONFIDENCE</span><span>${h.confidence}%</span>
              </div>
              <div class="conf-bar"><div class="conf-fill" style="width:${h.confidence}%"></div></div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn glass sm" data-hyp-st="${h.id}" data-val="Corroborated">Corroborate</button>
              <button class="btn subtle sm" data-hyp-st="${h.id}" data-val="Ruled Out">Rule Out</button>
              <button class="btn danger sm" data-hyp-del="${h.id}">Delete</button>
            </div>
          </div>`
      )
      .join("")
    : '<div class="empty-state">No investigative leads logged yet.</div>';

  $("hypothesesList").querySelectorAll("[data-hyp-st]").forEach((btn) => {
    btn.onclick = async () => {
      await api(`/api/cases/${currentCase}/hypotheses/${btn.dataset.hypSt}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: btn.dataset.val }),
      });
      caseData = await api(`/api/cases/${currentCase}`);
      renderHypotheses();
      if (btn.dataset.val === "Corroborated") celebrateBurst();
      toast(`Lead marked ${btn.dataset.val}`);
    };
  });
  $("hypothesesList").querySelectorAll("[data-hyp-del]").forEach((btn) => {
    btn.onclick = async () => {
      await api(`/api/cases/${currentCase}/hypotheses/${btn.dataset.hypDel}`, { method: "DELETE" });
      caseData = await api(`/api/cases/${currentCase}`);
      renderHypotheses();
      toast("Lead deleted");
    };
  });
}

$("hypForm").onsubmit = async (e) => {
  e.preventDefault();
  if (!currentCase) return;
  try {
    await api(`/api/cases/${currentCase}/hypotheses`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: $("hypTitle").value,
        rationale: $("hypRationale").value,
        status: $("hypStatus").value,
        confidence: Number($("hypConf").value || 50),
      }),
    });
    e.target.reset();
    $("hypConf").value = 65;
    caseData = await api(`/api/cases/${currentCase}`);
    renderCase();
    toast("Lead logged");
  } catch (err) {
    toast("Error: " + err.message);
  }
};

// GPS Panel
function renderGpsPanel() {
  const pts = (caseData.analytics && caseData.analytics.gps_points) || [];
  if (!pts.length) { $("gpsRadarPanel").classList.add("hidden"); return; }
  $("gpsRadarPanel").classList.remove("hidden");
  $("gpsList").innerHTML = pts
    .map(
      (p) => `<div class="gps-card">
        <b>${esc(p.filename)}</b>
        <div class="muted" style="margin:4px 0 8px;">${p.lat}, ${p.lon}</div>
        <a class="btn glass sm" href="https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lon}#map=16/${p.lat}/${p.lon}" target="_blank">Open Map ↗</a>
      </div>`
    )
    .join("");
}

// Custody & Audit
function renderAuditLog() {
  const logs = [...(caseData.audit_logs || [])].reverse();
  $("auditTableBody").innerHTML = logs.length
    ? logs
      .map(
        (l) => `<tr>
            <td>${esc(fmtDate(l.created_at))}</td>
            <td><span class="badge">${esc(l.action)}</span></td>
            <td>${esc(l.actor)}</td>
            <td>${esc(l.details)}</td>
            <td><code>${esc((l.record_hash || "").slice(0, 16))}…</code></td>
          </tr>`
      )
      .join("")
    : '<tr><td colspan="5">No audit entries yet.</td></tr>';
}

async function runIntegrityAudit() {
  if (!currentCase) return;
  const res = await api(`/api/cases/${currentCase}/verify-integrity`, { method: "POST" });
  const box = $("integrityResults");
  box.classList.remove("hidden");
  const chainBadge = res.audit_chain_ok ? '<span class="badge ok">CHAIN VALID</span>' : '<span class="badge bad">CHAIN MISMATCH</span>';
  const filesBadge = res.all_files_ok ? '<span class="badge ok">ALL SHA-256 VERIFIED</span>' : '<span class="badge bad">FILE ALERT</span>';
  box.innerHTML = `
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px;">
      ${filesBadge} ${chainBadge} <span class="muted">Checked ${fmtDate(res.checked_at)}</span>
    </div>
    ${res.files
      .map((f) => `<div>• <b>${esc(f.filename)}</b>: <span class="badge ${f.integrity === "VERIFIED" ? "ok" : "bad"}">${esc(f.integrity)}</span> <code class="mono">${esc((f.current_sha256 || "MISSING").slice(0, 20))}…</code></div>`)
      .join("")}
  `;
  caseData = await api(`/api/cases/${currentCase}`);
  renderAuditLog();
  if (res.all_files_ok && res.audit_chain_ok) celebrateBurst();
  toast(res.all_files_ok && res.audit_chain_ok ? "Integrity Audit Passed" : "Integrity Warning Detected");
}

$("runIntegrityBtn").onclick = () => runIntegrityAudit().catch((e) => toast(e.message));
$("quickAuditBtn").onclick = () => {
  switchTab("custody");
  runIntegrityAudit().catch((e) => toast(e.message));
};

function showGraphNodeInfo(hit, edges, nodeById) {
  const connected = edges
    .filter((e) => e.source === hit.id || e.target === hit.id)
    .map((e) => {
      const other = e.source === hit.id ? nodeById[e.target] : nodeById[e.source];
      return `<div>• <b>${esc(e.relation)}</b> → ${esc(other ? other.label : "")}</div>`;
    })
    .join("");
  $("graphNodeInfo").innerHTML = `
    <div class="eyebrow">${esc(hit.kind.toUpperCase())}</div>
    <h4 style="margin:4px 0;">${esc(hit.label)}</h4>
    <div class="muted" style="margin-bottom:8px;">${esc(hit.meta || "")}</div>
    <b>Connections (${edges.filter((e) => e.source === hit.id || e.target === hit.id).length}):</b>
    <div style="margin-top:6px;display:grid;gap:4px;">${connected || "No connections"}</div>
  `;
}

// Three.js Interactive 3D Evidence & Entity Graph
function renderLinkGraph3D() {
  if (graphAnimId) { cancelAnimationFrame(graphAnimId); graphAnimId = null; }
  if (graph3dCleanup) { graph3dCleanup(); graph3dCleanup = null; }

  const container = $("graph3dContainer");
  const canvas2d = $("graphCanvas");
  if (!container || !caseData || !caseData.graph) return;

  if (!window.THREE) {
    toast(window.__threeLoadError ? "Three.js CDN offline — switching to 2D Canvas" : "Loading Three.js 3D engine…");
    graphMode = "2d";
    $("graph2dBtn").classList.add("active");
    $("graph3dBtn").classList.remove("active");
    canvas2d.classList.remove("hidden");
    container.classList.add("hidden");
    renderLinkGraph();
    return;
  }

  canvas2d.classList.add("hidden");
  container.classList.remove("hidden");
  container.innerHTML = "";

  const THREE = window.THREE;
  const W = container.clientWidth || 720;
  const H = 480;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x060913);
  scene.fog = new THREE.FogExp2(0x060913, 0.0022);

  const camera = new THREE.PerspectiveCamera(52, W / H, 0.1, 2000);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(W, H);
  container.appendChild(renderer.domElement);

  const hint = document.createElement("div");
  hint.className = "graph-3d-hint";
  hint.textContent = "Three.js 3D · Drag to orbit · Scroll to zoom · Click node to inspect";
  container.appendChild(hint);

  scene.add(new THREE.AmbientLight(0xffffff, 0.75));
  const pLight = new THREE.PointLight(0x60a5fa, 2.2, 600);
  pLight.position.set(120, 140, 160);
  scene.add(pLight);

  const colorMap = {
    case: 0x4f7cff,
    evidence: 0x38bdf8,
    device: 0xa78bfa,
    software: 0xfbbf24,
    location: 0x10b981,
    tag: 0x22d3ee,
  };

  const rawNodes = caseData.graph.nodes || [];
  const rawEdges = caseData.graph.edges || [];
  const nodes = rawNodes.map((n, i) => {
    const phi = Math.acos(1 - (2 * (i + 0.5)) / Math.max(rawNodes.length, 1));
    const theta = Math.PI * (1 + Math.sqrt(5)) * i;
    const rad = n.kind === "case" ? 0 : n.kind === "evidence" ? 72 : 128 + (i % 3) * 18;
    return {
      ...n,
      pos: new THREE.Vector3(
        rad * Math.sin(phi) * Math.cos(theta),
        rad * Math.cos(phi),
        rad * Math.sin(phi) * Math.sin(theta)
      ),
      radius: n.kind === "case" ? 11 : n.kind === "evidence" ? 7.2 : 4.8,
      color: colorMap[n.kind] || 0xfb7185,
    };
  });
  const nodeById = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const edges = rawEdges.filter((e) => nodeById[e.source] && nodeById[e.target]);

  const group = new THREE.Group();
  scene.add(group);

  const edgePositions = [];
  for (const e of edges) {
    const a = nodeById[e.source].pos;
    const b = nodeById[e.target].pos;
    edgePositions.push(a.x, a.y, a.z, b.x, b.y, b.z);
  }
  const lineGeo = new THREE.BufferGeometry();
  lineGeo.setAttribute("position", new THREE.Float32BufferAttribute(edgePositions, 3));
  const lineMat = new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.45 });
  group.add(new THREE.LineSegments(lineGeo, lineMat));

  const meshes = [];
  for (const n of nodes) {
    const geo = new THREE.SphereGeometry(n.radius, 20, 20);
    const mat = new THREE.MeshStandardMaterial({
      color: n.color,
      emissive: n.color,
      emissiveIntensity: n.kind === "case" ? 0.55 : 0.35,
      roughness: 0.3,
      metalness: 0.25,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.copy(n.pos);
    mesh.userData = { node: n };
    group.add(mesh);
    meshes.push(mesh);
  }

  let yaw = 0.45, pitch = 0.3, dist = 290;
  let dragging = false, moved = false, lastX = 0, lastY = 0;
  let selectedMesh = null;
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  function updateCam() {
    camera.position.set(
      dist * Math.cos(pitch) * Math.sin(yaw),
      dist * Math.sin(pitch),
      dist * Math.cos(pitch) * Math.cos(yaw)
    );
    camera.lookAt(0, 0, 0);
  }
  updateCam();

  const dom = renderer.domElement;
  const onDown = (e) => { dragging = true; moved = false; lastX = e.clientX; lastY = e.clientY; dom.style.cursor = "grabbing"; };
  const onMove = (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX, dy = e.clientY - lastY;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
    yaw -= dx * 0.007;
    pitch = Math.max(-1.35, Math.min(1.35, pitch + dy * 0.007));
    lastX = e.clientX; lastY = e.clientY;
    updateCam();
  };
  const onUp = (e) => {
    dom.style.cursor = "grab";
    if (dragging && !moved) {
      const rect = dom.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(meshes);
      if (hits.length) {
        if (selectedMesh) selectedMesh.scale.set(1, 1, 1);
        selectedMesh = hits[0].object;
        selectedMesh.scale.set(1.45, 1.45, 1.45);
        showGraphNodeInfo(selectedMesh.userData.node, edges, nodeById);
      }
    }
    dragging = false;
  };
  const onWheel = (e) => {
    e.preventDefault();
    dist = Math.max(110, Math.min(620, dist + e.deltaY * 0.25));
    updateCam();
  };

  dom.addEventListener("mousedown", onDown);
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  dom.addEventListener("wheel", onWheel, { passive: false });

  let alive = true;
  function animate3D() {
    if (!alive || $("tab-graph").classList.contains("hidden") || graphMode !== "3d") return;
    if (!dragging) group.rotation.y += 0.0025;
    renderer.render(scene, camera);
    graphAnimId = requestAnimationFrame(animate3D);
  }
  animate3D();

  graph3dCleanup = () => {
    alive = false;
    dom.removeEventListener("mousedown", onDown);
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
    dom.removeEventListener("wheel", onWheel);
    renderer.dispose();
  };
}

// HiDPI Force-Directed Link Graph
function renderLinkGraph() {
  if (graphMode === "3d") { renderLinkGraph3D(); return; }
  if (graph3dCleanup) { graph3dCleanup(); graph3dCleanup = null; }
  $("graph3dContainer").classList.add("hidden");
  $("graphCanvas").classList.remove("hidden");
  if (graphAnimId) cancelAnimationFrame(graphAnimId);
  const canvas = $("graphCanvas");
  if (!canvas || !caseData || !caseData.graph) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const W = 980, H = 480;
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const rawNodes = caseData.graph.nodes || [];
  const rawEdges = caseData.graph.edges || [];
  const colorMap = {
    case: "#4f7cff",
    evidence: "#38bdf8",
    device: "#a78bfa",
    software: "#fbbf24",
    location: "#10b981",
    tag: "#22d3ee",
  };

  const nodes = rawNodes.map((n, i) => {
    const angle = (i / Math.max(rawNodes.length, 1)) * Math.PI * 2;
    const rad = n.kind === "case" ? 0 : 145 + (i % 3) * 34;
    return {
      ...n,
      x: W / 2 + Math.cos(angle) * rad,
      y: H / 2 + Math.sin(angle) * rad,
      vx: 0,
      vy: 0,
      r: n.kind === "case" ? 19 : n.kind === "evidence" ? 13 : 9,
      color: colorMap[n.kind] || "#fb7185",
    };
  });
  const nodeById = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const edges = rawEdges.filter((e) => nodeById[e.source] && nodeById[e.target]);
  const pulses = edges.map((_, idx) => ({ t: (idx * 0.17) % 1, speed: 0.004 + (idx % 4) * 0.0012 }));

  let dragged = null;
  let selectedNode = null;

  function step() {
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].x - nodes[i].x, dy = nodes[j].y - nodes[i].y;
        const dist = Math.hypot(dx, dy) || 1;
        const rep = 2300 / (dist * dist);
        nodes[i].vx -= (dx / dist) * rep; nodes[i].vy -= (dy / dist) * rep;
        nodes[j].vx += (dx / dist) * rep; nodes[j].vy += (dy / dist) * rep;
      }
    }
    for (const e of edges) {
      const a = nodeById[e.source], b = nodeById[e.target];
      const dx = b.x - a.x, dy = b.y - a.y;
      const dist = Math.hypot(dx, dy) || 1;
      const force = (dist - 120) * 0.02;
      a.vx += (dx / dist) * force; a.vy += (dy / dist) * force;
      b.vx -= (dx / dist) * force; b.vy -= (dy / dist) * force;
    }
    for (const n of nodes) {
      if (n === dragged) continue;
      n.vx = (n.vx + (W / 2 - n.x) * 0.002) * 0.85;
      n.vy = (n.vy + (H / 2 - n.y) * 0.002) * 0.85;
      n.x = Math.max(28, Math.min(W - 28, n.x + n.vx));
      n.y = Math.max(28, Math.min(H - 28, n.y + n.vy));
    }
  }

  for (let i = 0; i < 85; i++) step();

  let settleTicks = 0;
  function drawFrame() {
    if (settleTicks++ < 30 || dragged) step();
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#060913";
    ctx.fillRect(0, 0, W, H);

    edges.forEach((e, idx) => {
      const a = nodeById[e.source], b = nodeById[e.target];
      const hi = selectedNode && (a === selectedNode || b === selectedNode);
      ctx.strokeStyle = hi ? "#38bdf8" : "rgba(148, 163, 184, 0.2)";
      ctx.lineWidth = hi ? 1.8 : 1;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();

      const pulse = pulses[idx];
      pulse.t = (pulse.t + pulse.speed) % 1;
      ctx.beginPath();
      ctx.arc(a.x + (b.x - a.x) * pulse.t, a.y + (b.y - a.y) * pulse.t, hi ? 3 : 2, 0, Math.PI * 2);
      ctx.fillStyle = hi ? "#38bdf8" : "rgba(96, 165, 250, 0.7)";
      ctx.fill();

      if (hi) {
        ctx.fillStyle = "#93c5fd";
        ctx.font = "10px JetBrains Mono, monospace";
        ctx.textAlign = "center";
        ctx.fillText(e.relation, (a.x + b.x) / 2, (a.y + b.y) / 2 - 5);
      }
    });

    for (const n of nodes) {
      ctx.save();
      ctx.shadowColor = n.color;
      ctx.shadowBlur = n === selectedNode ? 16 : 8;
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
      ctx.fillStyle = n.color; ctx.fill();
      ctx.restore();

      ctx.strokeStyle = n === selectedNode ? "#ffffff" : "rgba(255,255,255,0.4)";
      ctx.lineWidth = n === selectedNode ? 2 : 1;
      ctx.stroke();

      ctx.fillStyle = "#e2e8f0";
      ctx.font = "500 11px Inter, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(n.label, n.x, n.y + n.r + 14);
    }

    if (!$("tab-graph").classList.contains("hidden")) graphAnimId = requestAnimationFrame(drawFrame);
  }
  drawFrame();

  function canvasCoords(evt) {
    const rect = canvas.getBoundingClientRect();
    return { x: ((evt.clientX - rect.left) / rect.width) * W, y: ((evt.clientY - rect.top) / rect.height) * H };
  }

  canvas.onmousedown = (evt) => {
    const p = canvasCoords(evt);
    const hit = nodes.find((n) => Math.hypot(n.x - p.x, n.y - p.y) <= n.r + 7);
    if (hit) {
      dragged = hit;
      selectedNode = hit;
      showGraphNodeInfo(hit, edges, nodeById);
    }
  };
  canvas.onmousemove = (evt) => {
    if (!dragged) return;
    const p = canvasCoords(evt);
    dragged.x = Math.max(20, Math.min(W - 20, p.x));
    dragged.y = Math.max(20, Math.min(H - 20, p.y));
  };
  window.addEventListener("mouseup", () => { dragged = null; });
  graphSim = { draw: drawFrame };
}

$("graph2dBtn").onclick = () => {
  graphMode = "2d";
  $("graph2dBtn").classList.add("active");
  $("graph3dBtn").classList.remove("active");
  renderLinkGraph();
};
$("graph3dBtn").onclick = () => {
  graphMode = "3d";
  $("graph3dBtn").classList.add("active");
  $("graph2dBtn").classList.remove("active");
  renderLinkGraph3D();
};
window.addEventListener("three-ready", () => {
  if (graphMode === "3d" && !$("tab-graph").classList.contains("hidden")) renderLinkGraph3D();
});
$("resetGraphBtn").onclick = () => renderLinkGraph();

// Tabs
function switchTab(name) {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((x) => x.classList.add("hidden"));
  $("tab-" + name).classList.remove("hidden");
  playSfx(490, 0.03);
  if (name === "graph") renderLinkGraph();
  else {
    if (graphAnimId) cancelAnimationFrame(graphAnimId);
    if (graph3dCleanup) { graph3dCleanup(); graph3dCleanup = null; }
  }
  if (name === "pinboard") renderPinboard();
}
document.querySelectorAll(".tab").forEach((t) => { t.onclick = () => switchTab(t.dataset.tab); });

// Upload
$("fileInput").onchange = (e) => upload(e.target.files);
$("drop").ondragover = (e) => { e.preventDefault(); $("drop").classList.add("drag"); };
$("drop").ondragleave = () => $("drop").classList.remove("drag");
$("drop").ondrop = (e) => { e.preventDefault(); $("drop").classList.remove("drag"); upload(e.dataTransfer.files); };

async function upload(files) {
  if (!currentCase || !files.length) return;
  const fd = new FormData();
  [...files].forEach((f) => fd.append("files", f));
  $("uploadStatus").textContent = "Ingesting, computing SHA-256 & analyzing…";
  try {
    const res = await api(`/api/cases/${currentCase}/evidence`, { method: "POST", body: fd });
    caseData = await api(`/api/cases/${currentCase}`);
    if (res.uploaded && res.uploaded.length) selectedEvidenceId = res.uploaded[0].id;
    renderCase();
    loadHome();
    $("uploadStatus").textContent = `Ingested ${res.uploaded.length} artifact(s).`;
    toast(`Ingested ${res.uploaded.length} evidence file(s)`);
  } catch (err) {
    $("uploadStatus").textContent = err.message;
    toast("Upload failed: " + err.message);
  }
  $("fileInput").value = "";
}

// Chat
function renderChat() {
  $("chatMessages").innerHTML = (caseData.messages || [])
    .map((m) => `<div class="bubble ${m.role}">${esc(m.content)}</div>`)
    .join("");
  $("chatMessages").scrollTop = $("chatMessages").scrollHeight;
}

$("chatForm").onsubmit = async (e) => {
  e.preventDefault();
  const msg = $("chatInput").value.trim();
  if (!msg || !currentCase) return;
  $("chatInput").value = "";
  caseData.messages.push({ role: "user", content: msg });
  renderChat();
  try {
    const r = await api(`/api/cases/${currentCase}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg }),
    });
    caseData.messages.push({ role: "assistant", content: r.answer });
    renderChat();
    caseData = await api(`/api/cases/${currentCase}`);
    renderAuditLog();
  } catch (err) {
    toast("Chat error: " + err.message);
  }
};

document.querySelectorAll(".suggest").forEach((b) => {
  b.onclick = () => { $("chatInput").value = b.textContent; $("chatInput").focus(); };
});

$("reportBtn").onclick = () => { if (currentCase) window.open(`/api/cases/${currentCase}/report`, "_blank"); };
$("bundleBtn").onclick = () => { if (currentCase) window.open(`/api/cases/${currentCase}/bundle`, "_blank"); };

loadHome().catch((e) => {
  console.error(e);
  $("headerStatus").innerHTML = '<i style="background:#f43f5e"></i> Offline';
  $("recentCases").innerHTML = `<div class="empty-state">Cannot reach backend API (${esc(e.message)}). Run <code>python run.py</code> and open <code>http://127.0.0.1:8000</code>.</div>`;
});