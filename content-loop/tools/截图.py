"""给文章截清楚的界面图：只截一个区域（面板 / 弹窗），2 倍像素，放进手机里也看得清。

为什么：截整个大窗口（比如 1440 宽）再塞进公众号，会被缩到手机宽度的四分之一，字就糊了。
做法：把浏览器窗口设窄一点（800–1100），只截要讲的那块，device_scale_factor=2。

用法：
  python3 tools/截图.py <网址> <CSS选择器> <输出.png> [--width 1000] [--height 900] [--max-height 1400]
例：
  python3 tools/截图.py "http://127.0.0.1:8788/#view=course" "#view-course .hub-col-main" 课程.png --width 1100
"""

import argparse

from playwright.sync_api import sync_playwright


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("selector")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1000)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--max-height", type=int, default=1400, help="区域太高时只截上面这么高（CSS 像素）")
    ap.add_argument("--wait", type=int, default=3500, help="等页面渲染的毫秒数")
    a = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"])
        page = b.new_page(viewport={"width": a.width, "height": a.height}, device_scale_factor=2)
        page.goto(a.url, wait_until="domcontentloaded")
        page.wait_for_timeout(a.wait)
        box = page.locator(a.selector).first.bounding_box()
        if not box:
            raise SystemExit(f"页面上找不到：{a.selector}")
        clip = {"x": box["x"], "y": box["y"], "width": box["width"], "height": min(box["height"], a.max_height)}
        page.screenshot(path=a.out, clip=clip, full_page=True)
        b.close()
    print(a.out)


if __name__ == "__main__":
    main()
