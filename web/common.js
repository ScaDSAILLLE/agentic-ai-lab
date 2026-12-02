export const byId = (id) => document.getElementById(id);
export const number = (value, digits = 0) => Number.isFinite(value)
  ? value.toLocaleString("de-DE", {maximumFractionDigits: digits}) : "—";

export async function fetchJson(url) {
  const response = await fetch(url, {cache: "no-store"});
  if (!response.ok) throw new Error("Server nicht erreichbar.");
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
        finished ||= event.kind === "result";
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
      if (element) message(element, status[engine] ? label + " bereit" : label + " offline");
    }
  } catch {
    for (const [engine] of entries) {
      const element = byId(engine + "-health");
      if (element) message(element, "Status nicht erreichbar");
    }
  }
}
