"""课程物料、剪辑交接、项目总览、IP 成长的测试（不调真实模型）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from datetime import date

from app import course, handoff, ip, scripts, today, videoscript, workspace

FACTS = """# 课程事实总表
> **最后更新**：2026-09-26

## 0. 全局口径
| 项 | 值 |
|---|---|
| 品牌名 | 阿星AI 工作室 |

## 1. 产品线总览（2 条）

| 产品 | 当前价 | 原价 | 状态 |
|---|---|---|---|
| Codex 实操工作坊 | ¥99 | ¥199 | 第 3 期特价 |
| AI 年卡 | ¥799 起（4 档） | — | 内测期 |

## 2. 各产品线详述

### 2.1 Codex 实操工作坊
- **当前价**：¥99

### 2.5 AI 年卡（4 档，详见 §3）
- **价格**：¥799 起

## 3. AI 年卡四档

### 3.1 权益
- 1v1 通话

### 3.6 规则红线（对外口径）
- 不承诺包会

## 6. 待确认 / 待补
1. 期次待确认
"""

PLAN = """# 阿星 · IP 总方案

## 阿星 IP 说明书（一页）

**我是谁**
一个普通人。

**IP 待办**
- [ ] 本周：选一句话
- [x] 已做的事

## 六、没定的问题（阿星想深入谈）

1. **那面旗。** 用哪一句话。
2. **事业是什么。** 它和作品的关系。

## 七、数据缺口（请向阿星要）

1. 三年收入。
2. ~~主办方是怎么找到阿星的~~ 已答：早就认识。

## 变更记录

- **2026-11-18（十一）**
  - 旧的
- **2026-11-27（二）**
  - 新的
"""


class TestCourse(unittest.TestCase):
    def test_parse_facts(self) -> None:
        f = course.parse_course_facts(FACTS)
        self.assertEqual(f["updated"], "2026-09-26")
        names = [p["name"] for p in f["products"]]
        self.assertEqual(names, ["Codex 实操工作坊", "AI 年卡"])
        codex, card = f["products"]
        self.assertEqual((codex["price"], codex["original"]), ("¥99", "¥199"))
        self.assertIn("当前价", codex["detail"])
        self.assertEqual(card["original"], "")
        self.assertIn("1v1 通话", card["detail"])  # 年卡带上第 3 节
        self.assertIn("不承诺包会", f["redlines"])
        self.assertIn("期次待确认", f["pending"])

    def test_job_writes_moments_and_two_version_script(self) -> None:
        script_json = {
            "type": "课程推荐",
            "segments": [
                {"name": "钩子", "rows": [{"line": "99 块学 7 天", "shot": "巨字", "material": "¥99"}]},
                {"name": "署名", "rows": [{"line": "我是阿星。", "shot": "人-全屏"}]},
            ],
            "missing": ["课程页录屏"],
        }

        def fake_llm(prompt, engine, system="", timeout=0, json_mode=False, effort=""):  # noqa: ANN001
            self.assertIn("¥99", prompt)  # 事实表进了 prompt
            if "朋友圈" in prompt and "posts" in prompt:
                self.assertIn("第 4 期", prompt)  # 阿星填的期次进了 prompt
                return json.dumps({"posts": [
                    {"angle": "卡点", "text": "第一条", "image": "截图", "image_file": "头图.png"},
                    {"angle": "结果", "text": "第二条", "image_file": "编的.png"}]})
            return json.dumps(script_json, ensure_ascii=False)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            facts_file = root / "课程事实总表.md"
            facts_file.write_text(FACTS, encoding="utf-8")
            (root / "头图.png").write_bytes(b"png")
            courses_file = root / "courses.json"
            courses_file.write_text(json.dumps({"courses": [{
                "id": "Codex实操工作坊", "name": "Codex 实操工作坊", "price": "¥99", "original": "¥199",
                "period": "第 4 期", "status": "特价", "fact_heading": "Codex 实操工作坊",
                "sources": [], "images": ["头图.png", "../越界.png"], "enabled": True, "confirmed": False}]},
                ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(course, "COURSE_FACTS_FILE", facts_file), \
                mock.patch.object(course, "KNOWLEDGE_DIR", root), \
                mock.patch.object(course, "IP_PLAN_FILE", root / "无.md"), \
                mock.patch.object(course, "COURSE_OUT_DIR", root / "out"), \
                mock.patch.object(course, "COURSES_FILE", courses_file), \
                mock.patch.object(course, "call_llm", fake_llm), \
                mock.patch.object(videoscript, "call_llm", fake_llm):
                job = course.start_job(
                    "Codex实操工作坊", ["moments", "script"], engine="deepseek", background=False
                )
                job_dir = course.get_job_dir(job["id"])
                self.assertEqual(job["status"], {"moments": "done", "script": "done"}, job["errors"])
                self.assertTrue((job_dir / "课程口播_提词器.txt").exists())
                self.assertTrue((job_dir / "课程口播_剪辑版.md").exists())
                self.assertEqual(job["files"]["moments"][0]["text"], "第一条")
                self.assertEqual(job["files"]["moments"][0]["image_file"], "头图.png")
                self.assertEqual(job["files"]["moments"][1]["image_file"], "")  # 编的路径不认
                self.assertEqual(job["product"]["period"], "第 4 期")
                self.assertTrue(job["written_by"]["moments"].startswith("DeepSeek"))  # 每份产出都记了用什么写的
                self.assertIn("核对", job["checked_by"]["script"])
                saved = course.save_course("Codex实操工作坊", {"price": "¥129", "enabled": False})
                self.assertTrue(saved["confirmed"])
                self.assertEqual(course.load_courses()[0]["price"], "¥129")
                self.assertEqual([j["id"] for j in course.list_jobs()], [job["id"]])

                res = handoff.build_handoff(
                    job_dir, "课程口播", "Codex 课程口播", raw_video=str(root / "没有.mov"),
                    materials_dir=str(root), short_name="Codex",
                )
                text = (job_dir / "剪辑交接.md").read_text(encoding="utf-8")
                self.assertIn("axing-video-package", res["edit_prompt"])
                self.assertIn("课程口播_剪辑版.md", res["edit_prompt"])
                self.assertIn("课程页录屏", res["edit_prompt"])
                self.assertTrue(any("原片不存在" in w for w in res["warnings"]))
                self.assertIn("约 0 秒 · 巨字：¥99", text)

            with self.assertRaises(KeyError):
                course.get_job_dir("../../etc")
            with mock.patch.object(course, "KNOWLEDGE_DIR", root):
                with self.assertRaises(ValueError):
                    course.knowledge_path("../../etc/passwd")

    def test_agent_brief_and_import(self) -> None:
        """agent 自己写：写作包和后台 prompt 一致；交回来后落盘并记执笔人。"""
        script_json = {"segments": [{"name": "钩子", "rows": [{"line": "七天上手", "shot": "巨字"}]}], "missing": []}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            facts_file = root / "课程事实总表.md"
            facts_file.write_text(FACTS, encoding="utf-8")
            courses_file = root / "courses.json"
            courses_file.write_text(json.dumps({"courses": [{
                "id": "Codex实操工作坊", "name": "Codex 实操工作坊", "price": "¥199", "original": "¥299",
                "period": "", "status": "特价", "fact_heading": "Codex 实操工作坊", "sources": [], "images": []}]},
                ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(course, "COURSE_FACTS_FILE", facts_file), \
                mock.patch.object(course, "KNOWLEDGE_DIR", root), \
                mock.patch.object(course, "IP_PLAN_FILE", root / "无.md"), \
                mock.patch.object(course, "COURSE_OUT_DIR", root / "out"), \
                mock.patch.object(course, "COURSES_FILE", courses_file), \
                mock.patch.object(course, "call_llm", side_effect=AssertionError("不该调模型")):
                brief = course.build_brief("Codex实操工作坊", "script")
                self.assertIn("¥199", brief)
                self.assertIn("系统规则", brief)  # 视频脚本规范作为 system 一起导出
                self.assertIn("course import Codex实操工作坊", brief)
                job = course.import_output("Codex实操工作坊", "script", json.dumps(script_json),
                                           by="WorkBuddy", check=False)
                job_dir = course.get_job_dir(job["id"])
                self.assertEqual(job["status"]["script"], "done", job["errors"])
                self.assertIn("WorkBuddy", job["written_by"]["script"])
                self.assertIn("WorkBuddy", (job_dir / "课程口播_剪辑版.md").read_text(encoding="utf-8"))
                tele = (job_dir / "课程口播_提词器.txt").read_text(encoding="utf-8")
                self.assertIn("WorkBuddy", tele.splitlines()[0])  # 标题行写明谁写的
                self.assertTrue(tele.endswith("\n七天上手。\n"))

    def test_guards(self) -> None:
        hits = course.banned_hits("回放只增不减，保证包会。我们不包会，别信包变现。")
        self.assertEqual(len(hits), 2)  # 第一句两个词；第二句是否定用法
        self.assertTrue(all(h["quote"].startswith("回放只增不减") for h in hits))
        f = course.parse_course_facts(FACTS)
        codex, card = f["products"]
        self.assertNotIn("不承诺包会", course._fact_pack(f, codex))  # 年卡红线不给别的课
        self.assertIn("不承诺包会", course._fact_pack(f, card))

    def test_handoff_requires_structured_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                handoff.build_handoff(Path(tmp), "短视频脚本", "旧稿")

    def test_next_make_dir_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in ("01", "04-打工小票", "09-codex线上工作坊", "工具"):
                (d / n).mkdir()
            self.assertEqual(handoff.next_make_dir_name("Codex 课 口播", d), "10-Codex课口播")


class TestWorkspaceAndIp(unittest.TestCase):
    def test_checklist(self) -> None:
        st = workspace.parse_checklist("- [ ] 甲 **重点**\n- [x] 乙\n  * [ ] 丙\n")
        self.assertEqual((st["open"], st["done"]), (2, 1))
        self.assertEqual(st["items"], ["甲 重点", "丙"])

    def test_resolve_doc_only_registered(self) -> None:
        with self.assertRaises(ValueError):
            workspace.resolve_doc("archive", "../../etc/passwd")
        with self.assertRaises(KeyError):
            workspace.resolve_doc("不存在", "")

    def test_ip_plan_and_state(self) -> None:
        plan = ip.parse_ip_plan(PLAN)
        self.assertEqual((plan["todos"]["open"], plan["todos"]["done"]), (1, 1))
        self.assertEqual([q["title"] for q in plan["open_questions"]], ["那面旗", "事业是什么"])
        self.assertEqual([g["closed"] for g in plan["data_gaps"]], [False, True])
        self.assertTrue(plan["recent_changes"][0].startswith("- **2026-11-27"))

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(ip, "IP_STATE_FILE", Path(tmp) / "ip.json"), \
                mock.patch.object(ip, "STATE_DIR", Path(tmp)):
                ip.save_month("2026-12", {"income": "3000", "tickets": ""}, "第一个月")
                ip.save_month("2026-12", {"income": "4500.5"})  # 同月覆盖
                ip.add_journal("今天想明白了")
                with self.assertRaises(ValueError):
                    ip.save_month("2026/12", {})
                with self.assertRaises(ValueError):
                    ip.save_month("2026-11", {"income": "很多"})
                plan_file = Path(tmp) / "plan.md"
                plan_file.write_text(PLAN, encoding="utf-8")
                board = ip.get_ip_board(plan_file)
        self.assertEqual(board["months"][0]["income"], 4500.5)
        self.assertIsNone(board["months"][0]["tickets"])
        self.assertEqual(board["journal"][0]["text"], "今天想明白了")
        self.assertTrue(board["plan"]["ok"])


class TestScripts(unittest.TestCase):
    def test_library_scan_guard_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v = root / "vr" / "works" / "map" / "video"
            v.mkdir(parents=True)
            (root / "vr" / "works" / "README.md").write_text("| [北京地图](map/) |", encoding="utf-8")
            (v / "提词器脚本.md").write_text("旧版", encoding="utf-8")
            (v / "北京地图_录屏_提词器.txt").write_text("〔点海淀〕\n正文", encoding="utf-8")
            (v / "北京地图_录屏_提词器_自由版.txt").write_text("〔〕", encoding="utf-8")
            (root / "vr" / "skills").mkdir()
            (root / "vr" / "skills" / "口播.md").write_text("规则", encoding="utf-8")  # skill 不算脚本
            (root / "vr" / "notes.md").write_text("无关", encoding="utf-8")
            projects = [{"id": "vr", "name": "VR", "path": "vr", "works": True}]
            with mock.patch.object(scripts, "load_projects", return_value=projects), \
                mock.patch.object(scripts, "project_path", lambda p: root / p["path"]), \
                mock.patch.object(scripts, "CODE_ROOT", root):
                items = scripts.list_scripts(fresh=True)
                self.assertEqual({i["name"] for i in items},
                                 {"提词器脚本.md", "北京地图_录屏_提词器.txt", "北京地图_录屏_提词器_自由版.txt"})
                self.assertTrue(all(i["topic"] == "北京地图" for i in items))
                self.assertTrue(next(i for i in items if i["name"].endswith("提词器.txt"))["has_cues"])
                order = scripts.scripts_for([v])
                self.assertTrue(order[0].endswith("北京地图_录屏_提词器.txt"))  # 〔〕提词器优先，自由版和 md 靠后
                with self.assertRaises(ValueError):
                    scripts.resolve_script("vr/notes.md")
                self.assertEqual(scripts.resolve_script(order[0]), root / order[0])
        self.assertEqual(scripts.convert_dir_for("圣诞树 2026（30 秒 / 60 秒）").name, "圣诞树2026")


class TestToday(unittest.TestCase):
    def test_parse_date_cells(self) -> None:
        d = date(2026, 12, 2)
        p = today.parse_date_cell
        self.assertEqual(p("12/1–5", d), (date(2026, 12, 1), date(2026, 12, 5)))
        self.assertEqual(p("11/30–12/1", d), (date(2026, 11, 30), date(2026, 12, 1)))
        self.assertEqual(p("12/1 这周", d), (date(2026, 12, 1), date(2026, 12, 7)))
        self.assertEqual(p("**12/15**", d), (date(2026, 12, 15), date(2026, 12, 15)))
        self.assertEqual(p("每天", d), (d, d))
        self.assertEqual(p("1/3", date(2026, 12, 20)), (date(2027, 1, 3), date(2027, 1, 3)))
        self.assertIsNone(p("—", d))

    def test_build_today_from_registered_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "p"
            (proj / "docs").mkdir(parents=True)
            (proj / "计划.md").write_text(
                "## 日程\n| 日期 | 做什么 |\n|---|---|\n| 12/1–5 | 拍圣诞树 |\n| 12/4 | 发账本 |\n"
                "| 11/20 | 很早的事 |\n| 11/30 | 刚过的事 |\n", encoding="utf-8")
            (proj / "清单.md").write_text("- [ ] 部署\n- [x] 已做\n", encoding="utf-8")
            (proj / "docs" / "脚本.md").write_text("# 脚本", encoding="utf-8")
            make = root / "制作"
            (make / "01-别的").mkdir(parents=True)
            projects = [{"id": "p", "name": "项目P", "path": "p", "checklist": "清单.md",
                         "schedules": [{"file": "计划.md", "section": "日程"}],
                         "videos": [{"title": "圣诞树", "script": "docs/脚本.md", "match": ["圣诞树"]}]}]
            with mock.patch.object(today, "load_projects", return_value=projects), \
                mock.patch.object(today, "project_path", lambda p: root / p["path"]), \
                mock.patch.object(today, "STARVIDEO_MAKE_DIR", make), \
                mock.patch.object(today, "TODAY_STATE", root / "today.json"), \
                mock.patch.object(today, "STATE_DIR", root):
                t = today.build_today(date(2026, 12, 2))
                kinds = {i["text"]: i["kind"] for i in t["items"]}
                self.assertEqual(kinds["拍圣诞树"], "计划")
                self.assertEqual(kinds["发账本"], "马上到")
                self.assertEqual(kinds["刚过的事"], "刚过期")
                self.assertNotIn("很早的事", kinds)
                self.assertEqual(kinds["部署"], "清单")
                self.assertIn("还没拍", kinds.values())
                self.assertEqual(t["picks"][0]["text"], "拍圣诞树")
                today.mark_done(t["picks"][0]["id"])
                t2 = today.build_today(date(2026, 12, 2))
                self.assertNotEqual(t2["picks"][0]["text"], "拍圣诞树")
                (make / "02-圣诞树").mkdir()  # 建了制作目录就不算没拍
                self.assertNotIn("还没拍", {i["kind"] for i in today.build_today(date(2026, 12, 2))["items"]})


if __name__ == "__main__":
    unittest.main()


class TestScriptBackground(unittest.TestCase):
    def test_work_background_includes_readme_article_devlog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "vr" / "works" / "map"
            (work / "video").mkdir(parents=True)
            (work / "article").mkdir()
            (work / "README.md").write_text("作品说明", encoding="utf-8")
            (work / "article" / "文章.md").write_text("公众号文章", encoding="utf-8")
            (work / "devlog.md").write_text("开发记录", encoding="utf-8")
            script = work / "video" / "map_录屏_提词器.txt"
            script.write_text("旧口播", encoding="utf-8")
            with mock.patch.object(scripts, "CODE_ROOT", root):
                bg = scripts.gather_background(script)
            texts = [t for _, t in bg]
            self.assertEqual(texts, ["作品说明", "公众号文章", "开发记录"])  # 旧口播本身不算背景


class TestScriptCleanup(unittest.TestCase):
    def test_keep_latest_moves_rest_to_trash(self) -> None:
        import os
        import time

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_dir = root / "vr" / "works" / "map" / "video"
            new_dir = root / "loop" / "outputs" / "脚本" / "北京地图"
            old_dir.mkdir(parents=True)
            new_dir.mkdir(parents=True)
            (root / "vr" / "works" / "README.md").write_text("| [北京地图](map/) |", encoding="utf-8")
            old = old_dir / "北京地图_录屏_提词器.txt"
            old.write_text("旧", encoding="utf-8")
            os.utime(old, (time.time() - 3600, time.time() - 3600))
            new = new_dir / "北京地图_录屏_提词器.txt"
            new.write_text("新", encoding="utf-8")
            (new_dir / ".北京地图_录屏.json").write_text("{}", encoding="utf-8")
            trash = root / "Trash"
            projects = [{"id": "vr", "name": "VR", "path": "vr", "works": True}, {"id": "loop", "name": "台", "path": "loop"}]
            with mock.patch.object(scripts, "load_projects", return_value=projects), \
                mock.patch.object(scripts, "project_path", lambda p: root / p["path"]), \
                mock.patch.object(scripts, "CODE_ROOT", root), \
                mock.patch.object(scripts, "TRASH", trash):
                plan = scripts.cleanup_topic("北京地图")
                self.assertEqual(plan["keep"], ["loop/outputs/脚本/北京地图/北京地图_录屏_提词器.txt"])
                self.assertEqual(plan["drop"], ["vr/works/map/video/北京地图_录屏_提词器.txt"])
                self.assertTrue(old.exists())  # 只是预览，不动
                scripts.cleanup_topic("北京地图", dry_run=False)
                self.assertFalse(old.exists())
                self.assertTrue((trash / "北京地图_录屏_提词器.txt").exists())  # 在废纸篓里，能放回去
                self.assertTrue(new.exists())
            with self.assertRaises(ValueError):
                scripts.trash_script("xmas-2026/docs/短视频脚本.md")  # 有标题和话题标签的文件不删
