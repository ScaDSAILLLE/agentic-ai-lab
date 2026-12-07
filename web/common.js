export const byId = (id) => document.getElementById(id);
export const number = (value, digits = 0) => Number.isFinite(value)
  ? value.toLocaleString("de-DE", {maximumFractionDigits: digits}) : "—";

export async function fetchJson(url) {
  const response = await fetch(url, {cache: "no-store"});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error ?? "Server nicht erreichbar.");
  }
  return response.json();
}

export async function events(path, request, receive, signal) {
  const response = await fetch(path, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(request),
    signal,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error ?? "Anfrage fehlgeschlagen.");
  }
  let pending = "";
  let finished = false;
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.kind === "error") throw new Error(event.text);
        receive(event);
        finished ||= event.kind === "result" || event.kind === "run";
      }
    }
    if (!finished) throw new Error("Der Lauf endete ohne Messdaten.");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export function message(element, value, error = false) {
  element.textContent = value;
  element.classList.toggle("error", error);
}

export function readings(element, items) {
  element.replaceChildren(...items.map(([name, value]) => {
    const block = document.createElement("div");
    const title = document.createElement("dt");
    const measurement = document.createElement("dd");
    title.textContent = name;
    measurement.textContent = value;
    block.append(title, measurement);
    return block;
  }));
}

export function chartRow(container, title, parts, scale) {
  const row = document.createElement("div");
  row.className = "chart-row";
  const label = document.createElement("span");
  label.textContent = title;
  const track = document.createElement("div");
  track.className = "track";
  for (const [value, kind, description] of parts) {
    const bar = document.createElement("span");
    bar.className = "bar " + kind;
    bar.style.width = Math.max(0, Math.min(100, 100 * value / Math.max(1, scale))) + "%";
    bar.title = description;
    track.append(bar);
  }
  row.append(label, track);
  container.append(row);
}

export async function showAvailability(entries) {
  try {
    const status = await fetchJson("/api/status");
    for (const [engine, label] of entries) {
      const element = byId(engine + "-health");
      if (element) message(element, status[engine]?.ok ? label + " bereit" : label + " offline");
    }
  } catch {
    for (const [engine] of entries) {
      const element = byId(engine + "-health");
      if (element) message(element, "Status nicht erreichbar");
    }
  }
}


export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("de-DE", {
    day: "2-digit", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit"
  }).format(date);
}

export function modeLabel(mode) {
  return ({
    live: "Live verfügbar",
    recording: "Aufzeichnung",
    preview: "Testvorschau",
    waiting: "Wartet auf GPU-Lauf",
    paper: "Paper-Wert",
  })[mode] ?? "Nicht verfügbar";
}

export function statusClass(mode) {
  return "status-" + (["live", "recording", "preview", "waiting", "paper"].includes(mode) ? mode : "waiting");
}

export function originLabel(origin) {
  return ({
    live: "Live-Messung",
    imported: "Aufzeichnung",
    fixture: "Test-Fixture · nicht referenzfähig",
  })[origin] ?? "Datenquelle prüfen";
}

export function short(value, length = 120) {
  const text = String(value ?? "").replace(/\s+/g, " ").trim();
  return text.length > length ? text.slice(0, length - 1) + "…" : text;
}

export function iconLink(href, text) {
  const link = document.createElement("a");
  link.href = href;
  link.textContent = text;
  return link;
}
