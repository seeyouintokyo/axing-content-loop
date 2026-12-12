"""命令行入口：不开总控台，任何 agent 在本仓库目录里都能直接调用同一套能力。

用法：./axing <命令> [参数]，或 python3 -m app.cli <命令>。所有命令加 --json 输出机器可读结果。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

from . import course, ip, today, workspace
from .adapters.script import build_article_brief
from .config import current_writer, resolve_script_engine
from .handoff import build_handoff
from .videoscript import generate_video_script


def _out(data: Any, as_json: bool, text: str) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2) if as_json else text)


def cmd_today(a: argparse.Namespace) -> None:
    t = today.build_today()
    lines = [f"今天 {t['date']}（周{t['weekday']}）建议先做："]
    lines += [f"{n}. [{i['kind']}] {i['text']}  —— {i['project']} · {i['source']}" for n, i in enumerate(t["picks"], 1)]
    lines.append(f"\n全部待办 {len(t['items'])} 条（未完成 {sum(not i['done'] for i in t['items'])}）。今天动过代码的项目：")
    lines += [f"- {c['project']}：提交 {len(c['commits'])} 个，未提交改动 {len(c['touched'])} 个" for c in t["changes"]] or ["- 无"]
    _out(t, a.json, "\n".join(lines))


def cmd_today_add(a: argparse.Namespace) -> None:
    item = today.add_manual(a.text, scripts=a.script or [], source=a.source or "")
    _out(item, a.json, f"已加进今天：{item['text']}")


def cmd_course_list(a: argparse.Namespace) -> None:
    f = course.load_course_facts()
    rows = [
        f"- {p['id']}：{p['name']} {p.get('price') or '未填'}"
        + (f"（原价 {p['original']}）" if p.get("original") else "")
        + (f" {p['period']}" if p.get("period") else "")
        + f" · {p.get('status', '')}" + ("" if p.get("confirmed") else " · ⚠️价格待阿星确认")
        + ("" if p.get("enabled", True) else " · 已停卖")
        for p in f.get("products", [])
    ]
    _out(f.get("products", []), a.json, "\n".join(rows) or f.get("error", "没有课程"))


def cmd_course_price(a: argparse.Namespace) -> None:
    fields = {k: getattr(a, k) for k in ("price", "original", "period", "status") if getattr(a, k) is not None}
    c = course.save_course(a.id, fields)
    _out(c, a.json, f"已保存：{c['name']} {c['price']} {c.get('period', '')}")


def cmd_course_gen(a: argparse.Namespace) -> None:
    kinds = [k.strip() for k in a.kinds.split(",") if k.strip()]
    engine = a.engine or resolve_script_engine()
    print(f"生成中（{engine}，每项 1–3 分钟）…", file=sys.stderr)
    job = course.start_job(a.id, kinds, engine=engine, platform=a.platform, notes=a.notes or "",
                           seconds=a.seconds, background=False, stage=a.stage or "")
    d = course.get_job_dir(job["id"])
    lines = [f"课程任务：{job['id']}", f"目录：{d}"]
    for k in job["kinds"]:
        lines.append(f"- {course.KINDS[k]}：{job['status'][k]} {job['errors'].get(k) or ''}")
        for issue in job.get("checks", {}).get(k, []):
            lines.append(f"    ⚠️ 没依据：{issue['quote']} —— {issue['problem']}")
    lines.append("文件：" + "、".join(str(v) for k, v in job["files"].items() if k.endswith("_file") or k == "softpost_html"))
    _out(job, a.json, "\n".join(lines))


def cmd_course_brief(a: argparse.Namespace) -> None:
    text = course.build_brief(a.id, a.kind, platform=a.platform, notes=a.notes or "", seconds=a.seconds,
                              stage=a.stage or "")
    out = Path(a.out).expanduser() if a.out else course.COURSE_OUT_DIR / "_写作包" / f"{a.id}_{a.kind}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _out({"brief_file": str(out), "chars": len(text)}, a.json,
         f"写作包：{out}（{len(text)} 字）\n读它，按里面的规则自己写，写完运行：\n"
         f"./axing course import {a.id} --kind {a.kind} --file <你写的文件> --by <你是谁，如 WorkBuddy>")


def cmd_course_import(a: argparse.Namespace) -> None:
    text = Path(a.file).expanduser().read_text(encoding="utf-8")
    print("收下并核对中…", file=sys.stderr)
    job = course.import_output(a.id, a.kind, text, by=a.by, platform=a.platform, notes=a.notes or "",
                               seconds=a.seconds, check=not a.no_check, stage=a.stage or "")
    k = a.kind
    lines = [f"课程任务：{job['id']}（{job['written_by'].get(k, '')}写，{job['checked_by'].get(k) or '未核对'}）",
             f"状态：{job['status'][k]} {job['errors'].get(k) or ''}"]
    lines += [f"  ⚠️ 没依据：{i['quote']} —— {i['problem']}" for i in job.get("checks", {}).get(k, [])]
    _out(job, a.json, "\n".join(lines))


def cmd_script(a: argparse.Namespace) -> None:
    src = Path(a.source).expanduser()
    text = src.read_text(encoding="utf-8")
    title = a.title or next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.strip()), src.stem)
    brief = build_article_brief(title, text)
    brief.target_seconds = a.seconds
    if a.notes:
        brief.extra_rules = a.notes
    if a.stage:
        from .stages import stage_block

        brief.extra_rules += "\n" + stage_block(a.stage)
    out_dir = Path(a.out).expanduser() if a.out else src.parent
    engine = a.engine or resolve_script_engine()
    print(f"生成中（{engine}）…", file=sys.stderr)
    res = generate_video_script(brief, engine=engine, out_dir=out_dir, prefix=a.prefix)
    _out(res, a.json, f"剪辑版：{out_dir / res['table_file']}\n提词器版：{out_dir / res['teleprompter_file']}\n"
         f"{res['chars']} 字，约 {res['seconds']} 秒；缺素材：{'；'.join(res['missing']) or '无'}")


def cmd_handoff(a: argparse.Namespace) -> None:
    if a.course:
        d, prefix = course.get_job_dir(a.course), "课程口播"
        title = json.loads((d / "job.json").read_text(encoding="utf-8"))["product"]["name"] + " 课程口播"
    else:
        d, prefix, title = Path(a.dir).expanduser(), a.prefix, a.title or Path(a.dir).name
    res = build_handoff(d, prefix=prefix, title=title, raw_video=a.raw or "", materials_dir=a.mats or "",
                        platform=a.platform, short_name=title)
    _out(res, a.json, f"已写：{d / res['handoff_file']}\n{'；'.join(res['warnings'])}\n\n一键剪辑提示词：\n{res['edit_prompt']}")


def cmd_scripts(a: argparse.Namespace) -> None:
    from . import scripts

    items = [i for i in scripts.list_scripts(fresh=True)
             if not a.keyword or a.keyword in i["topic"] or a.keyword in i["path"]]
    rows = [f"- {i['topic']} · {i['kind']}{' · 带〔〕操作' if i['has_cues'] else ''} · {i['mtime']}\n  {scripts.CODE_ROOT / i['path']}"
            for i in items]
    _out(items, a.json, "\n".join(rows) or "没找到脚本")


def cmd_stages(a: argparse.Namespace) -> None:
    from .stages import list_stages

    st = list_stages()
    _out(st, a.json, "\n".join(f"- {s['id']} {s['name']}（意图 {s['intent']}）→ {s['task']}" for s in st))


# ---------- 公众号文章全流程（不开网页也能跑完） ----------


def _server() -> str:
    """总控台服务在跑就走它的接口（同一份状态）；没在跑返回空串，命令在本进程里跑。"""
    import urllib.request

    from .config import DEFAULT_PORT

    for port in range(DEFAULT_PORT, DEFAULT_PORT + 4):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
                health = json.loads(r.read())
                # 本机别的服务也可能有 /api/health，必须认出是总控台自己（有适配器清单和写作引擎）
                if health.get("ok") and "adapters" in health and "default_writer" in health:
                    return f"http://127.0.0.1:{port}"
        except Exception:  # noqa: BLE001
            continue
    return ""


def _call(base: str, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    import urllib.request

    req = urllib.request.Request(base + urllib.parse.quote(path), method=method,
                                 data=json.dumps(body or {}, ensure_ascii=False).encode() if method == "POST" else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.loads(e.read() or b"{}").get("error") or f"HTTP {e.code}") from e


def _get_run(base: str, run_id: str) -> dict[str, Any]:
    if base:
        return _call(base, "GET", f"/api/runs/{run_id}")
    from .pipeline import pipeline

    return pipeline.store.get_run(run_id) or {}


def _wait(base: str, run_id: str, stages: list[str], timeout: int = 900) -> dict[str, Any]:
    import time

    t0 = time.time()
    while True:
        run = _get_run(base, run_id)
        st = run.get("stages") or {}
        if all(st.get(x) not in ("running", "pending", "idle", None) for x in stages):
            return run
        if time.time() - t0 > timeout:
            raise RuntimeError(f"等了 {timeout} 秒还没完成：{ {x: st.get(x) for x in stages} }")
        time.sleep(4)


def cmd_article_new(a: argparse.Namespace) -> None:
    topic: dict[str, Any] = {"title": a.title, "one_liner": a.notes or a.title, "why_now": "作者自拟选题"}
    if a.notes_file:
        topic["one_liner"] = Path(a.notes_file).expanduser().read_text(encoding="utf-8")
    if a.images:
        topic["attachments"] = [{"path": str(Path(p).expanduser().resolve())} for p in a.images]
    writer = a.writer or current_writer()
    base = _server()
    if base:
        run = _call(base, "POST", "/api/runs", {"topic": topic, "writer": writer, "style_mode": a.style})["run"]
    else:
        from .pipeline import pipeline

        run = pipeline.start_draft_run(topic=topic, writer=writer, style_mode=a.style)
    print(f"已起稿：{run['id']}（{'走总控台服务' if base else '本进程'}，{writer} 写，约 1–5 分钟）…", file=sys.stderr)
    run = _wait(base, run["id"], ["draft"])
    art = run.get("artifacts") or {}
    _out(run, a.json, f"任务：{run['id']}\n状态：初稿 {run['stages'].get('draft')} {run.get('errors', {}).get('draft') or ''}\n"
         f"执笔：{art.get('draft_engine', '')}\n母稿：{Path(run['output_dir']) / '文章母稿.md'}\n"
         + "".join(f"  ⚠️ 没依据：{i['quote']} —— {i['problem']}\n" for i in art.get("draft_checks", []))
         + f"看过没问题就：./axing article approve {run['id']}")


def cmd_article_approve(a: argparse.Namespace) -> None:
    base = _server()
    if base:
        _call(base, "POST", f"/api/runs/{a.id}/approve", {})
    else:
        from .pipeline import pipeline

        pipeline.approve_and_fanout(a.id)
    print("已拍板，排版 / 双封面 / 口播同时在跑…", file=sys.stderr)
    run = _wait(base, a.id, ["layout", "cover", "script"])
    _print_run(run, a.json)


def _print_run(run: dict[str, Any], as_json: bool) -> None:
    out_dir = Path(run.get("output_dir", ""))
    art = run.get("artifacts") or {}
    lines = [f"任务：{run.get('id')}  《{run.get('title')}》", f"目录：{out_dir}"]
    for st, v in (run.get("stages") or {}).items():
        err = (run.get("errors") or {}).get(st)
        lines.append(f"- {st}：{v}{'  ' + err if err else ''}")
    lines.append(f"执笔：初稿 {art.get('draft_engine', '?')}；封面三行字 {art.get('cover_lines_engine', '-')}；口播 {art.get('script_engine', '-')}")
    lines.append("文件：" + "、".join(f.get("name", str(f)) if isinstance(f, dict) else str(f) for f in art.get("files", [])))
    _out(run, as_json, "\n".join(lines))


def cmd_cover(a: argparse.Namespace) -> None:
    """重出封面：有生图 Key 就调接口出两张；没有就出 SVG 版两张 + 两份拆开的提示词。"""
    base = _server()
    if base:
        _call(base, "POST", f"/api/runs/{a.id}/retry", {"task": "cover"})
    else:
        from .pipeline import pipeline

        pipeline.retry_downstream(a.id, "cover")
    run = _wait(base, a.id, ["cover"], timeout=600)
    art = run.get("artifacts") or {}
    out_dir = Path(run.get("output_dir", ""))
    lines = [f"封面：{run['stages'].get('cover')}（{art.get('cover_mode', '')}）"]
    lines += [f"- {out_dir / n}" for n in art.get("cover_images", [])]
    lines += [f"- 提示词：{p}" for p in sorted(out_dir.glob("封面_提示词_*.md"))]
    _out(run, a.json, "\n".join(lines))


def cmd_cover_new(a: argparse.Namespace) -> None:
    """不挂文章也能出封面：给三行字 + 界面截图，出公众号、小红书各一张。

    有生图 Key：先出“真实界面版”（卡片里画截图里的真实界面）；失败或没 Key：出 SVG 版（截图原样放进卡片 / 手机框）。
    """
    import os as _os

    from .config import has_cover_api_key
    from .svgcover import make_svg_covers

    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    lines = {"line1": a.line1, "line2": a.line2, "line3": a.line3, "brand": a.brand, "ui_shape": a.ui_shape}
    refs = [Path(r).expanduser() for r in (a.ref or [])]
    raw = _os.environ.get("COVER_PORTRAIT", "").strip()
    portrait = Path(raw).expanduser() if raw else None
    made, note = [], ""
    if has_cover_api_key() and not a.svg_only and refs:
        print("生图中（真实界面版，两张各约 1 分钟）…", file=sys.stderr)
        try:
            from .realui_cover import make_real_ui_covers

            made = make_real_ui_covers(out, lines, portrait, refs)
        except Exception as e:  # noqa: BLE001
            note = f"真实界面版没出成：{e}；"
    svg = make_svg_covers(out, lines, portrait, refs)
    _out({"files": made + svg["files"], "note": note}, a.json,
         note + "\n".join(f"- {out / n}" for n in made + svg["files"]))


def cmd_article_status(a: argparse.Namespace) -> None:
    _print_run(_get_run(_server(), a.id), a.json)


def cmd_projects(a: argparse.Namespace) -> None:
    ps = workspace.all_status()
    rows = []
    for p in ps:
        g = p.get("git") or {}
        cl = p.get("checklist_status")
        rows.append(
            f"- {p['name']}（{p['path']}）：" + ("本机没有" if not p["exists"] else
            f"{g.get('branch', '-')} · 未提交 {g.get('dirty', 0)} · 没推送 {g.get('ahead') or 0}"
            + (f" · 清单未完成 {cl['open']}" if cl else "") + f" · 最后提交 {g.get('last_date', '-')} {g.get('last_msg', '')}")
        )
    _out(ps, a.json, "\n".join(rows))


def cmd_ip(a: argparse.Namespace) -> None:
    if a.month:
        values = {k: getattr(a, k) for k in ("income", "mentions", "tickets", "outside_stages")}
        ip.save_month(a.month, values, a.note or "")
    elif a.note:
        ip.add_journal(a.note)
    b = ip.get_ip_board()
    plan = b["plan"]
    lines = [f"IP 待办未完成 {plan.get('todos', {}).get('open', '?')} 项；没定的问题 "
             f"{sum(not q['closed'] for q in plan.get('open_questions', []))} 个；数据缺口 "
             f"{sum(not q['closed'] for q in plan.get('data_gaps', []))} 个"]
    lines += [f"- {r['month']}：" + "，".join(f"{m['label']} {r.get(m['key'])}" for m in b["metrics"]) for r in b["months"][:6]]
    _out(b, a.json, "\n".join(lines))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="axing", description="阿星内容总控台命令行（不开网页也能用）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    td = sub.add_parser("today", help="今天建议先做什么、今天动过哪些代码；today add 加一条")
    td.set_defaults(fn=cmd_today)
    tds = td.add_subparsers(dest="sub")
    tda = tds.add_parser("add", help="手动加一条待办")
    tda.add_argument("text")
    tda.add_argument("--script", action="append", help="相关脚本 / 文件路径（相对 ~/Downloads/code），可多次")
    tda.add_argument("--source", help="出处，如某个任务目录")
    tda.set_defaults(fn=cmd_today_add)
    sub.add_parser("projects", help="各仓库状态").set_defaults(fn=cmd_projects)
    ar = sub.add_parser("article", help="公众号文章全流程：起稿 → 拍板 → 排版 / 双封面 / 口播").add_subparsers(dest="sub", required=True)
    an = ar.add_parser("new", help="起稿并等初稿写完")
    an.add_argument("--title", required=True)
    an.add_argument("--notes", help="核心判断 / 背景材料（越具体越扎实）")
    an.add_argument("--notes-file", help="或：从文件读背景材料")
    an.add_argument("--images", nargs="*", help="要放进文章的真实截图")
    an.add_argument("--writer", choices=["gemini", "gpt", "deepseek", "codex", "claude"])
    an.add_argument("--style", default="biscuit", choices=["biscuit", "axing"])
    an.set_defaults(fn=cmd_article_new)
    ap_ = ar.add_parser("approve", help="拍板通过，等排版 / 封面 / 口播都跑完")
    ap_.add_argument("id")
    ap_.set_defaults(fn=cmd_article_approve)
    ast = ar.add_parser("status", help="看一篇的进度和产物")
    ast.add_argument("id")
    ast.set_defaults(fn=cmd_article_status)
    cn = sub.add_parser("cover-new", help="不挂文章也能出封面：三行字 + 界面截图 → 公众号、小红书各一张")
    cn.add_argument("--line1", required=True)
    cn.add_argument("--line2", required=True)
    cn.add_argument("--line3", required=True)
    cn.add_argument("--ref", action="append", help="真实界面截图，可多次（第一张最重要）")
    cn.add_argument("--brand", default="阿星")
    cn.add_argument("--ui-shape", dest="ui_shape", default="手机页面")
    cn.add_argument("--out", required=True)
    cn.add_argument("--svg-only", action="store_true")
    cn.set_defaults(fn=cmd_cover_new)
    cv = sub.add_parser("cover", help="重出一篇的封面（有 Key 出生图，没 Key 出 SVG 版）")
    cv.add_argument("id")
    cv.set_defaults(fn=cmd_cover)
    sub.add_parser("stages", help="用户阶段卡（写作时用 --stage 选一个）").set_defaults(fn=cmd_stages)
    sc = sub.add_parser("scripts", help="脚本库：各仓库的口播 / 提词器 / 剪辑脚本在哪")
    sc.add_argument("keyword", nargs="?", help="按作品名或路径过滤，如 圣诞树、北京")
    sc.set_defaults(fn=cmd_scripts)

    c = sub.add_parser("course", help="课程物料").add_subparsers(dest="sub", required=True)
    c.add_parser("list", help="课程清单和价格").set_defaults(fn=cmd_course_list)
    pr = c.add_parser("price", help="改价格 / 原价 / 期次 / 状态（视为阿星确认）")
    pr.add_argument("id")
    for k in ("price", "original", "period", "status"):
        pr.add_argument(f"--{k}")
    pr.set_defaults(fn=cmd_course_price)
    g = c.add_parser("gen", help="生成课程软文 / 朋友圈 / 课程口播（两版），自动核对事实")
    g.add_argument("id", help="课程 id，见 course list")
    g.add_argument("--kinds", default="softpost,moments,script", help="softpost,moments,script")
    g.add_argument("--platform", default=course.PLATFORMS[0], choices=course.PLATFORMS)
    g.add_argument("--stage", help="用户阶段 S1–S7，见 ./axing stages")
    g.add_argument("--notes", help="这次的角度或补充素材")
    g.add_argument("--seconds", type=int, default=60)
    g.add_argument("--engine", choices=["gemini", "gpt", "deepseek", "codex", "claude"])
    g.set_defaults(fn=cmd_course_gen)
    b = c.add_parser("brief", help="当前 agent 自己写：导出和后台一模一样的写作包（规则 + 事实 + 素材）")
    b.add_argument("id")
    b.add_argument("--kind", required=True, choices=list(course.KINDS))
    b.add_argument("--platform", default=course.PLATFORMS[0], choices=course.PLATFORMS)
    b.add_argument("--stage", help="用户阶段 S1–S7，见 ./axing stages")
    b.add_argument("--notes")
    b.add_argument("--seconds", type=int, default=60)
    b.add_argument("--out", help="写作包保存路径")
    b.set_defaults(fn=cmd_course_brief)
    im = c.add_parser("import", help="收下 agent 自己写好的物料：落盘、记执笔人、做事实核对")
    im.add_argument("id")
    im.add_argument("--kind", required=True, choices=list(course.KINDS))
    im.add_argument("--file", required=True)
    im.add_argument("--by", required=True, help="谁写的，如 WorkBuddy、Claude Code（Opus）、Codex 桌面版")
    im.add_argument("--platform", default=course.PLATFORMS[0], choices=course.PLATFORMS)
    im.add_argument("--stage", help="用户阶段 S1–S7，见 ./axing stages")
    im.add_argument("--notes")
    im.add_argument("--seconds", type=int, default=60)
    im.add_argument("--no-check", action="store_true", help="不做事实核对（不调 DeepSeek）")
    im.set_defaults(fn=cmd_course_import)

    s = sub.add_parser("script", help="任意文章 / 素材文件 → 口播剪辑版 + 提词器版")
    s.add_argument("source", help="Markdown 或纯文本文件")
    s.add_argument("--title")
    s.add_argument("--seconds", type=int, default=90)
    s.add_argument("--stage", help="用户阶段 S1–S7，见 ./axing stages")
    s.add_argument("--notes", help="补充要求，如：开发类作品，60 秒")
    s.add_argument("--out", help="输出目录，默认和源文件同目录")
    s.add_argument("--prefix", default="短视频脚本")
    s.add_argument("--engine", choices=["gemini", "gpt", "deepseek", "codex", "claude"])
    s.set_defaults(fn=cmd_script)

    h = sub.add_parser("handoff", help="录完后生成剪辑交接包和一键剪辑提示词")
    h.add_argument("--course", help="课程任务 id")
    h.add_argument("--dir", help="或：口播所在目录（里面有 .<前缀>.json）")
    h.add_argument("--prefix", default="短视频脚本")
    h.add_argument("--title")
    h.add_argument("--raw", help="原片路径")
    h.add_argument("--mats", help="素材文件夹")
    h.add_argument("--platform", default="视频号/抖音")
    h.set_defaults(fn=cmd_handoff)

    i = sub.add_parser("ip", help="IP 成长：看概况；--month 记四个数；--note 记复盘")
    i.add_argument("--month", help="YYYY-MM")
    for k in ("income", "mentions", "tickets", "outside_stages"):
        i.add_argument(f"--{k.replace('_', '-')}", dest=k)
    i.add_argument("--note")
    i.set_defaults(fn=cmd_ip)

    a = ap.parse_args(argv)
    try:
        a.fn(a)
    except (KeyError, ValueError, RuntimeError) as e:
        print(f"出错：{e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
