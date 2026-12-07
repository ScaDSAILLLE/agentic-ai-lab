import { byId, events, fetchJson, formatDate, number, originLabel, readings, short, statusClass } from "/assets/common.js";
import { renderKvChart } from "/assets/chart.js";

let data = null;
let currentRun = null;
let taskId = null;
let busy = false;

const STATUS = {
  complete: "vollständig",
  truncated: "abgeschnitten",
  error: "Fehler",
  pending: "läuft",
  not_run: "nicht gelaufen",
};

function firstTask(run) {
  if (run?.results) {
    const found = Object.keys(run.results).find((id) => data.tasks.some((task) => task.id === id));
    if (found) return found;
  }
  return data?.tasks?.[0]?.id ?? null;
}

function taskFor(id) {
  return data?.tasks?.find((task) => task.id === id) ?? null;
}

function evictionCount(value) {
  if (Array.isArray(value)) return value.length;
  return Number.isFinite(value) ? value : 0;
}

function firstEviction(value) {
  const values = Array.isArray(value) ? value : [];
  return values.length ? Math.min(...values) : null;
}

function setMessage(value, kind = "") {
  const element = byId("kv-message");
  element.textContent = value;
  element.className = "status" + (kind ? " " + kind : "");
}

function cell(text, className = "") {
  const node = document.createElement("td");
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function renderTaskOptions() {
  const select = byId("kv-task");
  select.replaceChildren();
  for (const task of data?.tasks ?? []) {
    const option = document.createElement("option");
    option.value = task.id;
    option.textContent = task.label;
    option.selected = task.id === taskId;
    select.append(option);
  }
}

function renderSource(run) {
  const box = byId("kv-source");
  box.replaceChildren();
  const title = document.createElement("h3");
  title.textContent = run.title || "Messung";
  const origin = document.createElement("p");
  origin.textContent = originLabel(run.origin) + " · " + formatDate(run.created_at);
  box.append(title, origin);
  const source = run.source ?? {};
  const rows = [
    ["Modell", source.model],
    ["Engine", source.engine],
    ["Hardware", source.hardware],
    ["Software", source.software],
    ["Commit", source.commit],
    ["Hinweis", source.notes],
  ];
  for (const [name, value] of rows) {
    if (!value) continue;
    const line = document.createElement("p");
    line.textContent = name + ": " + value;
    box.append(line);
  }
  if (run.kind === "preview") {
    const warning = document.createElement("p");
    warning.className = "error";
    warning.textContent = "Testvorschau · nicht referenzfähig.";
    box.append(warning);
  } else if (run.reference_eligible === false) {
    const warning = document.createElement("p");
    warning.className = "error";
    warning.textContent = "Keine vollständige Referenz: mindestens eine Variante hat das Ausgabelimit erreicht.";
    box.append(warning);
  }
}

function renderTaskInfo(task) {
  const box = byId("kv-task-info");
  box.replaceChildren();
  if (!task) {
    box.textContent = "Keine Aufgabe ausgewählt.";
    return;
  }
  const prompt = document.createElement("p");
  prompt.textContent = task.prompt;
  const meta = document.createElement("p");
  meta.textContent = `Referenz: ${task.reference_answer} · ${task.dataset} · Split ${task.split} · Aufgabe ${task.problem_id}`;
  const note = document.createElement("p");
  note.textContent = task.note;
  box.append(prompt, meta, note);
}

function answerCell(result) {
  const node = document.createElement("td");
  if (!result) {
    node.textContent = "—";
    return node;
  }
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = short(result.answer ?? result.error ?? "keine Antwort", 54);
  details.append(summary);
  if (result.answer) {
    const answer = document.createElement("p");
    answer.className = "answer-text";
    answer.textContent = result.answer;
    details.append(answer);
  }
  if (result.reference_answer) {
    const reference = document.createElement("p");
    reference.className = "answer-text";
    reference.textContent = "Referenz: " + result.reference_answer;
    details.append(reference);
  }
  node.append(details);
  return node;
}

function renderKpis(variants, results, series) {
  const box = byId("kv-kpis");
  box.replaceChildren();
  const prompts = variants.map((variant) => results[variant.id]?.prompt_tokens).filter(Number.isFinite);
  const outputs = variants.map((variant) => results[variant.id]?.answer_tokens).filter(Number.isFinite);
  const evictions = variants.map((variant) => firstEviction(series[variant.id]?.evictions)).filter(Number.isFinite);
  const evicted = variants.map((variant) => Number(results[variant.id]?.evicted_tokens)).filter(Number.isFinite);
  const correct = variants.map((variant) => results[variant.id]?.correct).filter((value) => value === true).length;
  const checked = variants.map((variant) => results[variant.id]?.correct).filter((value) => value !== undefined && value !== null).length;
  const items = [
    [prompts.length ? number(prompts[0]) : "—", "Prompt-Tokens"],
    [outputs.length ? number(Math.max(...outputs)) : "—", "Ausgabetokens"],
    [evictions.length ? number(Math.min(...evictions)) : "keine", "Erste Eviction"],
    [evicted.length ? number(Math.max(...evicted)) : "—", "Entfernte Einträge"],
    [checked ? `${correct}/${checked}` : "—", "Antworten richtig"],
  ];
  for (const [value, label] of items) {
    const card = document.createElement("div");
    card.className = "kpi";
    const strong = document.createElement("strong");
    strong.textContent = value;
    const span = document.createElement("span");
    span.textContent = label;
    card.append(strong, span);
    box.append(card);
  }
}

function renderTable(variants, results) {
  const body = byId("kv-table");
  body.replaceChildren();
  for (const variant of variants) {
    const result = results[variant.id];
    const row = document.createElement("tr");
    if (!result) row.className = "row-pending";
    if (result?.status && result.status !== "complete" && result.status !== "truncated") row.className = "row-failed";
    row.append(cell(variant.label));
    row.append(cell(variant.budget_tokens == null ? "—" : number(variant.budget_tokens), "num"));
    row.append(cell(number(result?.prompt_tokens), "num"));
    row.append(cell(number(result?.answer_tokens), "num"));
    row.append(cell(Number.isFinite(result?.decode_tps) ? number(result.decode_tps, 1) + " t/s" : "—", "num"));
    row.append(cell(number(result?.kv_peak), "num"));
    row.append(cell(result ? number(evictionCount(result.evictions)) : "—", "num"));
    const state = document.createElement("td");
    state.className = "state";
    const badge = document.createElement("span");
    const status = result?.status ?? "pending";
    badge.className = "status-badge " + (status === "complete" ? "status-live" : status === "truncated" ? "status-preview" : "status-waiting");
    badge.textContent = STATUS[status] ?? status;
    state.append(badge);
    if (result?.correct === true) state.append(document.createTextNode(" richtig"));
    if (result?.correct === false) state.append(document.createTextNode(" falsch"));
    row.append(state);
    row.append(answerCell(result));
    body.append(row);
  }
  if (!body.children.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 9;
    cell.className = "empty-state";
    cell.textContent = "Für diese Aufgabe liegt noch keine Messung vor.";
    row.append(cell);
    body.append(row);
  }
}

function renderEvents(variants, results) {
  const body = byId("kv-events");
  body.replaceChildren();
  const optimized = variants.find((variant) => variant.method === "triattention");
  const result = optimized ? results[optimized.id] : null;
  const events = result?.events ?? [];
  if (!result) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 6;
    cell.className = "empty-state";
    cell.textContent = "Noch kein TriAttention-Lauf.";
    row.append(cell);
    body.append(row);
    return;
  }
  if (!events.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 6;
    cell.className = "empty-state";
    cell.textContent = result.status === "complete"
      ? "In diesem Lauf wurde das Budget nicht erreicht; es gab keine Eviction."
      : "Keine Eviction-Daten vom Backend.";
    row.append(cell);
    body.append(row);
    return;
  }
  for (const event of events) {
    const row = document.createElement("tr");
    row.append(cell(event.token == null ? "—" : number(event.token), "num"));
    row.append(cell(event.before == null ? "—" : number(event.before), "num"));
    row.append(cell(event.after == null ? "—" : number(event.after), "num"));
    row.append(cell(event.removed == null ? "—" : number(event.removed), "num"));
    row.append(cell(event.reclaimed_blocks == null ? "—" : number(event.reclaimed_blocks), "num"));
    row.append(cell(event.reason ?? "—"));
    body.append(row);
  }
}

function renderReading(variants, results, series) {
  const notes = [];
  for (const variant of variants) {
    const result = results[variant.id];
    if (!result) {
      notes.push(`${variant.label}: noch kein Ergebnis.`);
      continue;
    }
    if (result.status !== "complete" && result.status !== "truncated") {
      notes.push(`${variant.label}: ${result.error ?? STATUS[result.status] ?? result.status}.`);
      continue;
    }
    const evictions = evictionCount(result.evictions);
    const first = firstEviction(series[variant.id]?.evictions);
    const budget = variant.budget_tokens == null ? "ohne Budget" : `Budget ${number(variant.budget_tokens)}`;
    const answer = result.correct === true ? "Antwort richtig" : result.correct === false ? "Antwort falsch" : "Antwort nicht bewertet";
    const reason = result.truncated ? "Ausgabelimit erreicht" : answer;
    notes.push(`${variant.label}: ${budget}, ${evictions} Evictions${first == null ? "" : ` ab Token ${number(first)}`}, ${number(result.decode_tps, 1)} t/s, ${reason}.`);
  }
  byId("kv-reading").textContent = notes.length
    ? notes.join(" ")
    : "Sobald eine Messung geladen ist, stehen hier die beobachteten Unterschiede.";
}

function render() {
  const task = taskFor(taskId);
  const isPreview = currentRun?.kind === "preview";
  byId("preview-banner").hidden = !isPreview;
  byId("kv-preview").hidden = !data?.preview || isPreview;
  byId("kv-task-help").textContent = task?.note ?? "Beide Varianten nutzen denselben Prompt und dieselbe Ausgabelänge.";
  renderTaskOptions();
  renderTaskInfo(task);

  if (!currentRun) {
    byId("kv-source-note").textContent = "Wartet auf einen verifizierten TriAttention-Lauf.";
    byId("kv-run-meta").replaceChildren();
    byId("kv-kpis").replaceChildren();
    renderKvChart(byId("kv-chart"), {variants: data?.variants ?? [], series: {}});
    renderTable(data?.variants ?? [], {});
    renderEvents(data?.variants ?? [], {});
    byId("kv-reading").textContent = "Keine Aufzeichnung geladen. Starte einen Live-Lauf oder öffne die Testvorschau.";
    byId("kv-source").replaceChildren();
    return;
  }

  const variants = currentRun.variants?.length ? currentRun.variants : data.variants;
  const results = currentRun.results?.[taskId] ?? {};
  const series = currentRun.series?.[taskId] ?? {};
  byId("kv-source-note").textContent = `${originLabel(currentRun.origin)} · ${formatDate(currentRun.created_at)} · ${short(currentRun.title, 80)}`;
  readings(byId("kv-run-meta"), [
    ["Quelle", originLabel(currentRun.origin)],
    ["Datum", formatDate(currentRun.created_at)],
    ["Modell", currentRun.source?.model ?? "Qwen3-8B"],
    ["Einheit", currentRun.instrumentation?.kv_unit ?? "entries"],
  ]);
  const rawUnit = Object.values(results).find((item) => item?.kv_unit)?.kv_unit
    ?? currentRun.instrumentation?.kv_unit ?? "entries";
  const unit = rawUnit === "entries" ? "Einträge" : rawUnit;
  byId("kv-peak-header").textContent = `Peak KV (${unit})`;
  const approximateX = Object.values(series).some((value) => value?.x_unit === "generated_tokens_estimate");
  const xLabel = approximateX ? "Generierte Tokens (aus Scheduler-Schritten abgeleitet)" : "Generierte Tokens";
  renderKpis(variants, results, series);
  renderKvChart(byId("kv-chart"), {variants, series, unit, xLabel});
  renderTable(variants, results);
  renderEvents(variants, results);
  renderReading(variants, results, series);
  renderSource(currentRun);
  if (!Object.keys(results).length) {
    setMessage("Für diese Aufgabe liegt in der geladenen Messung kein Lauf vor. Wähle eine andere Aufgabe oder starte live.", "queue");
  }
}

function setLiveState() {
  const button = byId("kv-run");
  const note = byId("kv-live-note");
  const state = byId("kv-live-state");
  if (data.live.available) {
    button.disabled = false;
    note.textContent = `Live: ${data.live.model} am ${data.live.detail}`;
    state.textContent = "Live verfügbar · ein aktiver Lauf, begrenzte Warteschlange.";
  } else {
    button.disabled = true;
    note.textContent = data.live.detail ?? "Kein Live-Runner konfiguriert.";
    state.textContent = "Kein Live-Runner. Aufzeichnung und Vorschau bleiben bedienbar.";
  }
}

async function startLive() {
  if (busy || !taskId) return;
  busy = true;
  byId("kv-run").disabled = true;
  setMessage("TriAttention-Lauf wird vorbereitet …");
  const task = taskFor(taskId);
  const liveRun = {
    id: "live",
    kind: "measurement",
    origin: "live",
    title: "Live-Messung · " + task.label,
    created_at: new Date().toISOString(),
    source: {model: "Qwen3-8B", engine: data.live.label},
    tasks: [task],
    variants: data.variants,
    results: {[taskId]: {}},
    series: {[taskId]: {}},
  };
  currentRun = liveRun;
  render();
  try {
    await events("/api/kv", {task_id: taskId}, (event) => {
      if (event.kind === "queue") {
        setMessage(event.text ?? "In der Warteschlange …", "queue");
      } else if (event.kind === "started") {
        setMessage("Full Attention und TriAttention werden nacheinander gemessen.");
      } else if (event.kind === "status") {
        setMessage(event.text ?? "Läuft …");
      } else if (event.kind === "variant_start") {
        setMessage(`${event.label ?? "Variante"} läuft …`);
      } else if (event.kind === "variant_result") {
        liveRun.results[taskId][event.variant_id] = event.result;
        liveRun.series[taskId][event.variant_id] = event.result?.series ?? {};
        render();
        setMessage(`${event.result?.variant_id ?? "Variante"} abgeschlossen.`);
      } else if (event.kind === "run") {
        currentRun = event.run;
        taskId = firstTask(currentRun) ?? taskId;
        render();
        setMessage("Live-Messung abgeschlossen und unter runs/kv/ gespeichert.");
      }
    });
  } catch (error) {
    setMessage(error.message, "error");
    if (!currentRun?.results?.[taskId] || !Object.keys(currentRun.results[taskId]).length) {
      currentRun = data.recording ?? data.preview ?? null;
      render();
    }
  } finally {
    busy = false;
    byId("kv-run").disabled = !data.live.available;
  }
}

async function boot() {
  try {
    data = await fetchJson("/api/kv/data");
    currentRun = data.recording ?? data.preview ?? null;
    taskId = firstTask(currentRun);
    setLiveState();
    render();
    if (!data.recording && data.preview) {
      setMessage("Keine Referenzaufzeichnung. Die geladene Testvorschau ist als nicht referenzfähig markiert.", "queue");
    }
  } catch (error) {
    setMessage("Messdaten konnten nicht geladen werden: " + error.message, "error");
    byId("kv-live-state").textContent = "Status nicht erreichbar.";
  }
  byId("kv-task").addEventListener("change", async (event) => {
    taskId = event.target.value;
    try {
      data = await fetchJson("/api/kv/data?task_id=" + encodeURIComponent(taskId));
      currentRun = data.recording ?? data.preview ?? null;
      setLiveState();
      render();
    } catch (error) {
      setMessage("Messdaten konnten nicht geladen werden: " + error.message, "error");
    }
  });
  byId("kv-run").addEventListener("click", startLive);
  byId("kv-preview").addEventListener("click", () => {
    currentRun = data.preview;
    taskId = firstTask(currentRun);
    render();
    setMessage("Testvorschau geladen. Nicht für Referenzmessungen verwenden.", "queue");
  });
}

boot();
