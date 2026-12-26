const PERSONAS = ["snarky", "helpful", "jarvis", "concise", "pirate", "friendly"];
const VOICES = ["Ara", "Rex", "Eve", "Leo", "Sal"];
const LANGUAGES = ["English", "Spanish", "French", "German", "Italian", "Portuguese", "Japanese"];

const $ = (id) => document.getElementById(id);

function fillSelect(el, items, current) {
  el.innerHTML = "";
  items.forEach((item) => {
    const opt = document.createElement("option");
    opt.value = item;
    opt.textContent = item;
    if (String(item).toLowerCase() === String(current || "").toLowerCase()) opt.selected = true;
    el.appendChild(opt);
  });
}

function setToggle(el, on, onLabel, offLabel) {
  el.classList.toggle("on", !!on);
  el.classList.toggle("off", !on);
  el.textContent = on ? onLabel : offLabel;
  el.dataset.on = on ? "1" : "0";
}

async function getJSON(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  return res.json();
}

async function sendJSON(path, body, method) {
  const res = await fetch(path, {
    method: method || "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body || {}),
  });
  return res.json();
}

function applyStatus(snap) {
  const companion = snap.companion || {};
  $("companion-state").textContent = companion.busy ? (companion.active && companion.active.title) || "busy" : snap.mode || "idle";
  $("wifi").textContent = snap.wifi || "offline";
  const fw = snap.firewall || {};
  const badge = fw.badge || snap.privacy_badge || "";
  const badgeEl = $("badge");
  if (badge) {
    badgeEl.textContent = badge;
    badgeEl.classList.remove("hidden");
    badgeEl.classList.toggle("mesh", badge === "OFFLINE MESH");
  } else {
    badgeEl.classList.add("hidden");
  }
  const localOnly = fw.local_only === true || fw.amazon_blocked === true;
  $("privacy").textContent = badge || (localOnly ? "LOCAL ONLY" : "open");
  if (fw.badge_subtitle) {
    $("privacy").textContent = `${$("privacy").textContent} · ${fw.badge_subtitle}`;
  }
  fillSelect($("persona"), PERSONAS, snap.persona);
  fillSelect($("voice"), VOICES, snap.voice);
  fillSelect($("language"), LANGUAGES, snap.language);
  const vol = Number(snap.volume_pct || 0);
  $("volume").value = String(vol);
  $("vol-n").textContent = `${vol}%`;
  setToggle($("mute"), !snap.muted, "Mic live", "Muted");
  const sm = (snap.smarthome && snap.smarthome.enabled) !== false;
  setToggle($("smarthome"), sm, "Smart home on", "Smart home off");
  setToggle($("mesh"), !!snap.mesh_mode || !!(snap.offline && snap.offline.force_offline), "Mesh on", "Mesh off");
  setToggle($("firewall"), fw.enabled !== false && localOnly, "Local only", "Cloud on");
  const inter = snap.intercom || {};
  setToggle($("intercom"), inter.enabled !== false, "Intercom on", "Intercom off");
  const usage = snap.usage || {};
  const remain = usage.remaining_minutes;
  $("usage-label").textContent = remain == null ? "—" : `${Math.round(remain)} min left`;
  const frac = Math.max(0, Math.min(1, Number(usage.fraction_used || 0)));
  $("usage-ring").style.setProperty("--pct", `${Math.round(frac * 100)}%`);
}

function renderPeers(inter) {
  const peers = (inter && inter.peers) || [];
  const ul = $("peers");
  ul.innerHTML = "";
  if (!peers.length) {
    ul.innerHTML = '<li class="muted">No peers on the LAN yet</li>';
    return;
  }
  peers.forEach((peer) => {
    const li = document.createElement("li");
    li.textContent = `${peer.hostname} · ${peer.ip} · energy ${Number(peer.audio_energy || 0).toFixed(2)}`;
    ul.appendChild(li);
  });
}

async function refresh() {
  const snap = await getJSON("/api/status");
  applyStatus(snap);
  renderPeers(snap.intercom);
}

async function loadMemory() {
  const data = await getJSON("/api/memory");
  $("memory").value = data.markdown || "";
}

async function patch(fields) {
  await sendJSON("/api/settings", fields);
  await refresh();
}

function bind() {
  $("persona").addEventListener("change", (e) => patch({ persona: e.target.value }));
  $("voice").addEventListener("change", (e) => patch({ voice: e.target.value }));
  $("language").addEventListener("change", (e) => patch({ language: e.target.value }));
  $("volume").addEventListener("change", (e) => patch({ volume_pct: Number(e.target.value) }));
  $("volume").addEventListener("input", (e) => { $("vol-n").textContent = `${e.target.value}%`; });
  $("mute").addEventListener("click", () => patch({ muted: $("mute").dataset.on === "1" }));
  $("smarthome").addEventListener("click", () => patch({ smarthome_enabled: $("smarthome").dataset.on !== "1" }));
  $("mesh").addEventListener("click", () => patch({ mesh_enabled: $("mesh").dataset.on !== "1" }));
  $("firewall").addEventListener("click", () => patch({ firewall_enabled: $("firewall").dataset.on !== "1" }));
  $("intercom").addEventListener("click", () => patch({ intercom_enabled: $("intercom").dataset.on !== "1" }));
  $("memory-reload").addEventListener("click", loadMemory);
  $("memory-save").addEventListener("click", async () => {
    await sendJSON("/api/memory", { markdown: $("memory").value }, "PUT");
    await loadMemory();
  });
  $("export").addEventListener("click", async () => {
    const bundle = await getJSON("/api/config/export");
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "grok-spot-settings.json";
    a.click();
  });
  $("import").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const text = await file.text();
    const result = await sendJSON("/api/config/import", JSON.parse(text));
    $("import-result").textContent = result.ok ? "Imported. Settings applied." : (result.error || "import failed");
    await refresh();
    await loadMemory();
  });
  $("drop-in").addEventListener("click", async () => {
    await sendJSON("/api/intercom", { type: "invite" });
    await refresh();
  });
}

bind();
refresh();
loadMemory();
setInterval(refresh, 4000);
