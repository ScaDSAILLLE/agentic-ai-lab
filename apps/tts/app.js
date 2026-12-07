import {byId, events, message, number, readings, showAvailability} from "/assets/common.js";

const engines = ["sopro", "omnivoice"];
const texts = {
  short: "Die Warnmeldung wurde geprüft. Die Leitstelle hat deine Rückfrage notiert.",
  long: "Die Leitstelle meldet um 17:45 Uhr eine Abweichung im Abschnitt 12. Sensor B zeigt 23,7 Grad. Die CPU-Auslastung ist auf 64 Prozent gestiegen. Bitte prüfe zuerst das Schichtjournal. Falls dort kein Eintrag steht, rufe die Bereitschaft an und gib die Prüfziffer 4060 an.",
};
const status = byId("session-status");
const ms = (value) => Number.isFinite(value) ? number(value, 1) + " ms" : "—";
const audioUrls = new Map();
const lastMetrics = new Map();
let controller;
let player;
let runNumber = 0;

function makeWav(chunks, rate) {
  const length = chunks.reduce((total, chunk) => total + chunk.length, 0);
  const header = new DataView(new ArrayBuffer(44));
  const ascii = (offset, text) => [...text].forEach((letter, i) => header.setUint8(offset + i, letter.charCodeAt(0)));
  ascii(0, "RIFF");
  header.setUint32(4, length + 36, true);
  ascii(8, "WAVEfmt ");
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, rate, true);
  header.setUint32(28, rate * 2, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  ascii(36, "data");
  header.setUint32(40, length, true);
  return new Blob([header.buffer, ...chunks], {type: "audio/wav"});
}

async function makePlayer() {
  const context = new AudioContext();
  try {
    await context.resume();
  } catch (error) {
    await context.close();
    throw error;
  }
  let next = 0;
  let closing;
  return {
    schedule(bytes, rate) {
      const buffer = context.createBuffer(1, bytes.byteLength / 2, rate);
      const channel = buffer.getChannelData(0);
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      for (let i = 0; i < channel.length; i++) channel[i] = view.getInt16(i * 2, true) / 32768;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      const now = context.currentTime;
      const when = Math.max(now + 0.02, next);
      source.start(when);
      next = when + buffer.duration;
      return (when - now + (context.outputLatency ?? context.baseLatency ?? 0)) * 1000;
    },
    close() {
      closing ??= context.close().catch(() => {});
      return closing;
    },
  };
}

function chart(name, samples) {
  const canvas = byId(name + "-chart");
  const width = canvas.clientWidth || 320;
  const height = 70;
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.strokeStyle = "#16463b";
  ctx.lineWidth = 2;
  const extent = Math.max(100, ...samples.map((sample) => sample.cpu_pct));
  const duration = Math.max(500, ...samples.map((sample) => sample.at_ms));
  ctx.beginPath();
  samples.forEach((sample, i) => {
    const x = 4 + sample.at_ms / duration * (width - 8);
    const y = height - 5 - sample.cpu_pct / extent * (height - 10);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function resource(name, sample) {
  const values = [number(sample.cpu_pct, 1) + " % CPU", number(sample.rss_mib, 1) + " MiB Prozess-RAM"];
  if (Number.isFinite(sample.gpu_mib)) values.push(number(sample.gpu_mib, 1) + " MiB CUDA-Tensoren");
  byId(name + "-resource").textContent = values.join(" · ");
}

function addRun(name, mode, first, metrics) {
  byId("history").hidden = false;
  const row = document.createElement("tr");
  for (const value of [
    runNumber, name + (mode === "stream" ? " · Streaming" : " · Datei"),
    ms(first), ms(metrics.synthesis_ms), number(metrics.rtf, 3),
  ]) {
    const cell = document.createElement("td");
    cell.textContent = value;
    row.append(cell);
  }
  byId("runs").prepend(row);
}

function updateSummary(failed) {
  const summary = byId("tts-summary");
  if (!summary) return;
  if (failed) {
    summary.textContent = "Mindestens eine Engine hat keine vollständigen Messdaten geliefert. Prüfe die Statusmeldung der betroffenen Karte und starte den Lauf erneut.";
    return;
  }
  const sopro = lastMetrics.get("sopro");
  const omni = lastMetrics.get("omnivoice");
  if (!sopro || !omni) {
    summary.textContent = "Starte beide Engines, um den direkten Vergleich zu sehen.";
    return;
  }
  if (!Number.isFinite(sopro.first) || !Number.isFinite(omni.first)) {
    summary.textContent = "Mindestens eine Engine hat keinen Audioblock geliefert. Prüfe die Statusmeldungen und starte den Lauf erneut.";
    return;
  }
  const mode = sopro.mode === "stream" ? "Streaming" : "komplette Datei";
  const lead = sopro.first <= omni.first ? "Sopro" : "OmniVoice";
  const difference = Math.abs(sopro.first - omni.first);
  summary.textContent = `Sopro (${mode}) liefert den ersten Block nach ${ms(sopro.first)}, OmniVoice nach ${ms(omni.first)}. ${lead} ist ${ms(difference)} früher. RTF: Sopro ${number(sopro.rtf, 3)}, OmniVoice ${number(omni.rtf, 3)}. Für eine Live-Antwort zählt der erste Block; für eine vorproduzierte Datei die vollständige Synthese.`;
}

async function speak(name, text, mode, play, signal) {
  const notice = byId(name + "-status");
  const audio = byId(name + "-audio");
  const timing = byId(name + "-timing");
  const chunks = [];
  const samples = [];
  let rate;
  let first = null;
  let audible = null;
  let queueMs = null;
  lastMetrics.delete(name);
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  audio.hidden = true;
  if (audioUrls.has(name)) URL.revokeObjectURL(audioUrls.get(name));
  audioUrls.delete(name);
  readings(timing, []);
  chart(name, []);
  byId(name + "-resource").textContent = "Warte auf Ressourcenwerte …";
  message(notice, "Anfrage gesendet …");
  const started = performance.now();

  try {
    await events("/api/tts/" + name, {text, mode}, (event) => {
      if (event.kind === "status") message(notice, event.text);
      if (event.kind === "started") {
        queueMs = event.queue_ms;
        message(notice, "Live-Synthese läuft …");
      }
      if (event.kind === "sample") {
        samples.push(event);
        resource(name, event);
        chart(name, samples);
      }
      if (event.kind === "audio") {
        rate = event.rate;
        const chunk = Uint8Array.from(atob(event.pcm), (character) => character.charCodeAt(0));
        chunks.push(chunk);
        if (first === null) {
          first = performance.now() - started;
          message(notice, "Erster Audioblock nach " + ms(first));
        }
        if (play) {
          const delay = play.schedule(chunk, rate);
          if (audible === null) audible = performance.now() - started + delay;
        }
      }
      if (event.kind === "result") {
        const url = URL.createObjectURL(makeWav(chunks, rate));
        audioUrls.set(name, url);
        audio.src = url;
        audio.hidden = false;
        lastMetrics.set(name, {mode, first, ...event});
        message(notice, "Live gemessen · " + number(event.audio_s, 2) + " s Audio");
        readings(timing, [
          ["Erster Block · Browser", ms(first)], ["Wiedergabestart · geschätzt", ms(audible)],
          ["Warteschlange", ms(queueMs)], ["Erster Block · Server", ms(event.first_audio_ms)],
          ["Synthese", ms(event.synthesis_ms)], ["Real-Time Factor", number(event.rtf, 3)],
          ["CPU-Zeit", ms(event.cpu_ms)], ["Prozess-RAM am Ende", number(event.rss_mib, 1) + " MiB"],
          ...(Number.isFinite(event.gpu_mib) ? [["CUDA-Tensoren am Ende", number(event.gpu_mib, 1) + " MiB"]] : []),
        ]);
        addRun(name, mode, first, event);
      }
    }, signal);
  } catch (error) {
    message(notice, signal.aborted ? "Abgebrochen." : error.message, !signal.aborted);
    if (play) await play.close();
    throw error;
  }
}

for (const [id, text] of Object.entries(texts)) {
  byId(id).addEventListener("click", () => { byId("text").value = text; });
}
byId("text").value = texts.long;
byId("stop").addEventListener("click", () => {
  controller?.abort();
  player?.close();
});
byId("speech-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = byId("text").value.trim();
  if (!text) {
    message(status, "Bitte Text eingeben.", true);
    return;
  }
  byId("start").disabled = true;
  byId("stop").disabled = false;
  controller = new AbortController();
  lastMetrics.clear();
  const {signal} = controller;
  const listener = byId("listen").value;
  const mode = byId("mode").value;
  runNumber += 1;
  message(status, "Beide Anfragen werden gleichzeitig gestartet.");
  byId("tts-summary").textContent = "Messung läuft …";
  try {
    await player?.close();
    player = listener === "none" ? null : await makePlayer().catch(() => null);
    if (signal.aborted) {
      await player?.close();
      return;
    }
    const result = await Promise.allSettled(engines.map((name) =>
      speak(name, text, name === "sopro" ? mode : "batch", listener === name ? player : null, signal)));
    if (signal.aborted) {
      message(status, "Messung abgebrochen.");
      byId("tts-summary").textContent = "Messung abgebrochen. Die bisherigen Werte sind unvollständig; starte den Lauf erneut.";
    } else {
      const failed = result.filter((item) => item.status === "rejected").length;
      message(status, failed ? "Mindestens ein Backend-Lauf ist fehlgeschlagen." : "Beide Messungen abgeschlossen.", failed > 0);
      updateSummary(failed > 0);
    }
  } finally {
    byId("start").disabled = false;
    byId("stop").disabled = true;
    controller = null;
  }
});
showAvailability([["sopro", "Sopro"], ["omnivoice", "OmniVoice"]]);
