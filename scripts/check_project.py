#!/usr/bin/env python3
"""检查项目结构、账本引用、章节连续性和关键不变量。"""

from __future__ import annotations

import json
from pathlib import Path
from framework import select_window, stale_sources, digest


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "AGENTS.md",
    "canon/world.json", "canon/infection.json", "canon/infrastructure.json", "canon/locations.json",
    "canon/characters.json", "canon/relationship_metadata.json",
    "rules/style.md", "rules/deepseek_writing_method.md", "rules/constraints.json", "rules/adult_relationships.md",
    "state/current.json", "state/knowledge.json", "state/open_threads.json", "state/resources.json",
    "state/character_arcs.json", "state/recent_style.json", "state/event_history.json", "state/reproductive_ledger.json",
    "planning/rolling_outline.json",
    "generators/events.json", "generators/event_rules.json", "generators/character_rules.json",
    "scripts/generate_character.py", "scripts/draw_event.py", "scripts/compile_brief.py",
    "scripts/validate_chapter.py", "scripts/commit_chapter.py",
    "scripts/draft_check.py", "scripts/delta_check.py",
    "scripts/framework.py", "scripts/state_engine.py", "scripts/submission.py",
    "scripts/review_chapter.py", "scripts/revision_plan.py", "rules/framework.md",
]


def unique_ids(items: list[dict], label: str, errors: list[str]) -> set:
    values = [item.get("id") for item in items]
    if None in values:
        errors.append(f"{label}存在缺少id的条目")
    if len(values) != len(set(values)):
        errors.append(f"{label}存在重复id")
    return set(values)


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    if (ROOT / "state/commit_in_progress.json").exists():
        errors.append("存在未完成提交事务，须核实备份恢复后再继续")
    for relative in REQUIRED:
        if not (ROOT / relative).exists():
            errors.append(f"缺少文件：{relative}")

    json_files = [path for path in ROOT.rglob("*.json") if not {"archive", "history", "__pycache__"}.intersection(path.parts)]
    loaded: dict[str, dict] = {}
    for path in json_files:
        try:
            loaded[path.relative_to(ROOT).as_posix()] = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"JSON无效：{path.relative_to(ROOT)}：{exc}")

    current = loaded.get("state/current.json", {})
    committed = current.get("last_committed_chapter")
    confirmed = current.get("last_confirmed_chapter")
    next_chapter = current.get("next_chapter")
    if not isinstance(committed, int) or committed < 0:
        errors.append("last_committed_chapter必须是非负整数")
    elif next_chapter != committed + 1:
        errors.append("next_chapter必须等于last_committed_chapter加1")
    if not isinstance(confirmed, int) or not isinstance(committed, int) or not 0 <= confirmed <= committed:
        errors.append("last_confirmed_chapter必须位于0和last_committed_chapter之间")
    gate = current.get("review_gate", {})
    if gate.get("status") == "pending_user_review" and gate.get("continue_writing_allowed") is not False:
        errors.append("待审稿状态必须禁止继续写作")
    if gate.get("status") == "approved" and confirmed != committed:
        errors.append("审稿门禁已通过时，confirmed应等于committed")

    clock = current.get("story_clock", {})
    if not isinstance(clock.get("relative_day"), int) or not isinstance(clock.get("minute_of_day"), int) or not 0 <= clock.get("minute_of_day", -1) <= 1439:
        errors.append("story_clock格式非法")
    else:
        try:
            select_window(loaded.get("planning/rolling_outline.json", {}), next_chapter, clock["relative_day"], current["world_stage"])
        except (ValueError, KeyError, TypeError) as exc:
            errors.append("当前大纲：" + str(exc))

    characters = loaded.get("canon/characters.json", {}).get("characters", [])
    character_ids = unique_ids(characters, "人物正典", errors)
    for character_id in ["lu_heng", "lu_mother", "yan_moli", "jiang_xinyan", "sun_zhiqiang", "jiang_spouse"]:
        if character_id not in character_ids:
            errors.append(f"缺少人物：{character_id}")
    for character in characters:
        for forbidden_dynamic in ["intimacy_ledger", "entry_state", "protagonist_aesthetic_tier", "adult_preferences_summary"]:
            if forbidden_dynamic in character:
                errors.append(f"动态或按需字段不应留在普通人物正典：{character.get('id')}.{forbidden_dynamic}")

    location_ids = unique_ids(loaded.get("canon/locations.json", {}).get("locations", []), "地点正典", errors)
    if current.get("location") not in location_ids:
        errors.append("current.location没有对应地点ID")
    for character_id, location_id in current.get("character_locations", {}).items():
        if character_id not in character_ids:
            errors.append(f"current.character_locations引用未知人物：{character_id}")
        if location_id not in location_ids:
            errors.append(f"current.character_locations引用未知地点：{location_id}")

    facts = loaded.get("state/knowledge.json", {}).get("facts", [])
    fact_ids = unique_ids(facts, "知识账本", errors)
    for fact in facts:
        if fact.get("status") not in {"active", "retired"}:
            errors.append(f"知识账本事实status非法：{fact.get('id')}")
    active_ids = [item["id"] for item in facts if item.get("status", "active") == "active"]
    if isinstance(committed, int) and committed >= 1 and active_ids and not current.get("knowledge_refs"):
        errors.append("知识管线失效：knowledge.json存在active事实但current.knowledge_refs为空")
    missing_fact_refs = [item for item in current.get("knowledge_refs", []) if item not in fact_ids]
    if missing_fact_refs:
        errors.append("current引用未知知识：" + ", ".join(missing_fact_refs))
    if set(current.get("knowledge_refs", [])) != set(active_ids):
        errors.append("current知识索引与全部active事实不一致")

    threads = loaded.get("state/open_threads.json", {}).get("threads", [])
    unique_ids(threads, "未决线索", errors)
    if any(item.get("status") not in {"open", "resolved"} for item in threads):
        errors.append("未决线索status非法")

    resources = loaded.get("state/resources.json", {})
    for vehicle_id, vehicle in resources.get("vehicles", {}).items():
        if vehicle.get("location") not in location_ids:
            errors.append(f"车辆{vehicle_id}引用未知地点")
    for inventory_id, inventory in resources.get("inventories", {}).items():
        if inventory.get("location") not in location_ids:
            errors.append(f"资源账本{inventory_id}引用未知地点")
        for item_id, item in inventory.get("items", {}).items():
            if not isinstance(item.get("quantity"), (int, float)) or item["quantity"] < 0:
                errors.append(f"物资数量非法：{inventory_id}/{item_id}")

    relationship_profiles = loaded.get("canon/relationship_metadata.json", {}).get("profiles", {})
    if any(item not in character_ids for item in relationship_profiles):
        errors.append("关系元数据引用未知人物")
    reproductive_characters = loaded.get("state/reproductive_ledger.json", {}).get("characters", {})
    if any(item not in character_ids for item in reproductive_characters):
        errors.append("生育账本引用未知人物")

    events = loaded.get("generators/events.json", {}).get("events", [])
    event_ids = [item.get("id") for item in events]
    if event_ids != list(range(1, len(events) + 1)):
        errors.append("事件ID必须从1开始连续且唯一")
    if any(item.get("scale") not in {"major", "ambient"} for item in events):
        errors.append("事件scale存在非法值")
    if any(item.get("severity") not in {"low", "medium", "high"} for item in events):
        errors.append("事件severity存在非法值")
    if any(item.get("min_stage") not in {0, 1, 2, 3} for item in events):
        errors.append("事件min_stage存在非法值")
    if any(item.get("max_stage", 3) < item.get("min_stage", 0) for item in events):
        errors.append("事件max_stage早于min_stage")
    event_history = loaded.get("state/event_history.json", {}).get("uses", [])
    if any(item.get("event_id") not in set(event_ids) for item in event_history):
        errors.append("事件使用历史引用未知事件")

    active_chapters = sorted((ROOT / "正文").glob("第*.md"))
    chapter_numbers: list[int] = []
    for path in active_chapters:
        try:
            chapter_numbers.append(int(path.name[1:4]))
        except ValueError:
            errors.append(f"章节文件名格式非法：{path.name}")
    if isinstance(committed, int):
        committed_numbers = list(range(1, committed + 1))
        allowed_sequences = [committed_numbers, committed_numbers + [committed + 1]]
        if chapter_numbers not in allowed_sequences:
            errors.append(
                f"正文章号不连续或待确认稿超过一章：实际{chapter_numbers}，"
                f"允许{committed_numbers}或{committed_numbers + [committed + 1]}"
            )
        for number in committed_numbers:
            for relative in [f"briefs/ch{number:03d}.json", f"briefs/ch{number:03d}-delta.json"]:
                if not (ROOT / relative).exists():
                    errors.append(f"已提交章节缺少配套文件：{relative}")
        if chapter_numbers == committed_numbers + [committed + 1]:
            pending_number = committed + 1
            for relative in [f"briefs/ch{pending_number:03d}.json", f"briefs/ch{pending_number:03d}-delta.json"]:
                if not (ROOT / relative).exists():
                    errors.append(f"待确认章节缺少配套文件：{relative}")
            pending_brief = loaded.get(f"briefs/ch{pending_number:03d}.json", {})
            if pending_brief.get("schema_version", 0) < 3:
                warnings.append(f"待确认第{pending_number:03d}章是旧版任务包，须重编和语义复审后才能提交；正文保留")
            else:
                changed = stale_sources(ROOT, pending_brief)
                if changed:
                    warnings.append("待确认任务包来源已变，须重编：" + ", ".join(changed))

    timeline_entries: list[dict] = []
    timeline_path = ROOT / "state" / "timeline.jsonl"
    if timeline_path.exists():
        for line_number, line in enumerate(timeline_path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                timeline_entries.append(json.loads(line))
            except json.JSONDecodeError as exc:
                errors.append(f"时间线第{line_number}行无效：{exc}")
    if isinstance(committed, int) and [item.get("chapter") for item in timeline_entries] != list(range(1, committed + 1)):
        errors.append("时间线章号与last_committed_chapter不连续")
    for entry in timeline_entries:
        hashes = entry.get("source_hashes", {})
        if not hashes:
            continue  # 旧稿不追溯伪造审查签名。
        number = entry["chapter"]
        candidates = list((ROOT / "正文").glob(f"第{number:03d}章*.md"))
        paths = {"brief": ROOT / f"briefs/ch{number:03d}.json", "delta": ROOT / f"briefs/ch{number:03d}-delta.json",
                 "review": ROOT / f"reports/ch{number:03d}-review.json"}
        if len(candidates) == 1:
            paths["chapter"] = candidates[0]
        for key, expected in hashes.items():
            path = paths.get(key)
            if path is None or not path.exists() or digest(path) != expected:
                errors.append(f"已提交第{number:03d}章的{key}发生未同步修订；按修订流程重算")

    if not (ROOT / "archive" / "2026-08-10_重写前").exists():
        errors.append("找不到可恢复旧稿归档")

    result = {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "scope": "结构与版本完整性；不代表待确认章节剧情合格",
        "json_files_checked": len(json_files),
        "events_checked": len(events),
        "active_chapters": len(active_chapters),
        "last_committed_chapter": committed,
        "last_confirmed_chapter": confirmed,
        "review_gate": gate.get("status"),
        "pending_chapter": committed + 1 if isinstance(committed, int) and chapter_numbers == list(range(1, committed + 2)) else None,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
