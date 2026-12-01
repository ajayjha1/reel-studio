"""Projects: per-edit folder with state, versioned timelines and full editing history.

Projects/<id>/project.json      state + history
Projects/<id>/timeline_vN.json  every version of the edit
Output/drafts/<id>_vN.mp4       draft renders (preview quality)
Output/final/<name>_<id>.mp4    only written after explicit approval
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

from core.config import path, resolve

_lock = threading.RLock()

STATUSES = ("new", "analyzing", "planning", "rendering", "awaiting_approval", "approved",
            "exporting", "exported", "rejected", "error")


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


class Project:
    def __init__(self, data: dict):
        self.data = data

    # ---------------------------------------------------------- persistence
    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def dir(self) -> Path:
        return path("projects") / self.id

    @classmethod
    def create(cls, name: str, sources: list[str], style: str, duration: float | None, aspect: str,
               music: str | None, brief: str = "", title: str | None = None, use_ai: bool = True) -> "Project":
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "reel"
        pid = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{uuid.uuid4().hex[:4]}"
        p = cls({
            "id": pid, "name": name, "created": _now(), "style": style, "duration": duration, "aspect": aspect,
            "music": music, "brief": brief, "title": title, "use_ai": use_ai, "sources": sources,
            "overrides": {}, "seed": 7, "status": "new", "progress": {"value": 0.0, "message": ""},
            "error": None, "versions": [], "current_version": None, "approved_version": None, "final": None,
            "history": [],
        })
        p.dir.mkdir(parents=True, exist_ok=True)
        p.log("created", f"style={style} sources={len(sources)} duration={duration} aspect={aspect}")
        return p

    @classmethod
    def load(cls, pid: str) -> "Project":
        f = path("projects") / pid / "project.json"
        if not f.exists():
            raise FileNotFoundError(f"Project {pid} not found")
        return cls(json.loads(f.read_text(encoding="utf-8")))

    @classmethod
    def all(cls) -> list["Project"]:
        out = []
        for f in sorted(path("projects").glob("*/project.json"), reverse=True):
            try:
                out.append(cls(json.loads(f.read_text(encoding="utf-8"))))
            except json.JSONDecodeError:
                continue
        return out

    def reload(self) -> "Project":
        self.data = Project.load(self.id).data
        return self

    def save(self) -> None:
        with _lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / "project.json.tmp"
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.dir / "project.json")  # atomic: readers never see a half-written file

    # ---------------------------------------------------------- state helpers
    def log(self, event: str, detail: str = "") -> None:
        self.data["history"].append({"time": _now(), "event": event, "detail": detail})
        self.save()

    def set_status(self, status: str, message: str = "", progress: float | None = None) -> None:
        assert status in STATUSES, status
        self.data["status"] = status
        self.data["progress"] = {"value": progress if progress is not None else self.data["progress"]["value"],
                                 "message": message}
        if status != "error":
            self.data["error"] = None
        self.save()

    def progress(self, value: float, message: str) -> None:
        self.data["progress"] = {"value": round(value, 3), "message": message}
        self.save()

    def add_version(self, tl: dict, origin: str, instruction: str = "", note: str = "") -> dict:
        v = len(self.data["versions"]) + 1
        tl = {**tl, "project": self.id, "project_version": v}
        f = self.dir / f"timeline_v{v}.json"
        f.write_text(json.dumps(tl, indent=1, ensure_ascii=False), encoding="utf-8")
        entry = {"v": v, "timeline": f.name, "draft": None, "created": _now(), "origin": origin,
                 "instruction": instruction, "note": note, "qc": None}
        self.data["versions"].append(entry)
        self.data["current_version"] = v
        self.data["approved_version"] = None  # any new version needs fresh approval
        self.log("version", f"v{v} from {origin}" + (f": {instruction}" if instruction else "") +
                 (f" — {note}" if note else ""))
        return entry

    def version(self, v: int | None = None) -> dict:
        v = v or self.data["current_version"]
        if not v:
            raise ValueError("Project has no versions yet")
        return self.data["versions"][v - 1]

    def timeline(self, v: int | None = None) -> dict:
        return json.loads((self.dir / self.version(v)["timeline"]).read_text(encoding="utf-8"))

    def draft_path(self, v: int | None = None) -> Path | None:
        d = self.version(v).get("draft")
        return resolve(d) if d else None

    def final_path(self) -> Path:
        return path("final") / f"{self.id}.mp4"
