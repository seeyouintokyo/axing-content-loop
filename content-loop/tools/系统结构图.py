"""生成文章用的系统结构图：4 张大字竖图（1080×1440，公众号和小红书都能用）。

用法：python3 tools/系统结构图.py <输出目录>；系统有变化就改下面的 PAGES 重出。
"""

import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.svgcover import render_png  # noqa: E402

W, H = 1080, 1440
F = "'PingFang SC','Hiragino Sans GB',sans-serif"
RED, INK, MUTED, LINE, CARD, YEL, BG = "#E5372A", "#1F1D1A", "#6B675F", "#D9D2C3", "#FFFFFF", "#FFF2B3", "#FBF8F1"

# 每页：标题、副标题、若干“层”。一层是一行 1–3 个方块，层与层之间画向下的箭头。
# 方块：(标题, [说明行], 是否高亮)
PAGES = [
    ("1_总览", "内容总控台 · 总览", "三种入口，同一套代码和数据", [
        ("怎么用它", [("网页总控台", ["每天看、拍板、开录"], True), ("./axing 命令", ["不开网页也能跑"], False), ("任何 AI 助手", ["读 AGENTS.md 就会用"], False)]),
        ("总控台里有什么", [("今天", ["待办 + 出处"], False), ("内容流水线", ["选题到口播"], False), ("脚本库", ["大字提词器"], False)]),
        ("", [("课程物料", ["按用户阶段写"], False), ("项目总览", ["各仓库进度"], False), ("IP 成长", ["四个数 + 复盘"], False)]),
        ("谁来写", [("写作模型", ["Gemini / DeepSeek", "顶部一键切换"], True), ("生图模型", ["两张封面分开出", "没有就画 SVG"], False)]),
        ("规则和资料（只读）", [("写作规范 · 口播规范 · 排版 · 封面", ["课程事实表 · IP 方案 · 作品库"], False)]),
    ]),
    ("2_公众号流水线", "一篇公众号，怎么从选题走到发布", "AI 写，人拍板；每份文字都写明谁写的", [
        ("", [("① 选题", ["HN · GitHub · RSS 热榜", "或者自己写一句想法"], False)]),
        ("", [("② 写初稿", ["按我的写作规范", "可以带真实截图"], False)]),
        ("", [("③ 自动事实核对", ["对照我给的素材", "编的经历、数字全标出来"], True)]),
        ("", [("④ 我来拍板", ["网页，或手机飞书", "通过 / 打回重写"], False)]),
        ("", [("排版", ["一条命令"], False), ("双封面", ["真人 + 真实截图"], False), ("口播两版", ["剪辑版 + 提词器版"], False)]),
    ]),
    ("3_课程物料", "卖课文字，怎么写才不翻车", "价格我填，阶段我选，事实自动核", [
        ("", [("① 价格、期次我自己填", ["不再从旧表里抄"], False)]),
        ("", [("② 选写给哪个阶段的人", ["S1 刚刷到作品 … S5 犹豫价格", "… S7 做完想变现"], True)]),
        ("", [("软文", ["配真实详情图"], False), ("朋友圈 5 条", ["每条配一张真图"], False), ("课程口播", ["两版"], False)]),
        ("", [("③ 对照课程事实表核对", ["编的学员故事、别家权益", "对内口径，全部标红"], True)]),
        ("", [("④ 我看完标红再发", ["不承诺包会 · 不编案例"], False)]),
    ]),
    ("4_每天怎么用", "每天打开，直接进入工作状态", "不用再翻文件夹找脚本", [
        ("", [("① 今天", ["从计划表、清单、", "还没拍的脚本里挑待办", "每条写明出处"], True)]),
        ("", [("② 点「打开脚本」", ["大字提词器", "〔点哪里〕+ 要念的话"], False)]),
        ("", [("③ 录完填原片和素材", ["一键生成剪辑提示词"], False)]),
        ("", [("④ 交给剪辑 skill", ["转写、粗剪、字幕", "包装、封面"], False)]),
    ]),
]


def build(title, subtitle, layers):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<defs><marker id="a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 1L9 5L1 9z" fill="{RED}"/></marker></defs>',
           f'<rect width="{W}" height="{H}" fill="{BG}"/>']

    def t(x, y, s, size, color=INK, weight=400, anchor="middle"):
        out.append(f'<text x="{x}" y="{y}" font-family="{F}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(s)}</text>')

    t(60, 110, title, 54, INK, 900, "start")
    t(60, 168, subtitle, 30, MUTED, 400, "start")
    out.append(f'<rect x="60" y="196" width="120" height="8" rx="4" fill="{RED}"/>')

    top, bottom = 250, H - 90
    gap_arrow = 46
    heights = []
    for label, boxes in layers:
        n_lines = max(len(b[1]) for b in boxes)
        heights.append((44 if label else 0) + 70 + n_lines * 40 + 20)
    total = sum(heights) + gap_arrow * (len(layers) - 1)
    scale = min(1.0, (bottom - top) / total)
    y = top + max(0, ((bottom - top) - total) / 2) * 0.3
    for (label, boxes), h in zip(layers, heights):
        h *= scale
        if label:
            t(60, y + 30 * scale, label, 30 * scale, RED, 800, "start")
            y += 44 * scale
            h -= 44 * scale
        n = len(boxes)
        bw = (W - 120 - (n - 1) * 24) / n
        for i, (bt, lines, hl) in enumerate(boxes):
            x = 60 + i * (bw + 24)
            out.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{h}" rx="20" fill="{YEL if hl else CARD}" stroke="{LINE}" stroke-width="3"/>')
            cx = x + bw / 2
            size_t = min(40, bw / max(len(bt), 1) * 1.05) * (0.9 + 0.1 * scale)
            t(cx, y + 58 * scale, bt, size_t, INK, 800)
            for j, ln in enumerate(lines):
                size_l = min(29, bw / max(len(ln), 1) * 1.1) * (0.9 + 0.1 * scale)
                t(cx, y + (58 + 44 + j * 40) * scale, ln, size_l, MUTED, 400)
        y += h
        if (label, boxes) != layers[-1]:
            out.append(f'<line x1="{W / 2}" y1="{y + 8}" x2="{W / 2}" y2="{y + gap_arrow * scale - 8}" stroke="{RED}" stroke-width="5" marker-end="url(#a)"/>')
            y += gap_arrow * scale
    t(W / 2, H - 40, "阿星AI工作室 · 一个人，也能有一支内容团队", 26, MUTED)
    out.append("</svg>")
    return "".join(out)


def main() -> None:
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, title, subtitle, layers in PAGES:
        svg = build(title, subtitle, layers)
        (out_dir / f"结构图_{name}.svg").write_text(svg, encoding="utf-8")
        render_png(svg, out_dir / f"结构图_{name}.png", (W, H))
        print(out_dir / f"结构图_{name}.png")


if __name__ == "__main__":
    main()
