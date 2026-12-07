"""Load and store self-describing measurement packages below runs/."""

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from runtime import LabError


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def safe_id(value):
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("-") or "run"


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class RunStore:
    def __init__(self, root, preview_root=None):
        self.root = Path(root)
        self.preview_root = Path(preview_root) if preview_root else None

    def _candidates(self, root):
        if not root or not root.is_dir():
            return []
        values = []
        for folder in root.iterdir():
            manifest = read_json(folder / "manifest.json")
            if isinstance(manifest, dict):
                values.append((manifest.get("created_at", ""), folder, manifest))
        return sorted(values, key=lambda item: (item[0], item[1].name), reverse=True)

    def latest(self, kind=None, preview=False):
        root = self.preview_root if preview else self.root
        for _created, folder, manifest in self._candidates(root):
            if kind and manifest.get("kind") != kind:
                continue
            try:
                return self.load(folder)
            except (OSError, ValueError, LabError):
                continue
        return None

    def latest_measurement(self, task_id=None, *, matches=None):
        if not task_id and matches is None:
            return self.latest(kind="measurement")
        for _created, folder, manifest in self._candidates(self.root):
            if manifest.get("kind") != "measurement":
                continue
            tasks = manifest.get("tasks") if isinstance(manifest.get("tasks"), list) else []
            if task_id and not any(str(task.get("id")) == str(task_id) for task in tasks if isinstance(task, dict)):
                continue
            try:
                run = self.load(folder)
            except (OSError, ValueError, LabError):
                continue
            if matches is None or matches(run):
                return run
        return None

    def latest_preview(self):
        return self.latest(kind="preview", preview=True)

    def load(self, folder):
        folder = Path(folder)
        manifest = read_json(folder / "manifest.json")
        if not isinstance(manifest, dict):
            raise LabError("Messpaket ohne lesbares Manifest.")
        files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
        results = read_json(folder / files.get("results", "results.json"), {})
        series = read_json(folder / files.get("series", "series.json"), {})
        logs_path = folder / files.get("logs", "logs.txt")
        try:
            logs = logs_path.read_text(encoding="utf-8", errors="replace")[-20000:]
        except OSError:
            logs = ""
        if not isinstance(results, dict):
            results = {}
        if not isinstance(series, dict):
            series = {}
        return {
            "id": manifest.get("run_id") or folder.name,
            "kind": manifest.get("kind", "measurement"),
            "origin": manifest.get("origin", "imported"),
            "title": manifest.get("title", folder.name),
            "created_at": manifest.get("created_at"),
            "reference_eligible": bool(manifest.get("reference_eligible", False)),
            "source": manifest.get("source") if isinstance(manifest.get("source"), dict) else {},
            "instrumentation": manifest.get("instrumentation") if isinstance(manifest.get("instrumentation"), dict) else {},
            "tasks": manifest.get("tasks", []),
            "variants": manifest.get("variants", []),
            "placements": manifest.get("placements", []),
            "results": results,
            "series": series,
            "logs": logs,
        }

    def save(self, manifest, results, series=None, logs=""):
        folder = self.root
        folder.mkdir(parents=True, exist_ok=True)
        run_id = manifest.get("run_id") or now_iso().replace(":", "").replace("+", "-")
        target = folder / safe_id(run_id)
        suffix = 1
        while target.exists():
            suffix += 1
            target = folder / f"{safe_id(run_id)}-{suffix}"
        target.mkdir(parents=True)
        manifest = {
            **manifest,
            "run_id": target.name,
            "files": {"results": "results.json", "series": "series.json", "logs": "logs.txt"},
        }
        write_json(target / "manifest.json", manifest)
        write_json(target / "results.json", results)
        if series is not None:
            write_json(target / "series.json", series)
        (target / "logs.txt").write_text(logs, encoding="utf-8")
        return self.load(target)

    def summary(self, run):
        if not run:
            return None
        return {
            "id": run["id"],
            "kind": run["kind"],
            "origin": run["origin"],
            "title": run["title"],
            "created_at": run["created_at"],
            "reference_eligible": run["reference_eligible"],
        }
