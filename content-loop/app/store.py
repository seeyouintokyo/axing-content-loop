"""追加式事件日志（JSONL）与纯函数状态投影。

设计原则（对齐 agent-autoloop）：
1. 每次状态变更都追加一条不可变事件到 .state/events.jsonl。
2. 所有 Run 和雷达状态都通过 replay_events() 从事件日志推导出投影，重启后无损还原。
3. 挂起等待拍板时不占任何进程/线程，状态保存在事件流中，收到决策事件后无缝继续。
"""

from __future__ import annotations

import json
import queue
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ASSETS_SUBDIR, OUTPUTS_DIR, STATE_DIR, ensure_dirs

EVENTS_FILE = STATE_DIR / "events.jsonl"
RADAR_SNAPSHOT_FILE = STATE_DIR / "radar_cache.json"


def now_iso() -> str:
    """返回本地时间字符串。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def slugify_zh(text: str, max_len: int = 24) -> str:
    """生成干净的中文目录名片段。"""
    cleaned = re.sub(r"[^\w\u4e00-\u9fa5\-]+", "", text).strip("-_")
    return cleaned[:max_len] or "未命名选题"


def default_stages(downstream_stages: list[str] | None = None) -> dict[str, str]:
    """流水线状态灯初始状态，动态兼容新增的下游适配器。"""
    stages = {
        "radar": "done",
        "draft": "idle",
        "review": "idle",
        "layout": "idle",
        "cover": "idle",
        "script": "idle",
        "deliver": "idle",
    }
    for name in downstream_stages or []:
        stages.setdefault(name, "idle")
    return stages


def scan_project_files(output_dir: Path) -> list[dict[str, Any]]:
    """扫描文章项目根目录与 _资源/ 目录下的真实交付文件。"""
    if not output_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for p in sorted(output_dir.iterdir(), key=lambda x: x.name):
        if p.is_file() and not p.name.startswith("."):
            items.append(
                {
                    "name": p.name,
                    "rel_path": p.name,
                    "scope": "root",
                    "size": p.stat().st_size,
                }
            )
    assets_dir = output_dir / ASSETS_SUBDIR
    if assets_dir.exists() and assets_dir.is_dir():
        for p in sorted(assets_dir.iterdir(), key=lambda x: x.name):
            if p.is_file() and not p.name.startswith("."):
                items.append(
                    {
                        "name": p.name,
                        "rel_path": f"{ASSETS_SUBDIR}/{p.name}",
                        "scope": "asset",
                        "size": p.stat().st_size,
                    }
                )
    return items


def apply_event(runs: dict[str, dict[str, Any]], event: dict[str, Any]) -> None:
    """纯函数：将单条事件归约到 runs 状态投影上。"""
    etype = event.get("type", "")
    run_id = event.get("run_id") or ""
    ts = event.get("ts") or ""
    depth = int(event.get("depth") or 0)
    p = event.get("payload") or {}

    if etype == "run.created":
        runs[run_id] = {
            "id": run_id,
            "title": p.get("title", ""),
            "topic": p.get("topic") or {},
            "writer": p.get("writer", "codex"),
            "style_mode": p.get("style_mode", "biscuit"),
            "output_dir": p.get("output_dir", ""),
            "created_at": ts,
            "updated_at": ts,
            "status": "queued",
            "depth": depth,
            "stages": default_stages(p.get("downstream_stages")),
            "cover_lines": p.get("cover_lines")
            or {"line1": "", "line2": "", "line3": "", "brand": "阿星"},
            "cover_mode": None,
            "artifacts": {},
            "logs": [],
            "errors": {},
            "durations": {},
            "pending_downstream": [],
            "last_feedback": "",
            "auto_resumes": 0,
            "event_count": 1,
        }
        return

    run = runs.get(run_id)
    if not run:
        return

    run["updated_at"] = ts
    run["depth"] = max(run.get("depth", 0), depth)
    run["event_count"] = run.get("event_count", 0) + 1

    if etype == "log.appended":
        run["logs"].append(
            {
                "ts": ts,
                "step": p.get("step", "system"),
                "level": p.get("level", "info"),
                "message": p.get("message", ""),
                "depth": depth,
            }
        )
        run["logs"] = run["logs"][-200:]
        return

    if etype == "stage.started":
        stage = p["stage"]
        run["stages"][stage] = "running"
        run["errors"].pop(stage, None)
        if stage == "draft":
            run["status"] = "drafting"
            run["stages"]["review"] = "idle"
        elif stage in ("deliver",):
            run["status"] = "publishing"
        elif stage != "radar":
            run["status"] = "publishing"
        return

    if etype == "stage.succeeded":
        stage = p["stage"]
        state_val = p.get("state", "done")
        run["stages"][stage] = state_val
        run["errors"].pop(stage, None)
        if p.get("title"):
            run["title"] = p["title"]
        if p.get("cover_lines"):
            run["cover_lines"] = p["cover_lines"]
        if p.get("cover_mode"):
            run["cover_mode"] = p["cover_mode"]
        if p.get("artifacts"):
            run["artifacts"].update(p["artifacts"])
        if p.get("duration_sec") is not None:
            run.setdefault("durations", {})[stage] = p["duration_sec"]
        if stage in run.get("pending_downstream", []):
            run["pending_downstream"] = [x for x in run["pending_downstream"] if x != stage]
        if stage == "deliver":
            has_err = any(
                v == "error"
                for k, v in run["stages"].items()
                if k not in ("radar", "draft", "review", "deliver")
            )
            run["status"] = "completed_with_warnings" if has_err else "completed"
        return

    if etype == "stage.failed":
        stage = p["stage"]
        run["stages"][stage] = "error"
        run["errors"][stage] = p.get("error", "未知错误")
        if stage in run.get("pending_downstream", []):
            run["pending_downstream"] = [x for x in run["pending_downstream"] if x != stage]
        if stage == "draft":
            run["status"] = "error"
        return

    if etype == "review.requested":
        run["stages"]["review"] = "waiting"
        run["status"] = "waiting_approval"
        return

    if etype == "draft.edited":
        if p.get("artifacts"):
            run["artifacts"].update(p["artifacts"])
        return

    if etype == "review.rejected":
        run["stages"]["review"] = "rejected"
        run["last_feedback"] = p.get("feedback", "")
        if p.get("writer"):
            run["writer"] = p["writer"]
        if p.get("style_mode"):
            run["style_mode"] = p["style_mode"]
        run["status"] = "drafting"
        return

    if etype == "review.approved":
        run["stages"]["review"] = "approved"
        run["status"] = "publishing"
        if p.get("cover_lines"):
            merged = dict(run.get("cover_lines") or {})
            for k, v in p["cover_lines"].items():
                if v:
                    merged[k] = v
            run["cover_lines"] = merged
        run["pending_downstream"] = list(p.get("downstream_stages") or [])
        return

    if etype == "downstream.retried":
        stage = p["stage"]
        run["status"] = "publishing"
        if p.get("cover_lines"):
            merged = dict(run.get("cover_lines") or {})
            for k, v in p["cover_lines"].items():
                if v:
                    merged[k] = v
            run["cover_lines"] = merged
        pending = list(run.get("pending_downstream") or [])
        if stage not in pending:
            pending.append(stage)
        run["pending_downstream"] = pending
        return

    if etype == "run.resumed":
        run["auto_resumes"] = int(run.get("auto_resumes") or 0) + 1
        return

    if etype == "loop.guard_triggered":
        stage = p.get("stage", "system")
        msg = p.get("message", "触发层数超过上限，已中止")
        run["errors"][stage] = msg
        run["status"] = "loop_guarded"
        run["logs"].append(
            {
                "ts": ts,
                "step": "guard",
                "level": "error",
                "message": msg,
                "depth": depth,
            }
        )


def replay_events(events_file: Path) -> tuple[dict[str, dict[str, Any]], int]:
    """从追加式事件日志重放还原所有 Run 状态和当前最大序号。"""
    runs: dict[str, dict[str, Any]] = {}
    last_seq = 0
    if not events_file.exists():
        return runs, last_seq
    for raw in events_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        last_seq = max(last_seq, int(ev.get("seq") or 0))
        apply_event(runs, ev)
    # 刷新每个 Run 当前磁盘上真实存在的文件列表
    for run in runs.values():
        out_dir = Path(run["output_dir"])
        if out_dir.exists():
            run["artifacts"]["files"] = scan_project_files(out_dir)
    return runs, last_seq


class EventBus:
    """进程内 SSE 广播器。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[queue.Queue[dict[str, Any]]] = []

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def publish(self, event: str, data: dict[str, Any]) -> None:
        msg = {"event": event, "data": data, "ts": now_iso()}
        with self._lock:
            dead: list[queue.Queue[dict[str, Any]]] = []
            for q in self._subscribers:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.remove(q)


class EventSourcedStore:
    """事件溯源状态仓库：写事件日志，读内存投影，支持任意时刻重启恢复。"""

    def __init__(self, events_file: Path = EVENTS_FILE, radar_file: Path = RADAR_SNAPSHOT_FILE) -> None:
        ensure_dirs()
        self._lock = threading.RLock()
        self.events_file = events_file
        self.radar_file = radar_file
        self.bus = EventBus()
        self._runs, self._seq = replay_events(self.events_file)
        self._radar: dict[str, Any] = self._load_radar()

    def _load_radar(self) -> dict[str, Any]:
        default = {
            "updated_at": None,
            "status": "idle",
            "source_status": {},
            "signals": [],
            "topics": [],
            "error": None,
        }
        if not self.radar_file.exists():
            return default
        try:
            data = json.loads(self.radar_file.read_text(encoding="utf-8"))
            # 重启后若上次停在 running/ranking，复位为 idle 防止假卡死
            if data.get("status") in ("running", "ranking"):
                data["status"] = "idle"
            return data
        except Exception:
            return default

    # ---------- 事件追加 ----------

    def append_event(
        self,
        run_id: str,
        etype: str,
        payload: dict[str, Any] | None = None,
        depth: int = 0,
    ) -> dict[str, Any]:
        """原子追加一条事件到 events.jsonl，并同步更新内存投影与推送 SSE。"""
        with self._lock:
            self._seq += 1
            ev = {
                "seq": self._seq,
                "ts": now_iso(),
                "run_id": run_id,
                "type": etype,
                "depth": depth,
                "payload": payload or {},
            }
            self.events_file.parent.mkdir(parents=True, exist_ok=True)
            with self.events_file.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(ev, ensure_ascii=False) + "\n")
                fp.flush()
            apply_event(self._runs, ev)
            run_snap = json.loads(json.dumps(self._runs[run_id])) if run_id in self._runs else None

        if run_snap is not None:
            if etype == "log.appended":
                entry = run_snap["logs"][-1] if run_snap["logs"] else {}
                self.bus.publish(
                    "run_log",
                    {"run_id": run_id, "entry": entry, "stages": run_snap["stages"]},
                )
            else:
                self.bus.publish("run_updated", run_snap)
        return ev

    def reload_from_log(self) -> None:
        """从磁盘 events.jsonl 重新推演全部状态（用于测试或重启恢复）。"""
        with self._lock:
            self._runs, self._seq = replay_events(self.events_file)

    # ---------- 便捷查询 ----------

    def get_radar(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._radar))

    def update_radar(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            self._radar.update(kwargs)
            self._radar["updated_at"] = now_iso()
            tmp = self.radar_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._radar, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.radar_file)
            snap = json.loads(json.dumps(self._radar))
        self.bus.publish("radar_updated", snap)
        return snap

    def list_runs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [json.loads(json.dumps(r)) for r in self._runs.values()]
        items.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return items

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._runs.get(run_id)
            return json.loads(json.dumps(item)) if item else None

    def list_events(self, run_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """读取原始事件流，便于追溯来龙去脉。"""
        if not self.events_file.exists():
            return []
        out: list[dict[str, Any]] = []
        for raw in self.events_file.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                ev = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if run_id and ev.get("run_id") != run_id:
                continue
            out.append(ev)
        return out[-limit:]

    def create_run_dir(self, title: str) -> tuple[str, Path]:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = f"{stamp}_{slugify_zh(title)}"
        out_dir = OUTPUTS_DIR / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / ASSETS_SUBDIR).mkdir(parents=True, exist_ok=True)
        return slug, out_dir

    def append_log(
        self,
        run_id: str,
        step: str,
        message: str,
        level: str = "info",
        depth: int = 0,
    ) -> None:
        self.append_event(
            run_id,
            "log.appended",
            {"step": step, "level": level, "message": message},
            depth=depth,
        )


store = EventSourcedStore()
