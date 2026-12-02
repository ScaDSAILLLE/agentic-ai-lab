"""Run one prewarmed speech engine and stream PCM and resource samples."""

import argparse
import base64
import contextlib
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime import Handler, LabError, Lane, clock, ms


def load_engine(args):
    import torch

    torch.set_num_threads(args.threads)
    if args.engine == "sopro":
        from sopro import SoproTTS

        model = SoproTTS.from_pretrained(
            args.model or "samuel-vitorino/sopro-v2-turbo",
            device="cpu",
            quantization="int8" if args.int8 else None,
        )
        with torch.inference_mode():
            batch_ref = model.prepare_reference(ref_audio_path=args.voice, stream=False)
            stream_ref = model.prepare_reference(ref_audio_path=args.voice, stream=True)

        def generate(text, mode):
            if mode == "stream":
                yield from model.stream(text, ref=stream_ref, lang="de", chunk_frames=64)
            else:
                yield model.synthesize(text, ref=batch_ref, lang="de")
        return torch, model.sample_rate, generate

    from omnivoice import OmniVoice
    import soundfile

    if not torch.cuda.is_available():
        raise SystemExit("OmniVoice benötigt in diesem Lab ein CUDA-fähiges PyTorch.")
    model = OmniVoice.from_pretrained(
        args.model or "k2-fsa/OmniVoice",
        device_map="cuda:0",
        dtype=torch.float16,
    )
    waveform, rate = soundfile.read(args.voice, dtype="float32", always_2d=True)
    transcript = Path(args.transcript).read_text(encoding="utf-8-sig").strip()
    if not transcript:
        raise SystemExit("Die Referenz-Transkription ist leer.")
    with torch.inference_mode():
        reference = model.create_voice_clone_prompt(
            ref_audio=(torch.from_numpy(waveform.T.copy()), rate),
            ref_text=transcript,
        )

    def generate(text, _mode):
        yield model.generate(text=text, language="de", voice_clone_prompt=reference)[0]
    return torch, model.sampling_rate, generate


def run(args):
    import numpy as np
    import psutil

    torch, rate, generate = load_engine(args)
    is_cuda = args.engine == "omnivoice"
    with torch.inference_mode():
        for mode in ("batch",) if is_cuda else ("batch", "stream"):
            for _chunk in generate("Die Leitstelle ist bereit.", mode):
                pass
    lane = Lane()
    process = psutil.Process()
    mib = 1024**2

    def synthesize(text, mode, emit):
        requested = clock()
        with lane.enter(emit):
            start = clock()
            cpu_before = process.cpu_times()
            emit({"kind": "started", "queue_ms": ms(start - requested)})
            stop = threading.Event()
            output_lock = threading.Lock()
            disconnected = threading.Event()

            def send(event):
                with output_lock:
                    if disconnected.is_set():
                        raise BrokenPipeError()
                    try:
                        emit(event)
                    except OSError:
                        disconnected.set()
                        raise

            def sample():
                process.cpu_percent()
                try:
                    while not stop.is_set():
                        send({
                            "kind": "sample",
                            "at_ms": ms(clock() - start),
                            "cpu_pct": process.cpu_percent(),
                            "rss_mib": round(process.memory_info().rss / mib, 1),
                            "gpu_mib": round(torch.cuda.memory_allocated() / mib, 1) if is_cuda else None,
                        })
                        stop.wait(0.25)
                except OSError:
                    pass

            sampler = threading.Thread(target=sample, daemon=True)
            sampler.start()
            samples = 0
            first_ms = None
            try:
                with torch.inference_mode():
                    for chunk in generate(text, mode):
                        if hasattr(chunk, "detach"):
                            chunk = chunk.detach().float().cpu().numpy()
                        pcm = np.asarray(chunk).reshape(-1)
                        if not pcm.size:
                            continue
                        pcm = (np.clip(pcm, -1.0, 1.0) * 32767).astype("<i2")
                        if first_ms is None:
                            first_ms = ms(clock() - start)
                        samples += pcm.size
                        for offset in range(0, pcm.size, rate * 2):
                            part = pcm[offset:offset + rate * 2]
                            send({
                                "kind": "audio",
                                "rate": rate,
                                "pcm": base64.b64encode(part.tobytes()).decode("ascii"),
                            })
                elapsed = clock() - start
            finally:
                stop.set()
                sampler.join()
            if not samples:
                raise LabError("Das Modell hat kein Audio ausgegeben.")
            cpu_after = process.cpu_times()
            cpu_seconds = cpu_after.user + cpu_after.system - cpu_before.user - cpu_before.system
            duration = samples / rate
            send({
                "kind": "result",
                "source": "live",
                "first_audio_ms": first_ms,
                "synthesis_ms": ms(elapsed),
                "audio_s": round(duration, 2),
                "rtf": round(elapsed / duration, 3),
                "cpu_ms": ms(cpu_seconds),
                "rss_mib": round(process.memory_info().rss / mib, 1),
                "gpu_mib": round(torch.cuda.memory_allocated() / mib, 1) if is_cuda else None,
            })

    class SpeechHandler(Handler):
        def do_GET(self):
            if self.path == "/health":
                self.send_json({"status": "ok", "engine": args.engine})
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/synthesize":
                self.send_error(404)
                return
            try:
                body = self.read_json()
                text, mode = body.get("text"), body.get("mode")
                if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500:
                    raise LabError("Bitte 1 bis 500 Zeichen eingeben.")
                if mode not in ("batch", "stream") or (is_cuda and mode != "batch"):
                    raise LabError("Der Audiomodus ist für dieses Modell nicht verfügbar.")
            except LabError as error:
                self.send_json({"error": str(error)}, 400)
                return
            self.stream(lambda emit: synthesize(text.strip(), mode, emit))

    with ThreadingHTTPServer((args.host, args.port), SpeechHandler) as server:
        print(f"{args.engine} bereit · http://{args.host}:{args.port}/health", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("sopro", "omnivoice"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--voice", default="voice/reference.wav")
    parser.add_argument("--transcript", default="voice/reference.txt")
    parser.add_argument("--model", help="Hugging-Face-Modell-ID oder lokaler Snapshot")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--int8", action="store_true", help="Sopro-AR-Gewichte auf der CPU quantisieren")
    args = parser.parse_args()
    if not Path(args.voice).is_file():
        parser.error(f"Referenz-WAV fehlt: {args.voice}")
    if args.engine == "omnivoice" and not Path(args.transcript).is_file():
        parser.error(f"Transkription fehlt: {args.transcript}")
    run(args)
