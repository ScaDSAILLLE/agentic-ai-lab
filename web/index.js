import { byId, fetchJson, formatDate, modeLabel, originLabel, short, statusClass } from "/assets/common.js";

const cards = [
  {key: "kv", status: "kv-status", source: "kv-source"},
  {key: "moe", status: "moe-status", source: "moe-source"},
  {key: "tts", status: "tts-status", source: "tts-source"},
];

function sourceText(entry, key) {
  if (key === "tts") {
    return entry.ok ? "Sopro und OmniVoice antworten auf ihren Health-Endpunkten." : entry.detail ?? "Worker nicht erreichbar.";
  }
  if (entry.mode === "live") {
    const model = entry.model ? ` · ${entry.model}` : "";
    const placement = entry.placement ? ` · ${entry.placement}` : "";
    return `${entry.label ?? "Live"}${model}${placement}`;
  }
  const recording = entry.recording;
  if (recording) {
    return `${originLabel(recording.origin)} vom ${formatDate(recording.created_at)} · ${short(recording.title, 70)}`;
  }
  const preview = entry.preview;
  if (preview) return "Keine Referenzaufzeichnung. Eine Testvorschau ist verfügbar.";
  return "Noch keine Aufzeichnung vorhanden. Wartet auf den verifizierten GPU-Lauf.";
}

function ttsEntry(status) {
  const sopro = status.sopro ?? {};
  const omni = status.omnivoice ?? {};
  const ok = Boolean(sopro.ok && omni.ok);
  const details = [sopro.detail, omni.detail].filter(Boolean);
  return {
    ok,
    mode: ok ? "live" : "waiting",
    detail: ok ? "Sopro und OmniVoice antworten." : details.join(" · ") || "Worker nicht erreichbar.",
  };
}

try {
  const status = await fetchJson("/api/status");
  for (const card of cards) {
    const entry = card.key === "tts" ? ttsEntry(status) : status[card.key] ?? {mode: "waiting", ok: false};
    const badge = byId(card.status);
    badge.textContent = modeLabel(entry.mode);
    badge.className = "status-badge " + statusClass(entry.mode);
    byId(card.source).textContent = sourceText(entry, card.key);
  }
} catch (error) {
  for (const card of cards) {
    const badge = byId(card.status);
    badge.textContent = "Status nicht erreichbar";
    badge.className = "status-badge status-waiting";
    byId(card.source).textContent = error.message;
  }
}
