#!/usr/bin/env python3
"""把项目账本编译成面向单章的精简任务包，不修改正式状态。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from datetime import datetime
from uuid import uuid4
import shutil

from framework import (FRAMEWORK_VERSION, PLAN_FIELDS, select_window, select_facts,
                       compact_threads, compact_resources, source_fingerprints)


ROOT = Path(__file__).resolve().parents[1]


def load_json(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def load_recent_timeline(limit: int = 3) -> list[dict]:
    path = ROOT / "state" / "timeline.jsonl"
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return entries[-limit:]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="编译单章任务包，不写正文、不修改状态")
    parser.add_argument("--chapter", type=int, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--time", required=True, help="供正文使用的时间描述")
    parser.add_argument("--start-day", type=int, help="相对爆发日；省略则沿用当前日")
    parser.add_argument("--start-minute", type=int, help="当天分钟数，0至1439；省略则沿用当前时刻")
    parser.add_argument("--location", required=True, help="供正文使用的地点描述")
    parser.add_argument("--location-id", action="append", default=[], help="canon/locations.json中的地点ID，可重复")
    parser.add_argument("--goal", required=True, help="本章场景目标")
    parser.add_argument("--character-goal", required=True, help="视角人物想得到什么")
    parser.add_argument("--conflict", required=True, help="本章主要阻力")
    parser.add_argument("--result-boundary", required=True, help="事实与能力边界，不得仅为拖延禁止本章取得结果")
    parser.add_argument("--story-function", required=True, help="本章对全书唯一的功能")
    parser.add_argument("--turning-point", required=True, help="场景中迫使人物调整行动的转折")
    parser.add_argument("--cost", required=True, help="实际所得、代价或关系/选择后果，不要求每章损失")
    parser.add_argument("--end-hook-type", required=True, choices=["未完成动作", "具体损失", "对话打断", "信息反转", "物件变化", "选择未决"])
    parser.add_argument("--viewpoint", default="lu_heng")
    parser.add_argument("--characters", default="lu_heng", help="逗号分隔的人物ID")
    parser.add_argument("--debut-character", action="append", default=[], help="本章获准正式登场的人物ID")
    parser.add_argument("--thread-id", action="append", default=[], help="本章允许推进的未决线索ID")
    parser.add_argument("--knowledge-id", action="append", default=[], help="本章必须加载的知识事实ID")
    parser.add_argument("--inventory-id", action="append", default=[], help="额外需要的物资账本ID")
    parser.add_argument("--vehicle-id", action="append", default=[], help="额外需要的车辆ID")
    for field in PLAN_FIELDS:
        parser.add_argument("--" + field.replace("_", "-"), required=True, help="推进与人物因果检查：" + field)
    parser.add_argument("--action-pattern", required=True, help="实际行动模式；用于跨章复查，不是章末标签")
    parser.add_argument("--major-event-id", type=int)
    parser.add_argument("--ambient-event-id", type=int)
    parser.add_argument("--required-fact", action="append", default=[])
    parser.add_argument("--forbidden-outcome", action="append", default=[])
    parser.add_argument("--max-hours", type=float, default=6.0, help="普通章节最多6小时；超过6小时必须加 --authorized-long（作者明确授权）")
    parser.add_argument("--authorized-long", action="store_true", help="作者明确授权超6小时的章节（特殊场景，如跨天收束章）")
    parser.add_argument("--include-relationship-metadata", action="store_true", help="兼容旧写法：等价于 --scene-type adult_relationship")
    parser.add_argument("--scene-type", choices=["survival","combat","politics","relationship","adult_relationship"], default="survival", help="章节类型：只有 adult_relationship 才允许加载成人资料")
    parser.add_argument("--adult-character", action="append", default=[], help="成人场景涉及人物ID（可多次传）；只加载这些人物的成人字段")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--force", action="store_true", help="覆盖已存在的任务包；方案变更必须先归档旧版再加此参数")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if (ROOT / "state/commit_in_progress.json").exists():
        raise SystemExit("存在未完成提交事务，须恢复后再编译")
    state = load_json("state/current.json")
    world = load_json("canon/world.json")
    infection = load_json("canon/infection.json")
    infrastructure = load_json("canon/infrastructure.json")
    locations_doc = load_json("canon/locations.json")
    characters_doc = load_json("canon/characters.json")
    arcs_doc = load_json("state/character_arcs.json")
    knowledge_doc = load_json("state/knowledge.json")
    threads_doc = load_json("state/open_threads.json")
    resources = load_json("state/resources.json")
    recent_style = load_json("state/recent_style.json")
    rolling_outline = load_json("planning/rolling_outline.json")
    constraints = load_json("rules/constraints.json")
    events = load_json("generators/events.json")["events"]

    gate = state.get("review_gate", {})
    if gate.get("continue_writing_allowed") is False:
        raise SystemExit("当前存在待作者确认的草稿；先按短口令修改或确认，不能编译新章。")
    if args.chapter != state["next_chapter"]:
        raise SystemExit(f"章号不连续：当前状态要求第{state['next_chapter']:03d}章，不是第{args.chapter:03d}章")
    if args.max_hours <= 0:
        raise SystemExit("--max-hours 必须大于0")
    if args.max_hours > 6 and not args.authorized_long:
        raise SystemExit("普通章节最多6小时；超过6小时必须加 --authorized-long（作者明确授权），禁止用长时段容纳多个场景")

    current_clock = state["story_clock"]
    start_day = current_clock["relative_day"] if args.start_day is None else args.start_day
    start_minute = current_clock["minute_of_day"] if args.start_minute is None else args.start_minute
    if not 0 <= start_minute <= 1439:
        raise SystemExit("--start-minute 必须在0至1439之间")
    if (start_day, start_minute) < (current_clock["relative_day"], current_clock["minute_of_day"]):
        raise SystemExit("章节开始时间早于正式状态，时间不能倒退")
    try:
        active_window = select_window(rolling_outline, args.chapter, start_day, state["world_stage"])
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    character_ids = [item.strip() for item in args.characters.split(",") if item.strip()]
    if args.viewpoint not in character_ids:
        character_ids.insert(0, args.viewpoint)
    character_index = {item["id"]: item for item in characters_doc["characters"]}
    missing = [item for item in character_ids if item not in character_index]
    if missing:
        raise SystemExit(f"人物尚未进入正典：{', '.join(missing)}")
    bad_debuts = [item for item in args.debut_character if item not in character_ids]
    if bad_debuts:
        raise SystemExit("获准登场人物必须同时列入--characters：" + ", ".join(bad_debuts))
    selected_characters = [character_index[item] for item in character_ids]
    selected_arcs = {item: arcs_doc.get("characters", {}).get(item) for item in character_ids if arcs_doc.get("characters", {}).get(item)}

    event_index = {item["id"]: item for item in events}
    major_event = event_index.get(args.major_event_id) if args.major_event_id else None
    ambient_event = event_index.get(args.ambient_event_id) if args.ambient_event_id else None
    for event_id, event, expected_scale in [
        (args.major_event_id, major_event, "major"),
        (args.ambient_event_id, ambient_event, "ambient"),
    ]:
        if event_id and not event:
            raise SystemExit(f"不存在事件ID {event_id}")
        if event and event["scale"] != expected_scale:
            raise SystemExit(f"事件{event['id']}不是{expected_scale}")
        if event and event["min_stage"] > state["world_stage"]:
            raise SystemExit(f"事件{event['id']}至少需要阶段{event['min_stage']}，当前只有阶段{state['world_stage']}")
        if event and event.get("max_stage", 3) < state["world_stage"]:
            raise SystemExit(f"事件{event['id']}已不适用于当前阶段")

    fact_index = {item["id"]: item for item in knowledge_doc["facts"]}
    missing_facts = [item for item in args.knowledge_id if item not in fact_index]
    if missing_facts:
        raise SystemExit("不存在知识事实：" + ", ".join(missing_facts))
    try:
        selected_threads = compact_threads(threads_doc["threads"], args.thread_id)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    location_index = {item["id"]: item for item in locations_doc["locations"]}
    location_ids = list(dict.fromkeys(args.location_id + [state.get("location")]))
    if set(location_ids) - location_index.keys():
        raise SystemExit("本章地点ID不存在")
    selected_locations = [location_index[item] for item in dict.fromkeys(location_ids) if item in location_index]

    try:
        active_facts = select_facts(knowledge_doc["facts"], args.knowledge_id, character_ids, location_ids, args.thread_id)
        selected_resources = compact_resources(resources, character_ids, location_ids, args.inventory_id, args.vehicle_id)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    compact_state = {
        "last_committed_chapter": state["last_committed_chapter"],
        "story_clock": state["story_clock"],
        "world_stage": state["world_stage"],
        "location": state["location"],
        "character_locations": {key: value for key, value in state.get("character_locations", {}).items() if key in character_ids},
        "health": {key: value for key, value in state.get("health", {}).items() if key in character_ids},
        "relationships": {key: value for key, value in state.get("relationships", {}).items() if set(key.split("__")).issubset(character_ids)},
    }
    compact_rules = {
        "minimum_body_characters": constraints["chapter"]["minimum_body_characters"],
        "maximum_major_events": constraints["chapter"]["maximum_major_events"],
        "maximum_ambient_events": constraints["chapter"]["maximum_ambient_events"],
        "third_person_limited": constraints["chapter"]["third_person_limited"],
        "forbidden_time_skip_patterns": constraints["forbidden_time_skip_patterns"],
        "forbidden_legacy_terms": constraints["forbidden_legacy_terms"],
    }

    compiled_context = {
        "current_state": compact_state,
        "world_stage": world["collapse_stages"][state["world_stage"]],
        "infection_rules": infection,
        "infrastructure_default": infrastructure["by_stage"][str(state["world_stage"])],
        "relevant_characters": selected_characters,
        "character_arcs": selected_arcs,
        "relevant_locations": selected_locations,
        "active_knowledge": active_facts,
        "open_threads": selected_threads,
        "resources": selected_resources,
        "recent_timeline": load_recent_timeline(3),
        "recent_style": {"chapters": recent_style.get("chapters", [])[-3:]},
        "rolling_window": active_window,
        "stage_scope": world.get("rule_scope", {}),
        "hard_rules": compact_rules,
    }
    adult_scene = args.scene_type == "adult_relationship" or args.include_relationship_metadata
    adult_ids = list(dict.fromkeys(args.adult_character))
    if adult_scene and (not adult_ids or not set(adult_ids).issubset(character_ids)):
        raise SystemExit("成人资料须明确指定本章成年人物ID，不自动加载所有在场人物")
    if not adult_scene and adult_ids:
        raise SystemExit("普通章不得请求成人资料；普通性格已在人物卡内")
    for cid in adult_ids:
        age = character_index[cid].get("age")
        if not isinstance(age, (int, float)) or age < 18:
            raise SystemExit("仅可按需加载年龄明确成年者资料")
    if adult_scene:
        relationship_metadata = load_json("canon/relationship_metadata.json")
        def narrative_only(profile):
            if not profile:
                return None
            bd = profile.get("body_data", {})
            return {
                "age_verified": profile.get("age_verified"),
                "narrative_appearance": bd.get("narrative_appearance"),
                "build": bd.get("build"),
                "attraction_tags": bd.get("attraction_tags", {}),
                "preference_profile": profile.get("preference_profile", {}),
                "attraction_weights": profile.get("attraction_weights", {}),
                "action_threshold": profile.get("action_threshold"),
                "risk_tolerance": profile.get("risk_tolerance"),
                "consequence_pattern": profile.get("consequence_pattern"),
                "notable_features": bd.get("notable_features", []),
                "physical_constraints": bd.get("sexual_anatomy", {}).get("physical_constraints", []),
                "desire_summary": profile.get("desire_profile", {}).get("libido") or profile.get("desire_profile", {}).get("preferred_dynamic"),
                "preferred_dynamic": profile.get("desire_profile", {}).get("preferred_dynamic"),
                "boundaries": profile.get("boundaries", {}),
                "response_style": profile.get("response_style", {}),
                "note": "精确身体数值仅存作者数据库（canon/relationship_metadata.json），任务包只使用匹配标签与叙事化影响；身体外貌决定第一层吸引与欲望排序，不直接决定女性回应或成败"
            }
        lu_heng_extra = relationship_metadata.get("lu_heng_profile")
        compiled_context["relationship_metadata"] = {
            "profiles": {item: narrative_only(relationship_metadata["profiles"].get(item)) for item in adult_ids},
            "male_profiles": {item: narrative_only(relationship_metadata.get("male_profiles", {}).get(item)) for item in adult_ids}
        }
        if "lu_heng" in adult_ids and lu_heng_extra:
            compiled_context["relationship_metadata"]["male_profiles"]["lu_heng"] = narrative_only(lu_heng_extra)

    if adult_scene:
        adult_brief_payload = build_adult_payload(adult_ids, compiled_context.get("relationship_metadata", {}))
    else:
        adult_brief_payload = {}
    brief = {
        "schema_version": FRAMEWORK_VERSION,
        "revision_id": uuid4().hex,
        "source_fingerprints": source_fingerprints(ROOT, adult_scene),
        "authorized_long": args.authorized_long,
        "progress_contract": {**{field: getattr(args, field) for field in PLAN_FIELDS}, "action_pattern": args.action_pattern},
        "chapter": args.chapter,
        "scene_type": args.scene_type,
        "adult_scene": bool(adult_scene),
        "adult_character_ids": adult_ids,
        "adult_execution": adult_brief_payload,
        "title": args.title,
        "time": {"start": args.time, "relative_day": start_day, "start_minute": start_minute, "maximum_elapsed_hours": args.max_hours},
        "location": args.location,
        "location_ids": args.location_id,
        "viewpoint_character": args.viewpoint,
        "present_character_ids": character_ids,
        "debut_character_ids": args.debut_character,
        "scene_goal": args.goal,
        "character_goal": args.character_goal,
        "central_conflict": args.conflict,
        "result_boundary": args.result_boundary,
        "story_function": args.story_function,
        "turning_point": args.turning_point,
        "required_cost_or_consequence": args.cost,
        "end_hook_type": args.end_hook_type,
        "thread_ids": args.thread_id,
        "major_event": major_event,
        "ambient_event": ambient_event,
        "required_facts": args.required_fact,
        "forbidden_outcomes": args.forbidden_outcome,
        "compiled_context": compiled_context,
        "model_contract": [
            "任务包是事实索引；重要回忆须按来源复核现行正文，不读取archive补剧情。",
            "一个核心事件可以包含寻找、交涉和结果；不得用重复问价或例行失误凑字数。",
            "核对章前章后的选择变化，及性格实际影响；不以提到好色或付出小损失代替人物塑造。",
            "只有present_character_ids中的人物可承担主要行动；debut_character_ids是本章获准首次登场人物。",
            "事实必须区分观察、传闻和确证；发热本身不是感染实锤。",
            "不得用抽象总结替读者解释人物边界或章末意义。",
            "正文完成后填写状态增量草案；作者确认前不得提交。",
        ],
    }

    output = (args.output or ROOT / "briefs" / f"ch{args.chapter:03d}.json").resolve()
    delta_guard = output.with_name(output.stem + "-delta.json")
    existing = [str(path) for path in (output, delta_guard) if path.exists()]
    if existing and not args.force:
        raise SystemExit("任务包已存在：" + "、".join(existing) + "。方案变更请先把旧版归档到 archive/，再加 --force 重编——正文与增量只允许对应同一版任务包。")
    if existing:
        # 只写入备份，不读取任何旧归档；force也不能抹掉旧方案/增量。
        saved = ROOT / "archive" / ("brief_revisions_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8])
        saved.mkdir(parents=True)
        for path in (output, output.with_suffix(".md"), delta_guard):
            if path.exists():
                shutil.copy2(path, saved / path.name)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    markdown = output.with_suffix(".md")
    character_names = "、".join(item.get("name") or item["id"] for item in selected_characters)
    lines = [
        f"# 第{args.chapter:03d}章任务包：{args.title}", "",
        f"- 时间：{args.time}，最多经过{args.max_hours:g}小时。",
        f"- 地点：{args.location}。", f"- 视角：{character_index[args.viewpoint].get('name') or args.viewpoint}。",
        f"- 在场人物：{character_names}。", f"- 全书功能：{args.story_function}",
        f"- 人物目标：{args.character_goal}", f"- 核心冲突：{args.conflict}",
        f"- 场景转折：{args.turning_point}", f"- 实际后果：{args.cost}",
        f"- 结果边界：{args.result_boundary}", f"- 章末类型：{args.end_hook_type}", "",
        "正文至少2500个非空白字符；只写本场景，不继承旧稿，不解释任务设计。",
    ]
    markdown.write_text("\n".join(lines) + "\n", encoding="utf-8")

    delta_path = output.with_name(output.stem + "-delta.json")
    delta_template = {
        "schema_version": FRAMEWORK_VERSION,
        "brief_revision_id": brief["revision_id"],
        "chapter": args.chapter,
        "event_summary": None,
        "consequences": [],
        "state_patch": {
            "story_clock": {"relative_day": None, "minute_of_day": None, "display": None},
            "location": None,
            "present_characters": [],
            "character_locations": {},
            "health": {},
            "relationships": {},
        },
        "knowledge_changes": [],
        "state_evidence": {},
        "open_thread_changes": [],
        "resource_changes": [],
        "vehicle_changes": [],
        "used_event_ids": [],
        "character_arc_changes": [],
        "character_canon_changes": [],
        "location_changes": [],
        "style_record": {"scene_type": None, "conflict_source": None, "ending_type": args.end_hook_type,
                         "action_pattern": args.action_pattern, "choice_change": None},
    }
    delta_path.write_text(json.dumps(delta_template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(output), "markdown": str(markdown), "delta": str(delta_path), "chapter": args.chapter}, ensure_ascii=False))
    return 0


def build_adult_payload(adult_ids, meta):
    """成人场景执行层：男性资料决定想/能/会怎样做；女性资料与状态决定能否承受/如何回应；环境决定代价。"""
    males, females = {}, {}
    for cid in adult_ids:
        p = meta.get("male_profiles", {}).get(cid) or meta.get("profiles", {}).get(cid)
        if not p:
            continue
        target = males if cid in meta.get("male_profiles", {}) else females
        target[cid] = {
            "body_factors": (p.get("physical_constraints") or []) + (p.get("notable_features") or []) + (list(p.get("sexual_performance", {}).values()) if p.get("sexual_performance") else []),
            "style": p.get("preferred_dynamic") or p.get("desire_summary"),
            "personality_drivers": [],
            "current_desire": "",
            "preferred_outcome": "",
            "boundaries": p.get("boundaries", {}),
            "response_style": p.get("response_style", {}),
            "sexual_performance": p.get("sexual_performance", {}),
            "attraction_weights": p.get("attraction_weights", {}),
            "action_threshold": p.get("action_threshold"),
            "risk_tolerance": p.get("risk_tolerance"),
            "consequence_pattern": p.get("consequence_pattern")
        }
    return {
        "male_sexual_action_profile": males,
        "female_interaction_constraints": females,
        "scene_conditions": {
            "time_pressure": "",
            "discovery_risk": "",
            "available_privacy": "",
            "third_party_risk": ""
        },
        "note": "执行层聚合自双方档案：男性资料决定他想/能/会怎样做；女性资料与当下状态决定她能否承受、如何回应、是否改变过程；环境和关系决定本次行为付出什么代价——同一风格对不同对象/不同状态表现不同，不得套固定模板"
    }


if __name__ == "__main__":
    raise SystemExit(main())
