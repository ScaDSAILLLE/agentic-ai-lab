import {byId, chartRow, events, message, number, showAvailability} from "/assets/common.js";

const history = [];
const status = byId("status");
const ms = (value) => Number.isFinite(value) ? number(value, 1) + " ms" : "—";
const position = (value) => value === "early" ? "Vor dem Handbuch" : "Nach dem Handbuch";
const runLabel = (value) => value === "cold" ? "Ohne Wiederverwendung" : "Mit Wiederverwendung";

function row(values) {
  const element = document.createElement("tr");
  for (const value of values) {
    const cell = document.createElement("td");
    cell.textContent = value;
    element.append(cell);
  }
  return element;
}

function render(result) {
  const {cold, warm} = result;
  byId("results").hidden = false;
  byId("history").hidden = false;
  byId("prefix").textContent = position(result.placement) + " · " +
    number(result.common_prefix_tokens) + " gemeinsame Tokens von " + number(result.input_tokens);
  const timeline = byId("timeline");
  timeline.replaceChildren();
  timeline.setAttribute("aria-label", "Erster Text ohne Cache " + ms(cold.ttft_ms) + ", mit Cache " + ms(warm.ttft_ms));
  const maximum = Math.max(cold.total_ms, warm.total_ms);
  for (const [id, run] of [["cold", cold], ["warm", warm]]) {
    const first = run.ttft_ms ?? run.total_ms;
    chartRow(timeline, runLabel(id), [
      [first, "alt", ms(run.ttft_ms) + " bis zum ersten Text"],
      [run.total_ms - first, "neutral", ms(run.total_ms) + " bis zum Ende"],
    ], maximum);
  }
  byId("metrics").replaceChildren(...[["cold", cold], ["warm", warm]].map(([id, run]) => row([
    runLabel(id), number(run.cached_tokens), number(run.processed_tokens), ms(run.prefill_ms),
    number(run.decode_tps, 1) + " Token/s",
  ])));
  byId("answers").textContent = [cold.answer, warm.answer].join("\n\n");
  byId("runs").prepend(row([
    position(result.placement), number(result.input_tokens), number(warm.cached_tokens),
    ms(cold.ttft_ms), ms(warm.ttft_ms),
  ]));
}

byId("kv-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("start");
  button.disabled = true;
  message(status, "Messpaar wird gestartet …");
  let phase;
  try {
    await events("/api/kv", {
      length: Number(byId("length").value),
      placement: byId("placement").value,
      order: byId("order").value,
    }, (item) => {
      if (item.kind === "status") message(status, item.text);
      if (item.kind === "phase") {
        phase = runLabel(item.run);
        message(status, phase + " läuft …");
      }
      if (item.kind === "first") message(status, phase + " · erster Text nach " + ms(item.ms));
      if (item.kind === "result") {
        history.push(item);
        render(item);
        message(status, "Messpaar abgeschlossen.");
      }
    });
  } catch (error) {
    message(status, error.message, true);
  } finally {
    button.disabled = false;
  }
});

byId("export").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(history, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "kv-cache-messpaare.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

showAvailability([["kv", "llama.cpp"]]);
