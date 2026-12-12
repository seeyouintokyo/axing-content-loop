"""本地 Web 服务：REST API + SSE 实时状态流 + 静态前端与文章项目交付文件托管。"""

from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import queue
import subprocess
import urllib.parse
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import config as app_config
from .adapters import registry
from . import course as course_mod
from . import ip as ip_mod
from . import scripts as scripts_mod
from . import settings as settings_mod
from . import stages as stages_mod
from . import today as today_mod
from . import workspace
from .adapters.cli_runner import detect_cli_tools
from .handoff import build_handoff
from .channels import NotifyMessage, channels
from .config import (
    ADMIN_TOKEN,
    COVER_SCRIPT,
    DEFAULT_HOST,
    DEFAULT_PORT,
    WRITER_ENGINES,
    current_writer,
    engine_available,
    LAYOUT_CLI,
    MAITIAN_URL,
    MAX_TRIGGER_DEPTH,
    OUTPUTS_DIR,
    VIBE_RANDOM_DIR,
    VIDEO_SCRIPT_SKILL_FILE,
    WEB_DIR,
    WRITING_SKILL_FILE,
    XHS_FEISHU_URL,
    engine_label,
    has_cover_api_key,
    has_deepseek_key,
    has_unifuncs_key,
    resolve_script_engine,
)
from .pipeline import LoopDepthError, pipeline
from .scheduler import RadarScheduler
from .store import store

radar_scheduler = RadarScheduler(
    trigger_fn=lambda sources: pipeline.trigger_radar_collect(sources=sources, notify=True)
)


def _safe_resolve(base: Path, rel: str) -> Path | None:
    """防止目录穿越的安全路径解析。"""
    target = (base / rel).resolve()
    base_res = base.resolve()
    if target == base_res or base_res in target.parents:
        return target
    return None


AUTH_COOKIE = "cl_admin"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
PROTECTED_PREFIXES = ("/api/", "/outputs/")


def token_matches(candidate: str, expected: str = "") -> bool:
    """常量时间比较口令；未配置口令时恒为 True（本机模式）。"""
    expected = expected if expected else ADMIN_TOKEN
    if not expected:
        return True
    return bool(candidate) and hmac.compare_digest(candidate.encode(), expected.encode())


class ContentLoopHandler(BaseHTTPRequestHandler):
    """处理总控台 API、SSE 与静态文件请求。"""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"error": "文件不存在"}, status=404)
            return
        mime, _ = mimetypes.guess_type(str(path))
        if not mime:
            mime = "text/markdown; charset=utf-8" if path.suffix == ".md" else "application/octet-stream"
        elif mime.startswith("text/") or mime in ("application/javascript", "application/json"):
            mime = f"{mime}; charset=utf-8"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    # ---------- GET ----------

    def _authorized(self) -> bool:
        if not ADMIN_TOKEN:
            return True
        header = self.headers.get("X-Admin-Token", "")
        if header and token_matches(header):
            return True
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get(AUTH_COOKIE)
        return bool(morsel) and token_matches(morsel.value)

    def _reject_unauthorized(self) -> None:
        self._send_json({"error": "需要管理员口令：先访问 /login?token=你的口令"}, status=401)

    def _handle_login(self, query: str) -> None:
        token = (urllib.parse.parse_qs(query).get("token") or [""])[0]
        if not ADMIN_TOKEN or not token_matches(token):
            self._send_json({"error": "口令不正确"}, status=401)
            return
        self.send_response(302)
        self.send_header(
            "Set-Cookie",
            f"{AUTH_COOKIE}={ADMIN_TOKEN}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000",
        )
        self.send_header("Location", "/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/login":
            self._handle_login(parsed.query)
            return
        if path.startswith(PROTECTED_PREFIXES) and not self._authorized():
            self._reject_unauthorized()
            return

        if path == "/api/health":
            adapters = [
                {
                    "name": ad.name,
                    "stage": ad.stage,
                    "kind": ad.kind,
                    "label": ad.label,
                    "status": ad.is_available(),
                }
                for ad in registry.list_all()
            ]
            self._send_json(
                {
                    "ok": True,
                    "default_writer": current_writer(),
                    "script_engine": engine_label(resolve_script_engine()),
                    "engine_labels": {e: engine_label(e) for e in WRITER_ENGINES},
                    "engine_available": {e: engine_available(e) for e in WRITER_ENGINES},
                    "max_trigger_depth": MAX_TRIGGER_DEPTH,
                    "adapters": adapters,
                    "channels": [ch.status() for ch in channels.list_all()],
                    "scheduler": radar_scheduler.get_config(),
                    "cli": detect_cli_tools(),
                    "keys": {
                        "cover_api_key": has_cover_api_key(),
                        "unifuncs_api_key": has_unifuncs_key(),
                        "deepseek_api_key": has_deepseek_key(),
                    },
                    "maitian_url": MAITIAN_URL,
                    "xhs_feishu_url": XHS_FEISHU_URL,
                    "repos": {
                        "writing_skill": {
                            "path": str(WRITING_SKILL_FILE),
                            "exists": WRITING_SKILL_FILE.exists(),
                        },
                        "layout_cli": {
                            "path": str(LAYOUT_CLI),
                            "exists": LAYOUT_CLI.exists(),
                        },
                        "cover_script": {
                            "path": str(COVER_SCRIPT),
                            "exists": COVER_SCRIPT.exists(),
                        },
                        "vibe_random": {
                            "path": str(VIBE_RANDOM_DIR),
                            "exists": VIBE_RANDOM_DIR.exists(),
                        },
                        "video_script_skill": {
                            "path": str(VIDEO_SCRIPT_SKILL_FILE),
                            "exists": VIDEO_SCRIPT_SKILL_FILE.exists(),
                        },
                    },
                }
            )
            return

        if path == "/api/state":
            self._send_json({"radar": store.get_radar(), "runs": store.list_runs()})
            return

        if path == "/api/events":
            self._handle_sse()
            return

        if path.startswith("/api/runs/"):
            parts = path.strip("/").split("/")
            # /api/runs/<run_id>/events
            if len(parts) == 4 and parts[3] == "events":
                run_id = parts[2]
                self._send_json({"run_id": run_id, "events": store.list_events(run_id=run_id)})
                return
            # /api/runs/<run_id>/file/<rel_path...>
            if len(parts) >= 5 and parts[3] == "file":
                run_id = parts[2]
                rel_name = "/".join(parts[4:])
                run = store.get_run(run_id)
                if not run:
                    self._send_json({"error": "任务不存在"}, status=404)
                    return
                target = _safe_resolve(Path(run["output_dir"]), rel_name)
                if not target or not target.exists():
                    self._send_json({"error": "产物尚未生成"}, status=404)
                    return
                if target.suffix.lower() in (".md", ".txt", ".json"):
                    self._send_json(
                        {"name": target.name, "content": target.read_text(encoding="utf-8")}
                    )
                else:
                    self._send_file(target)
                return
            if len(parts) == 3:
                run = store.get_run(parts[2])
                if not run:
                    self._send_json({"error": "任务不存在"}, status=404)
                    return
                self._send_json(run)
                return

        if path == "/api/course":
            facts = course_mod.load_course_facts()
            self._send_json(
                {
                    "facts": {k: facts.get(k) for k in ("ok", "error", "path", "updated", "pending", "products")},
                    "kinds": course_mod.KINDS,
                    "stages": [{k: st[k] for k in ("id", "name", "intent", "task")} for st in stages_mod.list_stages()],
                    "platforms": course_mod.PLATFORMS,
                    "default_engine": resolve_script_engine(),
                    "jobs": course_mod.list_jobs(),
                }
            )
            return

        if path == "/api/course/file":
            rel = (urllib.parse.parse_qs(parsed.query).get("path") or [""])[0]
            try:
                target = course_mod.knowledge_path(rel)
            except ValueError as e:
                self._send_json({"error": str(e)}, status=403)
                return
            self._send_file(target)
            return

        if path == "/api/projects":
            self._send_json({"projects": workspace.all_status()})
            return

        if path.startswith("/api/projects/") and path.endswith("/doc"):
            project_id = path.split("/")[3]
            doc = (urllib.parse.parse_qs(parsed.query).get("path") or [""])[0]
            try:
                target = workspace.resolve_doc(project_id, doc)
            except (KeyError, ValueError) as e:
                self._send_json({"error": str(e)}, status=404)
                return
            if not target.is_file():
                self._send_json({"error": "不是文件"}, status=400)
                return
            self._send_json({"name": target.name, "content": target.read_text(encoding="utf-8")[:300000]})
            return

        if path == "/api/scripts":
            self._send_json({"scripts": scripts_mod.list_scripts(fresh=True)})
            return

        if path == "/api/scripts/text":
            rel = (urllib.parse.parse_qs(parsed.query).get("path") or [""])[0]
            try:
                target = scripts_mod.resolve_script(rel)
            except ValueError as e:
                self._send_json({"error": str(e)}, status=403)
                return
            self._send_json({"path": rel, "name": target.name, "content": target.read_text(encoding="utf-8")})
            return

        if path == "/api/settings":
            self._send_json({"settings": settings_mod.get_settings()})
            return

        if path == "/api/today":
            self._send_json(today_mod.build_today())
            return

        if path == "/api/ip":
            self._send_json(ip_mod.get_ip_board())
            return

        if path.startswith("/outputs/"):
            rel = path[len("/outputs/") :]
            target = _safe_resolve(OUTPUTS_DIR, rel)
            if not target:
                self._send_json({"error": "非法路径"}, status=403)
                return
            self._send_file(target)
            return

        rel_web = "index.html" if path in ("", "/") else path.lstrip("/")
        target = _safe_resolve(WEB_DIR, rel_web)
        if not target or not target.exists():
            self._send_json({"error": "Not Found"}, status=404)
            return
        self._send_file(target)

    # ---------- POST ----------

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if not self._authorized():
            self._reject_unauthorized()
            return
        try:
            body = self._read_json_body()
        except Exception as e:  # noqa: BLE001
            self._send_json({"error": f"JSON 解析失败：{e}"}, status=400)
            return

        try:
            if path == "/api/radar/collect":
                sources = body.get("sources") or ["hn", "github", "x"]
                pipeline.trigger_radar_collect(sources)
                self._send_json({"ok": True, "radar": store.get_radar()})
                return

            if path == "/api/radar/rank":
                writer = body.get("writer") or current_writer()
                count = int(body.get("count") or 6)
                pipeline.trigger_radar_rank(writer=writer, count=count)
                self._send_json({"ok": True, "radar": store.get_radar()})
                return

            if path == "/api/scheduler":
                cfg = radar_scheduler.update_config(
                    enabled=body.get("enabled"),
                    time_str=body.get("time"),
                    sources=body.get("sources"),
                )
                self._send_json({"ok": True, "scheduler": cfg})
                return

            if path == "/api/channels/test":
                results = channels.broadcast(
                    NotifyMessage(
                        event="test",
                        title="通知通道连通测试",
                        body="如果你看到这条消息，说明桌面/飞书拍板提醒已就绪。",
                        action_url=app_config.PUBLIC_URL,
                        level="ok",
                    ),
                    async_send=False,
                )
                self._send_json({"ok": True, "results": results})
                return

            if path == "/api/runs":
                topic = body.get("topic") or {}
                if not topic.get("title") and body.get("title"):
                    topic["title"] = body["title"]
                writer = body.get("writer") or current_writer()
                style_mode = body.get("style_mode") or "biscuit"
                run = pipeline.start_draft_run(topic=topic, writer=writer, style_mode=style_mode)
                self._send_json({"ok": True, "run": run}, status=201)
                return

            if path.startswith("/api/runs/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    run_id, action = parts[2], parts[3]
                    if action == "save-draft":
                        run = pipeline.save_draft_edit(run_id, str(body.get("content") or ""))
                        self._send_json({"ok": True, "run": run})
                        return
                    if action == "embed-images":
                        run = pipeline.embed_news_images(run_id)
                        self._send_json({"ok": True, "run": run})
                        return
                    if action == "reject":
                        run = pipeline.reject_and_redraft(
                            run_id,
                            feedback=str(body.get("feedback") or ""),
                            writer=body.get("writer"),
                            style_mode=body.get("style_mode"),
                        )
                        self._send_json({"ok": True, "run": run})
                        return
                    if action == "approve":
                        run = pipeline.approve_and_fanout(
                            run_id,
                            cover_lines_override=body.get("cover_lines"),
                        )
                        self._send_json({"ok": True, "run": run})
                        return
                    if action == "retry":
                        run = pipeline.retry_downstream(
                            run_id,
                            stage_name=str(body.get("task") or ""),
                            cover_lines_override=body.get("cover_lines"),
                        )
                        self._send_json({"ok": True, "run": run})
                        return

            if path == "/api/course/jobs":
                job = course_mod.start_job(
                    product_id=str(body.get("product_id") or ""),
                    kinds=list(body.get("kinds") or []),
                    engine=str(body.get("engine") or resolve_script_engine()),
                    platform=str(body.get("platform") or course_mod.PLATFORMS[0]),
                    notes=str(body.get("notes") or ""),
                    seconds=int(body.get("seconds") or 60),
                    effort="low" if body.get("effort") == "low" else "",
                    stage=str(body.get("stage") or ""),
                )
                self._send_json({"ok": True, "job": job})
                return

            if path.startswith("/api/course/products/"):
                course = course_mod.save_course(path.split("/")[4], dict(body.get("fields") or {}))
                self._send_json({"ok": True, "course": course})
                return

            if path == "/api/course/open":
                target = course_mod.knowledge_path(str(body.get("path") or ""))
                if not target.exists():
                    raise ValueError(f"文件不存在：{target.name}")
                subprocess.run(["open", str(target)], check=False, timeout=10)
                self._send_json({"ok": True})
                return

            if path.startswith("/api/course/jobs/") and path.endswith("/retry"):
                job = course_mod.retry_kind(path.split("/")[4], str(body.get("kind") or ""))
                self._send_json({"ok": True, "job": job})
                return

            if path == "/api/handoff":
                source = str(body.get("source") or "")
                target_id = str(body.get("id") or "")
                if source == "course":
                    script_dir = course_mod.get_job_dir(target_id)
                    job = json.loads((script_dir / "job.json").read_text(encoding="utf-8"))
                    prefix, title = "课程口播", f"{job['product']['name']} 课程口播"
                    short = job["product"]["name"]
                elif source == "run":
                    run = store.get_run(target_id)
                    if not run:
                        raise KeyError(f"任务不存在：{target_id}")
                    script_dir, prefix = Path(run["output_dir"]), "短视频脚本"
                    title = short = str(run.get("title") or "")
                else:
                    raise ValueError("source 只能是 course 或 run")
                res = build_handoff(
                    script_dir,
                    prefix=prefix,
                    title=title,
                    raw_video=str(body.get("raw_video") or ""),
                    materials_dir=str(body.get("materials_dir") or ""),
                    platform=str(body.get("platform") or "视频号/抖音"),
                    short_name=short,
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/projects/open":
                target = workspace.resolve_doc(str(body.get("id") or ""), str(body.get("doc") or ""))
                if not target.exists():
                    raise ValueError(f"不存在：{target}")
                subprocess.run(["open", str(target)], check=False, timeout=10)
                self._send_json({"ok": True})
                return

            if path == "/api/scripts/open":
                target = scripts_mod.resolve_script(str(body.get("path") or ""))
                subprocess.run(["open", str(target)], check=False, timeout=10)
                self._send_json({"ok": True})
                return

            if path == "/api/scripts/delete":
                moved = scripts_mod.trash_script(str(body.get("path") or ""))
                self._send_json({"ok": True, "moved": moved})
                return

            if path == "/api/scripts/cleanup":
                res = scripts_mod.cleanup_topic(str(body.get("topic") or ""), dry_run=bool(body.get("dry_run", True)))
                self._send_json({"ok": True, **res})
                return

            if path == "/api/scripts/convert":
                res = scripts_mod.convert_to_teleprompter(
                    str(body.get("path") or ""),
                    engine=str(body.get("engine") or resolve_script_engine()),
                    seconds=int(body.get("seconds") or 60),
                    title=str(body.get("title") or ""),
                    focus=str(body.get("focus") or ""),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/settings":
                changed = settings_mod.save_settings(dict(body.get("values") or {}))
                self._send_json({"ok": True, "changed": changed, "settings": settings_mod.get_settings()})
                return

            if path == "/api/today/done":
                today_mod.mark_done(str(body.get("id") or ""), bool(body.get("done", True)))
                self._send_json({"ok": True})
                return

            if path == "/api/today/open":
                source = str(body.get("source") or "")
                allowed = {i["source"] for i in today_mod.build_today()["items"]}
                if source not in allowed:
                    raise ValueError("只能打开待办列出的来源文件")
                from .config import CODE_ROOT

                subprocess.run(["open", str(CODE_ROOT / source)], check=False, timeout=10)
                self._send_json({"ok": True})
                return

            if path == "/api/ip/month":
                row = ip_mod.save_month(
                    str(body.get("month") or ""), dict(body.get("values") or {}), str(body.get("note") or "")
                )
                self._send_json({"ok": True, "row": row})
                return

            if path == "/api/ip/journal":
                self._send_json({"ok": True, "entry": ip_mod.add_journal(str(body.get("text") or ""))})
                return

            if path == "/api/ip/reflect":
                entry = ip_mod.reflect(engine=resolve_script_engine())
                self._send_json({"ok": True, "entry": entry})
                return

            self._send_json({"error": f"未知接口：{path}"}, status=404)
        except KeyError as e:
            self._send_json({"error": str(e)}, status=404)
        except LoopDepthError as e:
            self._send_json({"error": str(e)}, status=429)
        except (ValueError, RuntimeError) as e:
            self._send_json({"error": str(e)}, status=400)
        except Exception as e:  # noqa: BLE001
            self._send_json({"error": f"服务端异常：{e}"}, status=500)

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        q = store.bus.subscribe()
        try:
            init_payload = json.dumps(
                {"radar": store.get_radar(), "runs": store.list_runs()},
                ensure_ascii=False,
            )
            self.wfile.write(f"event: init\ndata: {init_payload}\n\n".encode("utf-8"))
            self.wfile.flush()

            while True:
                try:
                    msg = q.get(timeout=20)
                    payload = json.dumps(msg["data"], ensure_ascii=False)
                    frame = f"event: {msg['event']}\ndata: {payload}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            store.bus.unsubscribe(q)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """允许快速复用端口的多线程 HTTP 服务。"""

    allow_reuse_address = True


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """启动本地内容总控台服务；启动时自动发现适配器、通道并续跑未完成的 Run。"""
    if host not in LOOPBACK_HOSTS and not ADMIN_TOKEN:
        raise SystemExit(
            f"监听 {host} 会把总控台暴露到本机以外，请先设置 CONTENT_LOOP_ADMIN_TOKEN 再启动"
        )
    registry.discover()
    channels.discover()
    adapter_names = [ad.name for ad in registry.list_all()]
    channel_names = [f"{c.name}({'开' if c.is_configured() else '未配'})" for c in channels.list_all()]
    resumed = pipeline.resume_incomplete_runs()

    server: ReusableThreadingHTTPServer | None = None
    bound_port = port
    for candidate in range(port, port + 20):
        try:
            server = ReusableThreadingHTTPServer((host, candidate), ContentLoopHandler)
            bound_port = candidate
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError(f"端口 {port}~{port + 19} 均被占用，请用 CONTENT_LOOP_PORT 指定其他端口")

    if not app_config.PUBLIC_URL:
        app_config.PUBLIC_URL = f"http://{host}:{bound_port}"
    radar_scheduler.start()
    for ch in channels.list_all():
        starter = getattr(ch, "start_listener", None)
        if callable(starter) and starter():
            print(f"已开启 {ch.label} 长连接，等飞书里的点击", flush=True)

    print(f"已注册适配器：{', '.join(adapter_names)}", flush=True)
    print(f"已注册通知通道：{', '.join(channel_names)}", flush=True)
    if resumed:
        print(f"重启恢复续跑任务：{', '.join(resumed)}", flush=True)
    print(f"阿星内容总控台已启动：http://{host}:{bound_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭总控台服务...", flush=True)
    finally:
        radar_scheduler.stop()
        server.server_close()


def main() -> None:
    ap = argparse.ArgumentParser(description="阿星本地内容总控台")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
