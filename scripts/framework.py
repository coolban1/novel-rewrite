"""单章框架共用规则；仅标准库。机械检查不代替人工文学判断。"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

FRAMEWORK_VERSION = 3
REVIEW_AREAS = {
    "A": "阶段、地点、感染与基础设施：没有借用后期灾情制造当前障碍",
    "B": "人物：核心性格实际影响注意或选择；职业常识、独立动机和边界成立",
    "C": "结构：本章兑现或排除选择；近三章没有换标题重复等待；时钟连续",
    "D": "表达：视角、元信息、对话与重复；不靠否定解释消除人物私心",
    "E": "账本：新事实有正文出处；人物认知不越界；物资车辆和关系增量吻合",
    "F": "数据：人数、所有权、数量单位、位置、体力和空间一致",
    "G": "关系：普通吸引不要求成人开关；涉及亲密时检查成年、意愿与后果",
    "H": "穿帮：先知后用、门内门外、今天昨天、交易利益、替代方案及代价",
}
PLAN_FIELDS = ("options_before", "choice_and_reason", "obstacle_cause", "ordinary_solution", "options_after", "character_effect")
SOURCE_FILES = (
    "AGENTS.md", "canon/world.json", "canon/infection.json", "canon/infrastructure.json",
    "canon/characters.json", "canon/locations.json", "state/current.json", "state/knowledge.json",
    "state/open_threads.json", "state/resources.json", "state/character_arcs.json",
    "state/recent_style.json", "state/event_history.json", "state/timeline.jsonl",
    "planning/rolling_outline.json", "rules/style.md", "rules/constraints.json",
    "rules/deepseek_writing_method.md", "rules/chapter_review.md", "rules/framework.md",
    "scripts/framework.py", "scripts/state_engine.py", "scripts/compile_brief.py",
    "scripts/validate_chapter.py", "scripts/commit_chapter.py",
    "scripts/submission.py", "scripts/delta_check.py", "scripts/review_chapter.py",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints(root: Path, adult: bool = False) -> dict:
    paths = list(SOURCE_FILES)
    if adult:
        paths.append("canon/relationship_metadata.json")
    return {name: digest(root / name) for name in paths if (root / name).is_file()}


def stale_sources(root: Path, brief: dict) -> list[str]:
    expected = brief.get("source_fingerprints", {})
    actual = source_fingerprints(root, brief.get("adult_scene", False))
    return [name for name in sorted(set(expected) | set(actual)) if expected.get(name) != actual.get(name)]


def select_window(outline: dict, chapter: int, day: int, stage: int) -> dict:
    window = outline.get("current_window", {})
    days = window.get("relative_days", [])
    stages = window.get("stage", [])
    if len(days) != 2 or not days[0] <= day <= days[1]:
        raise ValueError("当前大纲窗口已过期或未覆盖本章时钟；先更新推进窗口，不自动继承旧窗口")
    if stage not in stages or chapter < window.get("start_chapter", 1):
        raise ValueError("大纲窗口与本章阶段/章号不符")
    if not window.get("main_line"):
        raise ValueError("当前大纲缺少主线；不能以过期窗口代替")
    return deepcopy(window)


def select_facts(facts: list[dict], explicit: list[str], character_ids: list[str], location_ids: list[str],
                 thread_ids: list[str], limit: int = 12) -> list[dict]:
    index = {fact["id"]: fact for fact in facts if fact.get("status") == "active"}
    explicit = list(dict.fromkeys(explicit))
    missing = set(explicit) - index.keys()
    if missing:
        raise ValueError("指定知识不存在或已失效：" + ", ".join(sorted(missing)))
    if len(explicit) > limit:
        raise ValueError(f"本章明确指定知识超过{limit}条；请精简，禁止静默截断必需事实")
    specific = set(location_ids) | set(thread_ids)
    characters = set(character_ids)

    def score(fact):
        tags = set(fact.get("tags", []))
        # 主角标签不是主题；只据人物标签召回会将整本小说带入每章。
        relevance = 4 * len(tags & specific) + len((tags & characters) - {"lu_heng"})
        recent = fact.get("last_updated_chapter", fact.get("introduced_in", 0)) or 0
        if not recent:
            match = re.match(r"k(\d+)", fact["id"])
            recent = int(match.group(1)) if match else 0  # 仅旧记录的排序提示，不充当事实来源。
        return relevance, recent

    chosen = [index[item] for item in explicit]
    others = [fact for fid, fact in index.items() if fid not in explicit and score(fact)[0] > 0]
    chosen.extend(sorted(others, key=score, reverse=True)[:limit - len(chosen)])
    return deepcopy(chosen)


def compact_threads(threads: list[dict], ids: list[str]) -> list[dict]:
    index = {item["id"]: item for item in threads if item.get("status") == "open"}
    missing = set(ids) - index.keys()
    if missing:
        raise ValueError("指定线程不存在或已收束：" + ", ".join(sorted(missing)))
    selected = []
    for tid in dict.fromkeys(ids):
        item = index[tid]
        selected.append({
            "id": tid, "question": item["question"], "summary": item.get("summary", ""),
            "topic": item.get("topic", "unclassified"), "progress": item.get("progress", [])[-3:],
            "planning_suggestion": item.get("next_allowed", ""),
            "note": "下一步仅为旧方案建议，不是事实或长期禁令；不得跨主题覆盖本线程",
        })
    return deepcopy(selected)


def compact_resources(resources: dict, characters: list[str], locations: list[str], inventory_ids: list[str], vehicle_ids: list[str]) -> dict:
    inventories = resources.get("inventories", {})
    vehicles = resources.get("vehicles", {})
    if set(inventory_ids) - inventories.keys() or set(vehicle_ids) - vehicles.keys():
        raise ValueError("指定资源/车辆ID不存在")
    return deepcopy({
        "inventories": {key: value for key, value in inventories.items()
                        if key in inventory_ids or value.get("owner") in characters or value.get("location") in locations},
        "vehicles": {key: value for key, value in vehicles.items()
                     if key in vehicle_ids or value.get("owner") in characters or value.get("location") in locations},
    })


def plan_errors(brief: dict) -> list[str]:
    if brief.get("schema_version", 0) < FRAMEWORK_VERSION:
        return ["旧版任务包只能用于历史审计；待确认稿须先归档旧任务包并按框架v3重编、复审"]
    contract = brief.get("progress_contract", {})
    errors = ["推进方案缺少：" + field for field in PLAN_FIELDS if not isinstance(contract.get(field), str) or not contract[field].strip()]
    if contract.get("options_before") == contract.get("options_after"):
        errors.append("章前章后选择完全相同；先检查是否只是重复等待")
    if not brief.get("revision_id") or not brief.get("source_fingerprints"):
        errors.append("任务包缺少版本/事实快照签名")
    return errors


def progression_warnings(brief: dict, recent: dict) -> list[dict]:
    warnings = []
    hook = brief.get("end_hook_type")
    endings = [item.get("ending_type") for item in recent.get("chapters", [])[-2:]]
    if len(endings) == 2 and endings == [hook, hook]:
        warnings.append({"level": "warning", "code": "ending_type_repeat", "message": f"章末类型“{hook}”连续三章；人工检查实际动作，不能只改标签"})
    pattern = brief.get("progress_contract", {}).get("action_pattern")
    patterns = [item.get("action_pattern") for item in recent.get("chapters", [])[-2:]]
    if pattern and len(patterns) == 2 and patterns == [pattern, pattern]:
        warnings.append({"level": "warning", "code": "action_loop", "message": "连续三章沿用同一行动模式；核对选择是否实际变化，必要时合章"})
    return warnings


def warning_key(issue: dict) -> str:
    return hashlib.sha256(json.dumps(issue, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def receipt_inputs(chapter: Path, brief: Path, delta: Path) -> dict:
    return {"chapter": digest(chapter), "brief": digest(brief), "delta": digest(delta)}


def evidence_errors(evidence: list, text: str, label: str, required: bool = True) -> list[str]:
    if not isinstance(evidence, list) or (required and not evidence):
        return [f"{label}缺少正文原句证据"]
    return [f"{label}证据不在当前正文：{str(quote)[:35]}" for quote in evidence
            if not isinstance(quote, str) or not quote.strip() or quote not in text]


def review_errors(review: dict, inputs: dict, text: str, warnings: list[dict]) -> list[str]:
    errors = []
    if review.get("schema_version") != FRAMEWORK_VERSION:
        errors.append("人工审查格式版本不符")
    if review.get("inputs") != inputs:
        errors.append("审查绑定的正文/任务包/增量已变化；旧审查失效")
    for area in REVIEW_AREAS:
        record = review.get("areas", {}).get(area, {})
        verdict = record.get("verdict")
        if verdict not in {"pass", "not_applicable"}:
            errors.append(f"人工审查{area}未完成或需作者裁决")
        if not isinstance(record.get("reason"), str) or not record["reason"].strip():
            errors.append(f"人工审查{area}缺少判断理由")
        if area in {"B", "C", "E", "H"} and verdict == "not_applicable":
            errors.append(f"人工审查{area}不得跳过")
        errors.extend(evidence_errors(record.get("evidence", []), text, f"人工审查{area}", verdict == "pass"))
    handled = review.get("warnings", {})
    for issue in warnings:
        record = handled.get(warning_key(issue), {})
        if record.get("disposition") != "accepted_with_reason" or not record.get("reason", "").strip():
            errors.append("警告未处理：" + issue["code"])
    chapter = review.get("chapter")
    if type(chapter) is not int or chapter < 1:
        errors.append("人工审查缺少合法章号")
    elif chapter % 10 == 0:
        health = review.get("rule_health_check", {})
        if health.get("status") != "reviewed" or not health.get("summary", "").strip():
            errors.append("每十章须完成规则体检：说明合并/撤销项，或说明无需改动")
    return errors
