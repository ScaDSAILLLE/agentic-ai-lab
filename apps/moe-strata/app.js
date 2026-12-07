import { byId, events, fetchJson, formatDate, number, originLabel, readings, short } from "/assets/common.js";

let data = null;
let baseRun = null;
let liveRun = null;
let taskId = null;
let busy = false;

const STATUS = {
  complete: "erfolgreich",
  truncated: "abgeschnitten",
  oom: "OOM",
  incompatible: "inkompatibel",
  not_run: "nicht getestet",
  error: "Fehler",
  pending: "läuft",
};

function setMessage(value, kind = "") {
  const element = byId("moe-message");
  element.textContent = value;
  element.className = "status" + (kind ? " " + kind : "");
}

function taskFor(id) {
  return data?.tasks?.find((task) => task.id === id) ?? null;
}

function placements() {
  return [
    ...(baseRun?.results?.[taskId]?.placements ?? []),
    ...(liveRun?.results?.[taskId]?.placements ?? []),
  ];
}

function cell(text, className = "") {
  const node = document.createElement("td");
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function miB(value) {
  return Number.isFinite(value) ? number(value) + " MiB" : "—";
}

function statusBadge(status) {
  const span = document.createElement("span");
  const ok = status === "complete" || status === "truncated";
  const kind = ok ? "status-live" : status === "not_run" || status === "pending" ? "status-waiting" : "status-paper";
  span.className = "status-badge " + kind;
  span.textContent = STATUS[status] ?? status;
  return span;
}

function renderTasks() {
  const select = byId("moe-task");
  select.replaceChildren();
  for (const task of data?.tasks ?? []) {
    const option = document.createElement("option");
    option.value = task.id;
    option.textContent = task.label;
    option.selected = task.id === taskId;
    select.append(option);
  }
}

function detailsCell(row) {
  const node = document.createElement("td");
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "ansehen";
  details.append(summary);
  if (row.status_detail) {
    const detail = document.createElement("p");
    detail.className = "answer-text";
    detail.textContent = row.status_detail;
    details.append(detail);
  }
  if (row.answer) {
    const answer = document.createElement("p");
    answer.className = "answer-text";
    answer.textContent = row.answer;
    details.append(answer);
  }
  if (row.reference_answer) {
    const reference = document.createElement("p");
    reference.className = "answer-text";
    reference.textContent = "Referenz: " + row.reference_answer;
    details.append(reference);
  }
  if (row.log_excerpt) {
    const log = document.createElement("pre");
    log.className = "answer-text";
    log.textContent = row.log_excerpt;
    details.append(log);
  }
  node.append(details);
  return node;
}

function renderTable(rows) {
  const body = byId("moe-table");
  body.replaceChildren();
  for (const row of rows) {
    const tr = document.createElement("tr");
    if (row.status === "not_run" || row.status === "pending") tr.className = "row-pending";
    else if (row.status !== "complete" && row.status !== "truncated") tr.className = "row-failed";
    const combination = document.createElement("td");
    const name = document.createElement("strong");
    name.textContent = row.label ?? row.placement_id ?? "Lauf";
    const meta = document.createElement("div");
    meta.className = "mono";
    meta.textContent = [row.backend, row.model, row.quantization].filter(Boolean).join(" · ");
    combination.append(name, meta);
    tr.append(combination);
    const state = document.createElement("td");
    state.className = "state";
    state.append(statusBadge(row.status ?? "pending"));
    tr.append(state);
    tr.append(cell(miB(row.gpu_vram_mib), "num"));
    tr.append(cell(miB(row.host_ram_mib), "num"));
    tr.append(cell(Number.isFinite(row.ttft_ms) ? number(row.ttft_ms) + " ms" : "—", "num"));
    tr.append(cell(Number.isFinite(row.decode_tps) ? number(row.decode_tps, 1) + " t/s" : "—", "num"));
    tr.append(cell(row.placement ?? "—"));
    tr.append(cell(row.metrics_source ?? row.source ?? "—"));
    tr.append(detailsCell(row));
    body.append(tr);
  }
  if (!rows.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 9;
    td.className = "empty-state";
    td.textContent = "Noch keine getestete Platzierung geladen. Ohne Aufzeichnung bleibt die Tabelle leer.";
    tr.append(td);
    body.append(tr);
  }
}

function renderMemory(rows) {
  const box = byId("moe-memory");
  box.replaceChildren();
  const row = rows.find((entry) => entry.status === "complete" && Array.isArray(entry.memory_segments) && entry.memory_segments.length);
  if (!row) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = "Keine getrennten Speichersegmente vom Backend geliefert.";
    box.append(note);
    return;
  }
  const maximum = Math.max(1, ...row.memory_segments.map((segment) => segment.mib));
  for (const segment of row.memory_segments) {
    const line = document.createElement("div");
    line.className = "memory-bar";
    const label = document.createElement("span");
    label.className = "memory-bar-label";
    label.textContent = segment.label;
    const track = document.createElement("div");
    track.className = "memory-bar-track";
    const bar = document.createElement("span");
    bar.className = "memory-segment " + (/PLE/i.test(segment.label) ? "ple" : /RAM|Host|Puffer/i.test(segment.label) ? "host" : "");
    bar.style.width = Math.max(1, 100 * segment.mib / maximum) + "%";
    bar.title = miB(segment.mib);
    track.append(bar);
    const value = document.createElement("span");
    value.className = "memory-bar-label";
    value.textContent = miB(segment.mib);
    line.append(label, track, value);
    box.append(line);
  }
}

function renderReading(rows) {
  const parts = [];
  const successful = rows.filter((row) => row.status === "complete" || row.status === "truncated");
  for (const row of rows) {
    if (row.status === "complete" || row.status === "truncated") {
      parts.push(`${row.label}: ${number(row.ttft_ms)} ms bis zum ersten Token, ${number(row.decode_tps, 1)} t/s.`);
    } else if (row.status === "oom") {
      parts.push(`${row.label}: Speicherfehler; kein Durchsatz und kein Vergleichsfaktor.`);
    } else if (row.status === "not_run") {
      parts.push(`${row.label}: nicht gestartet; diese Zeile ist keine Messung.`);
    } else if (row.status) {
      parts.push(`${row.label}: ${row.status}.`);
    }
  }
  if (successful.length >= 2) {
    const rates = successful.map((row) => row.decode_tps).filter(Number.isFinite);
    if (rates.length >= 2) {
      const low = Math.min(...rates);
      const high = Math.max(...rates);
      parts.push(`Durchsatzspanne der erfolgreichen Läufe: ${number(low, 1)} bis ${number(high, 1)} t/s; der Faktor ${number(high / low, 2)}× gilt nur für diese Kombination.`);
    }
  } else {
    parts.push("Ein Durchsatzvergleich fehlt, weil nicht zwei erfolgreiche, vergleichbare Läufe vorliegen.");
  }
  byId("moe-reading").textContent = parts.join(" ");
}

function renderSource(run) {
  const box = byId("moe-source");
  box.replaceChildren();
  if (!run) {
    const note = document.createElement("p");
    note.textContent = "Noch keine Messung geladen.";
    box.append(note);
    return;
  }
  const title = document.createElement("h3");
  title.textContent = run.title || "Messung";
  const origin = document.createElement("p");
  origin.textContent = originLabel(run.origin) + " · " + formatDate(run.created_at);
  box.append(title, origin);
  const source = run.source ?? {};
  for (const [label, value] of [
    ["Hardware", source.hardware],
    ["Engine", source.engine],
    ["Modell", source.model],
    ["Quantisierung", source.quantization],
    ["Kontext", source.context],
    ["Slots", source.slots],
    ["Hinweis", source.notes],
  ]) {
    if (!value) continue;
    const line = document.createElement("p");
    line.textContent = label + ": " + value;
    box.append(line);
  }
  if (run.kind === "preview") {
    const warning = document.createElement("p");
    warning.className = "error";
    warning.textContent = "Testvorschau · nicht referenzfähig.";
    box.append(warning);
  }
}

function render() {
  const rows = placements();
  const preview = baseRun?.kind === "preview";
  byId("preview-banner").hidden = !preview;
  byId("moe-preview").hidden = !data?.preview || baseRun?.kind === "preview";
  renderTasks();
  const sourceRun = liveRun ?? baseRun;
  const date = sourceRun?.created_at ? formatDate(sourceRun.created_at) : "—";
  byId("moe-source-note").textContent = sourceRun
    ? `${originLabel(sourceRun.origin)} · ${date}${liveRun && baseRun ? " · Vergleich mit Aufzeichnung" : ""}`
    : "Wartet auf verifizierte GPU-only- und Strata-Läufe.";
  readings(byId("moe-run-meta"), [
    ["Testanfrage", taskFor(taskId)?.label ?? "—"],
    ["Quelle", sourceRun ? originLabel(sourceRun.origin) : "—"],
    ["Datum", date],
    ["Platzierung", sourceRun?.source?.placement ?? "—"],
  ]);
  renderTable(rows);
  renderMemory(rows);
  renderReading(rows);
  renderSource(sourceRun);
  if (!rows.length) setMessage("Keine Messung geladen. Starte den vorbereiteten Strata-Lauf oder öffne die Testvorschau.", "queue");
}

function setLiveState() {
  const button = byId("moe-run");
  const note = byId("moe-live-note");
  const state = byId("moe-live-state");
  if (data.live.available) {
    button.disabled = false;
    note.textContent = `Live: ${data.live.model} · ${data.live.placement}`;
    state.textContent = "Strata live verfügbar · eine Konfiguration, eine Warteschlange.";
  } else {
    button.disabled = true;
    note.textContent = data.live.detail ?? "Kein Strata-Backend konfiguriert.";
    state.textContent = "Kein Strata-Backend. Aufzeichnung und Vorschau bleiben lesbar.";
  }
}

async function startLive() {
  if (busy || !taskId) return;
  busy = true;
  byId("moe-run").disabled = true;
  setMessage("Strata-Lauf wird vorbereitet …");
  liveRun = {
    id: "live",
    kind: "measurement",
    origin: "live",
    title: "Live-Messung · Strata",
    created_at: new Date().toISOString(),
    source: {model: data.live.model, placement: data.live.placement, engine: data.live.label},
    results: {[taskId]: {placements: []}},
  };
  render();
  try {
    await events("/api/moe", {task_id: taskId}, (event) => {
      if (event.kind === "queue") {
        setMessage(event.text ?? "In der Warteschlange …", "queue");
      } else if (event.kind === "started") {
        setMessage("Strata-Lauf startet. Eine Inferenzkonfiguration ist aktiv.");
      } else if (event.kind === "status") {
        setMessage(event.text ?? "Läuft …");
      } else if (event.kind === "result") {
        liveRun.results[taskId].placements = [event.result];
        render();
        setMessage("Strata-Lauf abgeschlossen.");
      } else if (event.kind === "run") {
        liveRun = event.run;
        render();
        setMessage("Live-Messung abgeschlossen und unter runs/moe/ gespeichert.");
      }
    });
  } catch (error) {
    setMessage(error.message, "error");
    liveRun = null;
    render();
  } finally {
    busy = false;
    byId("moe-run").disabled = !data.live.available;
  }
}

async function boot() {
  try {
    data = await fetchJson("/api/moe/data");
    baseRun = data.recording ?? data.preview ?? null;
    taskId = data.tasks?.[0]?.id ?? null;
    setLiveState();
    render();
    if (!data.recording && data.preview) {
      setMessage("Keine Referenzaufzeichnung. Die geladene Testvorschau ist als nicht referenzfähig markiert.", "queue");
    }
  } catch (error) {
    setMessage("Messdaten konnten nicht geladen werden: " + error.message, "error");
    byId("moe-live-state").textContent = "Status nicht erreichbar.";
  }
  byId("moe-task").addEventListener("change", (event) => {
    taskId = event.target.value;
    render();
  });
  byId("moe-run").addEventListener("click", startLive);
  byId("moe-preview").addEventListener("click", () => {
    baseRun = data.preview;
    render();
    setMessage("Testvorschau geladen. Nicht für Referenzmessungen verwenden.", "queue");
  });
}

boot();
