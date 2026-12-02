import {byId, chartRow, events, fetchJson, message, number, readings, showAvailability} from "/assets/common.js";
import {simulate} from "./replay.js";

let data;
const modes = {gpu: "A · GPU", ram: "B · RAM", cache: "C · Expert-Cache"};
const selectedScenario = () => byId("scenario").value;

function row(values) {
  const element = document.createElement("tr");
  for (const value of values) {
    const cell = document.createElement("td");
    cell.textContent = value;
    element.append(cell);
  }
  return element;
}

function renderBench(scenario) {
  const bench = byId("bench");
  const entries = ["gpu", "ram", "cache"].flatMap((mode) =>
    data.benchmark.filter((item) => item.scenario === scenario && item.mode === mode));
  bench.hidden = entries.length === 0;
  byId("bench-note").textContent = entries.length
    ? "VRAM-Werte gelten für das gesamte gemessene Gerät. Die Rohdaten bleiben beim Host."
    : "Für diese Aufgabe sind noch keine Referenzläufe hinterlegt. Der Live-Lauf bleibt verfügbar, sobald der Backend-Server bereit ist.";
  bench.querySelector("tbody").replaceChildren(...entries.map((item) => row([
    modes[item.mode], number(item.decode_median, 1) + " Token/s",
    number(item.decode_min, 1) + "–" + number(item.decode_max, 1) + " Token/s",
    item.vram_peak_median_mib === null ? "—" : number(item.vram_peak_median_mib) + " MiB",
    number(item.runs.length),
  ])));
}

function renderReplay() {
  if (!data) return;
  const scenario = selectedScenario();
  const budget = Number(byId("budget").value);
  const trace = data.trace;
  const target = trace.workloads?.[scenario];
  renderBench(scenario);
  byId("live-mode").textContent = "Live-Konfiguration · " + data.live_mode;
  if (!target?.length || !trace.profile?.length) {
    byId("replay-results").hidden = true;
    message(byId("trace-status"), "Für diese Aufgabe gibt es keinen Routing-Trace.");
    return;
  }
  byId("trace-source").textContent = trace.source === "recorded-routing"
    ? "Simulation · aufgezeichnetes Routing"
    : "Simulation · synthetisches Routing";
  byId("replay-results").hidden = false;
  const labels = [["LRU ab leerem Cache", "lru"], ["Vorgeladenes Profil", "profile"]];
  const results = labels.map(([label, policy]) => [label, simulate(trace.profile, target, trace.layer_bytes, budget, policy)]);
  const chart = byId("replay-chart");
  chart.replaceChildren();
  const summary = [];
  byId("replay-table").replaceChildren(...results.map(([label, value]) => {
    const total = value.hit + value.miss;
    const percent = total ? 100 * value.hit / total : 0;
    summary.push(label + " " + number(percent, 1) + " Prozent Treffer");
    chartRow(chart, label, [
      [value.hit, "", number(value.hit) + " Treffer"],
      [value.miss, "alt", number(value.miss) + " Misses"],
    ], total);
    return row([label, number(percent, 1) + " %", number(value.gibTransferred, 2) + " GiB", number(value.gibResident, 2) + " GiB"]);
  }));
  chart.setAttribute("aria-label", summary.join(", "));
  message(byId("trace-status"), number(results[0][1].hit + results[0][1].miss) + " Expert-Zugriffe in dieser Aufgabe.");
}

for (const key of ["scenario", "budget"]) byId(key).addEventListener("change", renderReplay);
try {
  data = await fetchJson("/api/moe-data");
  renderReplay();
} catch (error) {
  message(byId("trace-status"), error.message, true);
}

byId("live").addEventListener("click", async () => {
  const button = byId("live");
  const status = byId("live-status");
  const scenario = selectedScenario();
  button.disabled = true;
  byId("live-readings").hidden = true;
  byId("live-output").hidden = true;
  message(status, "Live-Messung startet …");
  try {
    await events("/api/moe", {scenario}, (event) => {
      if (event.kind === "status") message(status, event.text);
      if (event.kind === "first") message(status, "Erster Text nach " + number(event.ms, 1) + " ms");
      if (event.kind === "result") {
        message(status, "Live gemessen · " + (scenario === "code" ? "Code" : "Betriebsanleitung"));
        readings(byId("live-readings"), [
          ["Erster Text", number(event.ttft_ms, 1) + " ms"],
          ["Prefill", number(event.prefill_ms, 1) + " ms"],
          ["Decode", number(event.decode_tps, 1) + " Token/s"],
        ]);
        byId("live-readings").hidden = false;
        byId("live-output").hidden = false;
        byId("live-output").querySelector("pre").textContent = event.answer;
      }
    });
  } catch (error) {
    message(status, error.message, true);
  } finally {
    button.disabled = false;
  }
});
showAvailability([["moe", "llama.cpp"]]);
