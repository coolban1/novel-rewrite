"""标准库回归测试；所有写入都在TemporaryDirectory，不触及正式正文或账本。"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
import compile_brief
import commit_chapter
from framework import (PLAN_FIELDS, REVIEW_AREAS, select_window, select_facts, compact_threads,
                       compact_resources, progression_warnings, receipt_inputs, review_errors,
                       warning_key, digest, source_fingerprints)
from state_engine import apply_delta
from submission import STATE_FILES, inspect_submission, load_states
from migrate_framework_v3 import migrate


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class RulesTests(unittest.TestCase):
    def test_window_expired(self):
        with self.assertRaisesRegex(ValueError, "过期"):
            select_window({"current_window": {"relative_days": [0, 6], "stage": [1], "main_line": "找车"}}, 70, 35, 1)

    def test_window_stage_mismatch(self):
        with self.assertRaisesRegex(ValueError, "阶段"):
            select_window({"current_window": {"relative_days": [33, 35], "stage": [1], "main_line": "找车"}}, 70, 35, 3)

    def test_fact_cap_and_explicit_retained(self):
        facts = [{"id": f"k{i:03d}", "status": "active", "tags": ["lu_heng", "yard"]} for i in range(120)]
        result = select_facts(facts, ["k000"], ["lu_heng"], ["yard"], [])
        self.assertEqual(len(result), 12)
        self.assertEqual(result[0]["id"], "k000")
        self.assertIn("k119", [x["id"] for x in result])

    def test_protagonist_tag_not_enough(self):
        self.assertEqual(select_facts([{"id": "k001", "status": "active", "tags": ["lu_heng"]}], [], ["lu_heng"], [], []), [])

    def test_retired_explicit_rejected(self):
        with self.assertRaisesRegex(ValueError, "失效"):
            select_facts([{"id": "k001", "status": "retired"}], ["k001"], [], [], [])

    def test_explicit_over_cap_not_silently_dropped(self):
        facts = [{"id": str(i), "status": "active"} for i in range(13)]
        with self.assertRaisesRegex(ValueError, "超过"):
            select_facts(facts, [x["id"] for x in facts], [], [], [])

    def test_thread_plan_not_command(self):
        item = {"id": "t", "status": "open", "question": "找车", "next_allowed": "只能等待", "progress": list(range(10))}
        result = compact_threads([item], ["t"])[0]
        self.assertNotIn("next_allowed", result)
        self.assertEqual(result["progress"], [7, 8, 9])
        self.assertEqual(compact_threads([item], []), [])

    def test_closed_thread_rejected(self):
        with self.assertRaises(ValueError):
            compact_threads([{"id": "t", "status": "resolved"}], ["t"])

    def test_resource_scope(self):
        data = {"inventories": {"a": {"owner": "lu", "location": "home"}, "b": {"owner": "other", "location": "far"}},
                "vehicles": {"bike": {"owner": "lu", "location": "home"}, "truck": {"owner": "other", "location": "far"}}}
        result = compact_resources(data, ["lu"], ["home"], [], [])
        self.assertEqual(set(result["inventories"]), {"a"})
        self.assertEqual(set(result["vehicles"]), {"bike"})

    def test_ending_policy_not_any_last_two(self):
        brief = {"end_hook_type": "信息反转"}
        self.assertEqual(progression_warnings(brief, {"chapters": [{"ending_type": "信息反转"}, {"ending_type": "具体损失"}]}), [])
        self.assertEqual(progression_warnings(brief, {"chapters": [{"ending_type": "信息反转"}] * 2})[0]["code"], "ending_type_repeat")

    def test_action_loop_independent_of_ending_labels(self):
        recent = {"chapters": [{"ending_type": "信息反转", "action_pattern": "问完回家"}, {"ending_type": "具体损失", "action_pattern": "问完回家"}]}
        warnings = progression_warnings({"end_hook_type": "未完成动作", "progress_contract": {"action_pattern": "问完回家"}}, recent)
        self.assertEqual(warnings[0]["code"], "action_loop")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel_framework_test_")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "rules").mkdir()
        shutil.copy2(PROJECT / "rules/constraints.json", self.root / "rules/constraints.json")
        world = {"collapse_stages": [{"id": 0}, {"id": 1}], "rule_scope": {"early_stages": "仍有正常供电"}}
        current = {"last_committed_chapter": 0, "last_confirmed_chapter": 0, "next_chapter": 1,
                   "world_stage": 1, "story_clock": {"relative_day": 35, "minute_of_day": 600, "display": "上午十点"},
                   "review_gate": {"status": "clear", "continue_writing_allowed": True}, "location": "home",
                   "knowledge_refs": ["k001"], "character_locations": {"lu_heng": "home"}, "relationships": {}, "health": {}}
        self.documents = {
            "canon/world.json": world, "canon/infection.json": {}, "canon/infrastructure.json": {"by_stage": {"1": {"power": "正常"}}},
            "canon/characters.json": {"characters": [{"id": "lu_heng", "name": "陆衡", "age": 24,
                                                        "stable_traits": ["好色，但不露声色"]}, {"id": "child", "name": "孩子", "age": 5}]},
            "canon/locations.json": {"locations": [{"id": "home", "name": "住处"}, {"id": "yard", "name": "货场"}]},
            "state/current.json": current,
            "state/knowledge.json": {"facts": [{"id": "k001", "statement": "家里有电", "status": "active", "tags": ["home"]}]},
            "state/open_threads.json": {"threads": [{"id": "t_car", "topic": "transport", "question": "找车", "status": "open"}]},
            "state/resources.json": {"inventories": {"lu_heng": {"owner": "lu_heng", "location": "home", "items": {"米": {"quantity": 22, "unit": "斤"}}}},
                                     "vehicles": {"bike": {"owner": "lu_heng", "location": "home", "type": "e_bike", "charge": {"amount": 0, "capacity": 4, "unit": "格"}}}},
            "state/character_arcs.json": {"characters": {}}, "state/recent_style.json": {"chapters": []}, "state/event_history.json": {"uses": []},
            "planning/rolling_outline.json": {"current_window": {"start_chapter": 1, "relative_days": [33, 35], "stage": [1], "main_line": "找到车"}},
            "generators/events.json": {"events": []},
        }
        for name, document in self.documents.items():
            write_json(self.root / name, document)
        (self.root / "state/timeline.jsonl").write_text("", encoding="utf-8")
        self.argv = ["compile_brief.py", "--chapter", "1", "--title", "测试", "--time", "十点", "--location", "住处",
                     "--goal", "找车", "--character-goal", "取得承诺", "--conflict", "价格", "--result-boundary", "现场核实",
                     "--story-function", "确定交通", "--turning-point", "得到承诺", "--cost", "一次车费", "--end-hook-type", "具体损失",
                     "--action-pattern", "谈判取得承诺", "--thread-id", "t_car"]
        for field in PLAN_FIELDS:
            self.argv.extend(["--" + field.replace("_", "-"), field + "：测试条件"])
        self.compile()
        self.brief_path = self.root / "briefs/ch001.json"
        self.delta_path = self.root / "briefs/ch001-delta.json"
        self.brief = json.loads(self.brief_path.read_text(encoding="utf-8"))
        self.quote = "陆衡把钥匙放在桌上，接通电源，再核对约好的时间。"
        paragraphs = [f"纸盒上标着编号{i}，他看过封口的字迹，把空盒移到墙边，让出通往窗台的窄道。" for i in range(100)]
        self.body = "第001章 测试\n\n" + self.quote + "\n\n" + "\n\n".join(paragraphs) + "\n"
        self.chapter_path = self.root / "正文/第001章（测试）.md"
        self.chapter_path.parent.mkdir()
        self.chapter_path.write_text(self.body, encoding="utf-8")
        self.delta = json.loads(self.delta_path.read_text(encoding="utf-8"))
        self.delta.update({"event_summary": "测试用明确完成的行动", "consequences": ["取得承诺"],
                           "state_patch": {"story_clock": {"relative_day": 35, "minute_of_day": 620, "display": "十点二十"}, "location": "home"},
                           "state_evidence": {"story_clock": [self.quote]},
                           "style_record": {"scene_type": "交涉", "conflict_source": "价格", "ending_type": "具体损失",
                                            "action_pattern": "谈判取得承诺", "choice_change": "可使用车辆"}})
        write_json(self.delta_path, self.delta)
        self.states = load_states(self.root)
        self.review_path = self.root / "reports/ch001-review.json"

    def compile(self, extra=None):
        with patch.object(compile_brief, "ROOT", self.root), patch.object(sys, "argv", self.argv + (extra or [])), contextlib.redirect_stdout(io.StringIO()):
            compile_brief.main()

    def inspect(self, require=False):
        return inspect_submission(self.root, self.chapter_path, self.brief_path, self.delta_path,
                                  self.review_path if self.review_path.exists() else None, require)

    def review(self):
        validation = self.inspect()["validation"]
        receipt = {"schema_version": 3, "chapter": 1,
                   "inputs": receipt_inputs(self.chapter_path, self.brief_path, self.delta_path),
                   "areas": {area: {"verdict": "pass", "reason": "仅用于测试证据机制的合成样本", "evidence": [self.quote]} for area in REVIEW_AREAS},
                   "warnings": {warning_key(item): {"disposition": "accepted_with_reason", "reason": "合成测试文本的有意重复"}
                                for item in validation["issues"] if item["level"] == "warning"}}
        write_json(self.review_path, receipt)
        return receipt

    def test_personality_without_adult_metadata(self):
        self.assertFalse(self.brief["adult_scene"])
        self.assertNotIn("relationship_metadata", self.brief["compiled_context"])
        self.assertIn("好色", self.brief["compiled_context"]["relevant_characters"][0]["stable_traits"][0])

    def test_child_cannot_enter_adult_payload(self):
        with self.assertRaisesRegex(SystemExit, "成年"):
            self.compile(["--force", "--characters", "lu_heng,child", "--scene-type", "adult_relationship", "--adult-character", "child"])

    def test_force_preserves_old_package(self):
        old_hash = digest(self.brief_path)
        self.compile(["--force"])
        backups = list((self.root / "archive").glob("brief_revisions_*/ch001.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(digest(backups[0]), old_hash)
        self.assertNotEqual(digest(self.brief_path), old_hash)

    def test_delta_version_mismatch(self):
        self.delta["brief_revision_id"] = "old"
        with self.assertRaisesRegex(ValueError, "版本"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_false_gate_independent_of_status_name(self):
        self.states["current"]["review_gate"] = {"status": "repair_needed", "continue_writing_allowed": False}
        with self.assertRaisesRegex(ValueError, "门禁"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_no_input_mutation(self):
        states, delta = deepcopy(self.states), deepcopy(self.delta)
        apply_delta(self.states, self.brief, self.delta, self.body)
        self.assertEqual(self.states, states)
        self.assertEqual(self.delta, delta)

    def test_resource_underflow(self):
        self.delta["resource_changes"] = [{"op": "adjust", "inventory_id": "lu_heng", "item_id": "米", "delta": -30, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "负"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_resource_nan(self):
        self.delta["resource_changes"] = [{"op": "adjust", "inventory_id": "lu_heng", "item_id": "米", "delta": float("nan"), "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "有限"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_vehicle_in_same_transaction(self):
        self.delta["vehicle_changes"] = [{"op": "update", "vehicle_id": "bike", "patch": {"charge": {"amount": 2}}, "evidence": [self.quote]}]
        result = apply_delta(self.states, self.brief, self.delta, self.body)
        self.assertEqual(result["resources"]["vehicles"]["bike"]["charge"]["amount"], 2)
        self.assertEqual(self.states["resources"]["vehicles"]["bike"]["charge"]["amount"], 0)

    def test_vehicle_over_capacity(self):
        self.delta["vehicle_changes"] = [{"op": "update", "vehicle_id": "bike", "patch": {"charge": {"amount": 5}}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "越界"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_fake_knowledge_evidence(self):
        self.delta["knowledge_changes"] = [{"op": "upsert", "fact": {"id": "new", "statement": "车主在场", "kind": "observation", "known_by": ["lu_heng"]}, "evidence": ["正文没有的预定情节"]}]
        with self.assertRaisesRegex(ValueError, "证据不在"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_upsert_existing_shared_behavior(self):
        self.delta["knowledge_changes"] = [{"op": "upsert", "fact": {"id": "k001", "statement": "已补电", "kind": "observation", "known_by": ["lu_heng"]}, "evidence": [self.quote]}]
        result = apply_delta(self.states, self.brief, self.delta, self.body)
        self.assertEqual(len(result["knowledge"]["facts"]), 1)
        self.assertEqual(result["knowledge"]["facts"][0]["source_chapter"], 1)

    def test_plans_cannot_be_facts(self):
        self.delta["knowledge_changes"] = [{"op": "upsert", "fact": {"id": "new", "statement": "明日成功", "kind": "planned", "known_by": ["lu_heng"]}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "计划"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_invalid_knowledge_status(self):
        self.delta["knowledge_changes"] = [{"op": "upsert", "fact": {"id": "new", "statement": "已观察", "kind": "observation", "known_by": ["lu_heng"], "status": "guessed"}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "知识状态非法"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_debut_cannot_be_invented(self):
        self.delta["character_canon_changes"] = [{"character_id": "child", "patch": {"first_appearance_chapter": 1}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "首次登场"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_action_label_must_match_actual_delta(self):
        self.delta["style_record"]["action_pattern"] = "又回家等待"
        with self.assertRaisesRegex(ValueError, "实际行动模式"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_thread_cannot_change_topic(self):
        self.delta["open_thread_changes"] = [{"op": "update", "id": "t_car", "patch": {"topic": "romance"}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "主题"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_no_character_rewrite_without_authority(self):
        self.delta["character_canon_changes"] = [{"character_id": "lu_heng", "patch": {"age": 25}, "evidence": [self.quote]}]
        with self.assertRaisesRegex(ValueError, "授权"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_stage_cannot_upgrade_silently(self):
        self.delta["state_patch"]["world_stage"] = 3
        with self.assertRaisesRegex(ValueError, "作者裁决"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_time_reversal(self):
        self.delta["state_patch"]["story_clock"]["minute_of_day"] = 500
        with self.assertRaisesRegex(ValueError, "倒退"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_dry_run_no_files_changed(self):
        before = {p: digest(p) for p in self.root.rglob("*") if p.is_file()}
        result = self.inspect()
        self.assertEqual(result["semantic_review"], "not_checked")
        self.assertEqual(before, {p: digest(p) for p in self.root.rglob("*") if p.is_file()})

    def test_missing_review_blocks_submission(self):
        with self.assertRaisesRegex(ValueError, "人工审查"):
            self.inspect(require=True)

    def test_review_evidence_and_version(self):
        self.review()
        self.assertEqual(self.inspect(require=True)["semantic_review"], "evidence_recorded")
        self.chapter_path.write_text(self.body + "他走到门口。\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "失效"):
            self.inspect(require=True)

    def test_review_cannot_skip_personality(self):
        receipt = self.review()
        receipt["areas"]["B"]["verdict"] = "not_applicable"
        self.assertTrue(any("不得跳过" in x for x in review_errors(receipt, receipt["inputs"], self.body, [])))

    def test_stale_fact_source(self):
        (self.root / "state/resources.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已变化"):
            self.inspect()

    def test_successful_commit_only_temp_project(self):
        self.review()
        result = self.inspect(require=True)
        history = commit_chapter.commit_files(self.root, result, self.chapter_path, self.brief_path, self.delta_path, self.review_path)
        self.assertTrue(history.is_dir())
        self.assertEqual(load_states(self.root)["current"]["next_chapter"], 2)
        self.assertFalse((self.root / "state/commit_in_progress.json").exists())

    def test_commit_failure_rolls_back(self):
        self.review()
        result = self.inspect(require=True)
        before = {self.root / name: digest(self.root / name) for name in [*STATE_FILES.values(), "state/timeline.jsonl"]}
        real_write = commit_chapter.atomic_write
        count = 0
        def fail_once(path, text):
            nonlocal count
            count += 1
            if count == 3:
                raise OSError("模拟磁盘写入故障")
            return real_write(path, text)
        with patch.object(commit_chapter, "atomic_write", side_effect=fail_once), self.assertRaises(OSError):
            commit_chapter.commit_files(self.root, result, self.chapter_path, self.brief_path, self.delta_path, self.review_path)
        self.assertEqual(before, {path: digest(path) for path in before})
        self.assertFalse((self.root / "state/commit_in_progress.json").exists())

    def test_legacy_pending_cannot_submit(self):
        self.brief["schema_version"] = 2
        write_json(self.brief_path, self.brief)
        with self.assertRaisesRegex(ValueError, "旧任务包"):
            self.inspect()

    def test_every_tenth_chapter_needs_rule_review(self):
        receipt = self.review()
        receipt["chapter"] = 10
        self.assertTrue(any("规则体检" in x for x in review_errors(receipt, receipt["inputs"], self.body, [])))
        receipt["rule_health_check"] = {"status": "reviewed", "summary": "测试：未发现待合并项"}
        self.assertEqual(review_errors(receipt, receipt["inputs"], self.body, []), [])

    def test_undisposed_warning_blocks_review(self):
        receipt = self.review()
        issue = {"level": "warning", "code": "action_loop", "message": "原地循环"}
        self.assertTrue(any("警告未处理" in x for x in review_errors(receipt, receipt["inputs"], self.body, [issue])))

    def test_planned_event_not_automatically_adopted(self):
        self.brief["major_event"] = {"id": 1, "scale": "major"}
        updated = apply_delta(self.states, self.brief, self.delta, self.body)
        self.assertEqual(updated["events"]["uses"], [])

    def test_state_change_requires_body_evidence(self):
        self.delta["state_evidence"] = {}
        with self.assertRaisesRegex(ValueError, "原句证据"):
            apply_delta(self.states, self.brief, self.delta, self.body)

    def test_changed_after_inspection_does_not_commit(self):
        self.review()
        result = self.inspect(require=True)
        self.chapter_path.write_text(self.body + "他关上了门。", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "待提交文件发生变化"):
            commit_chapter.commit_files(self.root, result, self.chapter_path, self.brief_path, self.delta_path, self.review_path)
        self.assertEqual(load_states(self.root)["current"]["next_chapter"], 1)

    def test_current_project_compilation_is_small_and_uses_current_window(self):
        current = json.loads((PROJECT / "state/current.json").read_text(encoding="utf-8"))
        if current["next_chapter"] != 70:
            self.skipTest("针对迁移时第70章的现场回归样本；正式进度已改变")
        argv = list(self.argv)
        argv[argv.index("--chapter") + 1] = "70"
        argv[argv.index("--thread-id") + 1] = "t_vehicle_exit"
        output = self.root / "live-smoke/ch070.json"
        argv += ["--characters", "lu_heng,lu_mother,yan_moli", "--location-id", "north_freight_yard", "--output", str(output)]
        with patch.object(compile_brief, "ROOT", PROJECT), patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            compile_brief.main()
        compiled = json.loads(output.read_text(encoding="utf-8"))
        context = compiled["compiled_context"]
        self.assertLessEqual(len(context["active_knowledge"]), 12)
        self.assertEqual(context["rolling_window"]["start_chapter"], 62)
        self.assertNotIn("relationship_metadata", context)
        self.assertTrue(any("好色" in s for s in context["relevant_characters"][0]["stable_traits"]))


class MigrationTests(unittest.TestCase):
    def test_preserves_facts_and_progress_without_new_plot(self):
        outline = {"current_window": {"relative_days": [0, 6]}, "next_window_plan": {"relative_days": [33, 35], "main_line": "找车", "chapter_functions": ["五口人吃水"]}}
        threads = {"threads": [{"id": "t001_outbreak_rumor", "opened_in": 1, "question": "疫情", "summary": "原交涉事实", "progress": [{"chapter": 69, "note": "原进展"}]}]}
        current = {"story_clock": {"relative_day": 35}, "relationships": {}}
        places = {"locations": [{"id": "north_freight_yard", "facts": ["有人留守"]}]}
        before = deepcopy((outline, threads, current, places))
        new_outline, new_threads = migrate(outline, threads, current, places)
        self.assertEqual((outline, threads, current, places), before)
        self.assertEqual(new_threads["threads"][1]["summary"], "原交涉事实")
        self.assertEqual(new_threads["threads"][0]["legacy_progress"], threads["threads"][0]["progress"])
        self.assertEqual(new_threads["threads"][0]["progress"], [])
        self.assertEqual(migrate(new_outline, new_threads, current, places), (new_outline, new_threads))

    def test_migration_cannot_invent_window(self):
        with self.assertRaisesRegex(ValueError, "不能猜测"):
            migrate({"current_window": {}, "next_window_plan": {}}, {}, {"story_clock": {"relative_day": 35}}, {})


if __name__ == "__main__":
    unittest.main()
