"""事件驱动流水线内核：
- 追加写事件日志，所有状态从事件流推演
- 挂起等拍板不占任何进程/线程，点通过后按原 run_id 继续
- 通过 AdapterRegistry 自动发现适配器，新增能力只加文件不改本模块
- 每次任务/事件互相触发都检查 depth <= MAX_TRIGGER_DEPTH，防死循环
- 启动时自动检查未完成 Run 并断点续跑
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from . import config as app_config
from .adapters import AdapterContext, BaseAdapter, registry
from .adapters.media import ensure_images_embedded_in_markdown
from .adapters.radar import RadarAdapter
from .channels import NotifyMessage, channels
from .config import ASSETS_SUBDIR, MAX_AUTO_RESUMES, MAX_TRIGGER_DEPTH
from .delivery import build_delivery_manifest
from .store import EventSourcedStore, scan_project_files
from .store import store as default_store


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def attach_images(topic: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """作者自带的截图：拷进任务的 _资源/，写成相对路径交给写作环节嵌入。

    topic["attachments"] 可以是路径字符串，或 {"path": ..., "caption": ...}。
    """
    raw = topic.get("attachments") or []
    if not raw:
        return topic
    import shutil

    assets = out_dir / ASSETS_SUBDIR
    assets.mkdir(parents=True, exist_ok=True)
    done = []
    for item in raw:
        src = Path(item["path"] if isinstance(item, dict) else item).expanduser()
        if not src.is_file() or src.suffix.lower() not in IMAGE_EXTS:
            continue
        dest = assets / src.name
        shutil.copy2(src, dest)
        caption = (item.get("caption") if isinstance(item, dict) else "") or src.stem
        done.append({"rel_path": f"{ASSETS_SUBDIR}/{dest.name}", "caption": caption})
    return {**topic, "attachments": done}


class LoopDepthError(RuntimeError):
    """任务互相触发层数超过上限，触发防死循环熔断。"""


class ContentPipeline:
    """事件驱动、可重启续跑的内容流水线调度器。"""

    def __init__(self, state_store: EventSourcedStore = default_store) -> None:
        self.store = state_store
        self._active_lock = threading.Lock()
        self._active_keys: set[tuple[str, str]] = set()

    def _notify(
        self,
        event: str,
        title: str,
        body: str,
        run_id: str = "",
        level: str = "info",
    ) -> None:
        """通过已配置的通道插件（桌面通知 / 飞书 / Webhook）安静提醒。"""
        channels.broadcast(
            NotifyMessage(
                event=event,
                title=title,
                body=body,
                run_id=run_id,
                action_url=app_config.PUBLIC_URL,
                level=level,
            ),
            async_send=True,
        )

    def _guard_depth(self, run_id: str, stage: str, depth: int) -> None:
        """强制校验任务触发深度，超过 MAX_TRIGGER_DEPTH 立即熔断并记入事件流。"""
        if depth > MAX_TRIGGER_DEPTH:
            msg = f"防死循环熔断：阶段 {stage} 触发层数 {depth} 超过上限 {MAX_TRIGGER_DEPTH}"
            self.store.append_event(
                run_id,
                "loop.guard_triggered",
                {"stage": stage, "depth": depth, "limit": MAX_TRIGGER_DEPTH, "message": msg},
                depth=depth,
            )
            self._notify("run_error", "触发防死循环熔断", msg, run_id=run_id, level="error")
            raise LoopDepthError(msg)

    def _acquire_slot(self, run_id: str, stage: str) -> bool:
        with self._active_lock:
            key = (run_id, stage)
            if key in self._active_keys:
                return False
            self._active_keys.add(key)
            return True

    def _release_slot(self, run_id: str, stage: str) -> None:
        with self._active_lock:
            self._active_keys.discard((run_id, stage))

    # ---------- 选题雷达 ----------

    def trigger_radar_collect(self, sources: list[str] | None = None, notify: bool = False) -> None:
        self.store.update_radar(status="running", error=None)

        def _worker() -> None:
            try:
                adapter = registry.get("radar")
                assert isinstance(adapter, RadarAdapter)
                signals, status_map = adapter.collect(sources)
                self.store.update_radar(
                    status="done",
                    signals=signals,
                    source_status=status_map,
                    error=None,
                )
                if notify:
                    self._notify(
                        "radar_ready",
                        "今日选题雷达已更新",
                        f"已抓回 {len(signals)} 条公开信号，打开总控台即可挑题开写。",
                        level="info",
                    )
            except Exception as e:  # noqa: BLE001
                self.store.update_radar(status="error", error=str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def trigger_radar_rank(self, writer: str = "codex", count: int = 6) -> None:
        radar = self.store.get_radar()
        signals = radar.get("signals") or []
        if not signals:
            raise ValueError("请先抓取选题信号，再提炼选题卡")
        self.store.update_radar(status="ranking", error=None)

        def _worker() -> None:
            try:
                adapter = registry.get("radar")
                assert isinstance(adapter, RadarAdapter)
                topics = adapter.rank_topics(signals=signals, writer=writer, count=count)
                self.store.update_radar(
                    status="done", topics=topics, error=None, topics_engine=app_config.engine_label(writer)
                )
            except Exception as e:  # noqa: BLE001
                self.store.update_radar(status="error", error=f"用 {app_config.engine_label(writer)} 提炼失败：{e}")

        threading.Thread(target=_worker, daemon=True).start()

    # ---------- 挑题起稿（第 1 轮，完成后退出线程、零进程挂起） ----------

    def start_draft_run(
        self,
        topic: dict[str, Any],
        writer: str = "codex",
        style_mode: str = "biscuit",
    ) -> dict[str, Any]:
        title = str(topic.get("title") or "").strip()
        if not title:
            raise ValueError("选题标题不能为空")

        run_id, out_dir = self.store.create_run_dir(title)
        topic = attach_images(topic, out_dir)
        downstream_stages = [ad.stage for ad in registry.list_by_kind("downstream")]
        self.store.append_event(
            run_id,
            "run.created",
            {
                "title": title,
                "topic": topic,
                "writer": writer,
                "style_mode": style_mode,
                "output_dir": str(out_dir),
                "downstream_stages": downstream_stages,
            },
            depth=0,
        )
        self._dispatch_draft(run_id, feedback="", depth=1)
        return self.store.get_run(run_id) or {}

    def _dispatch_draft(self, run_id: str, feedback: str = "", depth: int = 1) -> None:
        self._guard_depth(run_id, "draft", depth)
        if not self._acquire_slot(run_id, "draft"):
            return

        self.store.append_event(run_id, "stage.started", {"stage": "draft"}, depth=depth)
        run = self.store.get_run(run_id)
        assert run is not None
        self.store.append_log(
            run_id,
            "draft",
            f"启动初稿轮（depth={depth}）：引擎={run['writer']}，文风={run['style_mode']}"
            + ("，含打回修改意见" if feedback else ""),
            depth=depth,
        )

        def _worker() -> None:
            t0 = time.monotonic()
            try:
                cur = self.store.get_run(run_id)
                assert cur is not None
                out_dir = Path(cur["output_dir"])
                adapter = registry.by_stage("draft")
                ctx = AdapterContext(
                    run=cur,
                    output_dir=out_dir,
                    assets_dir=out_dir / ASSETS_SUBDIR,
                    options={"feedback": feedback},
                )
                res = adapter.run(ctx)
                duration = round(time.monotonic() - t0, 1)
                artifacts = dict(res.get("artifacts") or {})
                artifacts["files"] = scan_project_files(out_dir)

                self.store.append_event(
                    run_id,
                    "stage.succeeded",
                    {
                        "stage": "draft",
                        "state": res.get("state", "done"),
                        "title": res.get("title"),
                        "artifacts": artifacts,
                        "duration_sec": duration,
                    },
                    depth=depth,
                )
                # 发出挂起拍板事件后，工作线程立即退出，等待期间零进程占用
                self.store.append_event(run_id, "review.requested", {}, depth=depth)
                self.store.append_log(
                    run_id,
                    "draft",
                    f"{res.get('log', '初稿完成')}（耗时 {duration}s）线程已退出，挂起等待拍板。",
                    depth=depth,
                )
                self._notify(
                    "review_waiting",
                    "初稿已写完，等你拍板",
                    f"《{res.get('title') or cur['title']}》初稿已完成（耗时 {duration}s），已挂起等待通过。",
                    run_id=run_id,
                    level="warn",
                )
            except Exception as e:  # noqa: BLE001
                self.store.append_event(
                    run_id, "stage.failed", {"stage": "draft", "error": str(e)}, depth=depth
                )
                self.store.append_log(run_id, "draft", f"初稿失败：{e}", level="error", depth=depth)
                self._notify("run_error", "初稿生成失败", str(e)[:160], run_id=run_id, level="error")
            finally:
                self._release_slot(run_id, "draft")

        threading.Thread(target=_worker, daemon=True).start()

    # ---------- 人工拍板门（在线微调 / 打回重写 / 点通过继续） ----------

    def save_draft_edit(self, run_id: str, content: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(f"任务不存在：{run_id}")
        out_dir = Path(run["output_dir"])
        draft_path = out_dir / "文章母稿.md"
        draft_path.write_text(content, encoding="utf-8")
        self.store.append_event(
            run_id,
            "draft.edited",
            {"artifacts": {"draft_file": draft_path.name, "files": scan_project_files(out_dir)}},
            depth=run.get("depth", 0),
        )
        self.store.append_log(run_id, "review", f"已保存初稿修改（{len(content)} 字）")
        return self.store.get_run(run_id) or run

    def embed_news_images(self, run_id: str) -> dict[str, Any]:
        """为已有初稿的任务补抓来源新闻图、嵌入文章母稿，并在已排版时自动刷新排版 HTML。"""
        import re

        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(f"任务不存在：{run_id}")
        out_dir = Path(run["output_dir"])
        draft_path = out_dir / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("尚未生成 文章母稿.md，无法嵌入新闻图")

        md = draft_path.read_text(encoding="utf-8")
        extra_urls = re.findall(r"https?://[^\s\)\]>\"']+", md)
        media_adapter = registry.get("media")
        ctx = AdapterContext(
            run=run,
            output_dir=out_dir,
            assets_dir=out_dir / ASSETS_SUBDIR,
            options={"extra_urls": extra_urls, "max_images": 3},
        )
        res = media_adapter.run(ctx)
        images = list(res.get("images") or [])
        if images:
            new_md = ensure_images_embedded_in_markdown(md, images)
            draft_path.write_text(new_md, encoding="utf-8")
            self.store.append_event(
                run_id,
                "draft.edited",
                {
                    "artifacts": {
                        "draft_file": draft_path.name,
                        "news_images": images,
                        "files": scan_project_files(out_dir),
                    }
                },
                depth=run.get("depth", 0),
            )
            self.store.append_log(run_id, "media", f"已补抓并嵌入 {len(images)} 张新闻配图")
            if run.get("stages", {}).get("layout") == "done":
                self.retry_downstream(run_id, "layout")
        else:
            self.store.append_log(run_id, "media", res.get("log") or "未提取到可用新闻图", level="warn")
        return self.store.get_run(run_id) or run

    def reject_and_redraft(
        self,
        run_id: str,
        feedback: str,
        writer: str | None = None,
        style_mode: str | None = None,
    ) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(f"任务不存在：{run_id}")
        # 人工打回不是机器链式触发，沿用当前层数（对齐 agent-autoloop：人的回答保持原事件层数）
        next_depth = max(1, int(run.get("depth") or 0))
        self._guard_depth(run_id, "draft", next_depth)
        self.store.append_event(
            run_id,
            "review.rejected",
            {"feedback": feedback, "writer": writer, "style_mode": style_mode},
            depth=next_depth,
        )
        self.store.append_log(
            run_id,
            "review",
            f"已打回初稿（depth={next_depth}）：{feedback or '无额外意见'}",
            depth=next_depth,
        )
        self._dispatch_draft(run_id, feedback=feedback, depth=next_depth)
        return self.store.get_run(run_id) or run

    def approve_and_fanout(
        self,
        run_id: str,
        cover_lines_override: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """收到人工拍板通过事件，从原 Run 无缝继续，并发调度所有 downstream 适配器。"""
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(f"任务不存在：{run_id}")
        draft_path = Path(run["output_dir"]) / "文章母稿.md"
        if not draft_path.exists():
            raise RuntimeError("尚未生成 文章母稿.md，无法拍板通过")

        # 人工拍板沿用当前层数，不累加
        next_depth = max(1, int(run.get("depth") or 0))
        self._guard_depth(run_id, "fanout", next_depth)

        downstream = registry.list_by_kind("downstream")
        stage_names = [ad.stage for ad in downstream]
        self.store.append_event(
            run_id,
            "review.approved",
            {
                "cover_lines": cover_lines_override or {},
                "downstream_stages": stage_names,
            },
            depth=next_depth,
        )
        self.store.append_log(
            run_id,
            "review",
            f"拍板通过（depth={next_depth}）！并发派发：{', '.join(ad.label or ad.name for ad in downstream)}",
            depth=next_depth,
        )
        self._dispatch_downstream_batch(
            run_id,
            adapters=downstream,
            options={"cover_lines": cover_lines_override or {}},
            depth=next_depth,
        )
        return self.store.get_run(run_id) or run

    def retry_downstream(
        self,
        run_id: str,
        stage_name: str,
        cover_lines_override: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """单独重试任意已注册的下游适配器（不硬编码具体名称）。"""
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(f"任务不存在：{run_id}")
        adapter = registry.by_stage(stage_name)
        if adapter.kind != "downstream":
            raise ValueError(f"{stage_name} 不是下游分发适配器")

        # 手动重试沿用当前层数，不累加
        next_depth = max(1, int(run.get("depth") or 0))
        self._guard_depth(run_id, stage_name, next_depth)
        self.store.append_event(
            run_id,
            "downstream.retried",
            {"stage": stage_name, "cover_lines": cover_lines_override or {}},
            depth=next_depth,
        )
        self._dispatch_downstream_batch(
            run_id,
            adapters=[adapter],
            options={"cover_lines": cover_lines_override or {}},
            depth=next_depth,
        )
        return self.store.get_run(run_id) or run

    def _run_one_adapter(
        self,
        run_id: str,
        adapter: BaseAdapter,
        options: dict[str, Any],
        depth: int,
    ) -> None:
        stage = adapter.stage
        if not self._acquire_slot(run_id, stage):
            return
        self.store.append_event(run_id, "stage.started", {"stage": stage}, depth=depth)
        self.store.append_log(
            run_id, stage, f"开始执行适配器 {adapter.label or adapter.name}...", depth=depth
        )
        t0 = time.monotonic()
        try:
            cur = self.store.get_run(run_id)
            assert cur is not None
            out_dir = Path(cur["output_dir"])
            ctx = AdapterContext(
                run=cur,
                output_dir=out_dir,
                assets_dir=out_dir / ASSETS_SUBDIR,
                options=options,
            )
            res = adapter.run(ctx)
            duration = round(time.monotonic() - t0, 1)
            artifacts = dict(res.get("artifacts") or {})
            artifacts["files"] = scan_project_files(out_dir)

            self.store.append_event(
                run_id,
                "stage.succeeded",
                {
                    "stage": stage,
                    "state": res.get("state", "done"),
                    "cover_lines": res.get("cover_lines"),
                    "cover_mode": res.get("cover_mode"),
                    "artifacts": artifacts,
                    "duration_sec": duration,
                },
                depth=depth,
            )
            level = "warn" if res.get("state") == "dry_run" else "info"
            self.store.append_log(
                run_id,
                stage,
                f"{res.get('log') or f'{adapter.label} 完成'}（耗时 {duration}s）",
                level=level,
                depth=depth,
            )
        except Exception as e:  # noqa: BLE001
            self.store.append_event(
                run_id, "stage.failed", {"stage": stage, "error": str(e)}, depth=depth
            )
            self.store.append_log(
                run_id, stage, f"{adapter.label} 失败：{e}", level="error", depth=depth
            )
        finally:
            self._release_slot(run_id, stage)

    def _dispatch_downstream_batch(
        self,
        run_id: str,
        adapters: list[BaseAdapter],
        options: dict[str, Any],
        depth: int,
    ) -> None:
        def _batch_worker() -> None:
            with ThreadPoolExecutor(max_workers=max(1, len(adapters))) as pool:
                futs = [
                    pool.submit(self._run_one_adapter, run_id, ad, options, depth)
                    for ad in adapters
                ]
                for f in as_completed(futs):
                    try:
                        f.result()
                    except Exception:  # noqa: BLE001
                        pass
            self._finalize_delivery(run_id, depth=depth)

        threading.Thread(target=_batch_worker, daemon=True).start()

    def _finalize_delivery(self, run_id: str, depth: int) -> None:
        self.store.append_event(run_id, "stage.started", {"stage": "deliver"}, depth=depth)
        cur = self.store.get_run(run_id)
        if not cur:
            return
        try:
            manifest_path = build_delivery_manifest(cur)
            out_dir = Path(cur["output_dir"])
            self.store.append_event(
                run_id,
                "stage.succeeded",
                {
                    "stage": "deliver",
                    "state": "done",
                    "artifacts": {
                        "manifest_file": manifest_path.name,
                        "files": scan_project_files(out_dir),
                    },
                },
                depth=depth,
            )
            self.store.append_log(
                run_id, "deliver", f"交付清单已更新：{manifest_path.name}", depth=depth
            )
            self._notify(
                "run_completed",
                "三路交付全部完成",
                f"《{cur.get('title', '')}》排版、双封面、90秒口播与交付清单已全部就绪。",
                run_id=run_id,
                level="ok",
            )
        except Exception as e:  # noqa: BLE001
            self.store.append_event(
                run_id, "stage.failed", {"stage": "deliver", "error": str(e)}, depth=depth
            )
            self.store.append_log(
                run_id, "deliver", f"交付清单生成失败：{e}", level="error", depth=depth
            )

    # ---------- 重启恢复与断点续跑 ----------

    def _claim_auto_resume(self, run_id: str, run: dict[str, Any]) -> bool:
        """记一次自动续跑；超过 MAX_AUTO_RESUMES 次就停下等人处理，防止崩溃-续跑死循环。"""
        used = int(run.get("auto_resumes") or 0)
        if used >= MAX_AUTO_RESUMES:
            msg = f"已自动续跑 {used} 次仍未完成，停止自动续跑，请手动检查后重试"
            self.store.append_event(
                run_id,
                "loop.guard_triggered",
                {"stage": "resume", "depth": used, "limit": MAX_AUTO_RESUMES, "message": msg},
                depth=int(run.get("depth") or 0),
            )
            self._notify("run_error", "自动续跑已停止", msg, run_id=run_id, level="error")
            return False
        self.store.append_event(
            run_id, "run.resumed", {"attempt": used + 1}, depth=int(run.get("depth") or 0)
        )
        return True

    def resume_incomplete_runs(self) -> list[str]:
        """服务启动时重放事件日志后，自动识别中断的任务并接着跑；挂起等拍板的保持静默挂起。"""
        resumed: list[str] = []
        for run in self.store.list_runs():
            run_id = run["id"]
            status = run.get("status")
            stages = run.get("stages") or {}
            depth = int(run.get("depth") or 0)

            # 挂起等待拍板：绝不占进程、不自动推进
            if status == "waiting_approval":
                continue

            needs_resume = (status == "drafting" and stages.get("draft") == "running") or (
                status == "publishing"
            )
            if not needs_resume:
                continue
            if not self._claim_auto_resume(run_id, run):
                continue

            # 上次在写初稿中途重启：若深度未超限，自动续跑初稿
            if status == "drafting" and stages.get("draft") == "running":
                next_depth = max(1, depth)
                self.store.append_log(
                    run_id, "system", f"检测到重启中断，自动续跑初稿（depth={next_depth}）", depth=next_depth
                )
                self._dispatch_draft(run_id, feedback=run.get("last_feedback", ""), depth=next_depth)
                resumed.append(run_id)
                continue

            # 上次在并发下游发布中途重启：只续跑尚未完成的那几路适配器
            if status == "publishing":
                pending = list(run.get("pending_downstream") or [])
                if not pending:
                    pending = [
                        ad.stage
                        for ad in registry.list_by_kind("downstream")
                        if stages.get(ad.stage) in ("idle", "running")
                    ]
                if not pending and stages.get("deliver") != "done":
                    self._finalize_delivery(run_id, depth=depth)
                    resumed.append(run_id)
                    continue
                if pending:
                    next_depth = max(1, depth)
                    adapters = [registry.by_stage(s) for s in pending]
                    self.store.append_log(
                        run_id,
                        "system",
                        f"检测到重启中断，自动续跑未完成下游：{', '.join(pending)}（depth={next_depth}）",
                        depth=next_depth,
                    )
                    self._dispatch_downstream_batch(
                        run_id,
                        adapters=adapters,
                        options={"cover_lines": run.get("cover_lines") or {}},
                        depth=next_depth,
                    )
                    resumed.append(run_id)
        return resumed


pipeline = ContentPipeline(default_store)
