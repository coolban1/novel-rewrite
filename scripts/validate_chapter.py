#!/usr/bin/env python3
"""检查章节可确定的硬规则，并明确列出仍需人工判断的语义项目。"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from framework import plan_errors, progression_warnings, stale_sources


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校验单章正文")
    parser.add_argument("chapter_file", type=Path)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def add(items: list[dict], level: str, code: str, message: str, evidence: str | None = None) -> None:
    item = {"level": level, "code": code, "message": message}
    if evidence:
        item["evidence"] = evidence
    items.append(item)


def sentences(text: str) -> list[str]:
    return [item.strip() for item in re.split(r"[。！？!?]", text) if len(item.strip()) >= 10]


def chapter_number_from_name(path: Path) -> int | None:
    match = re.match(r"第(\d{3})章", path.name)
    return int(match.group(1)) if match else None


def previous_chapter_path(chapter_number: int, root: Path | None = None) -> Path | None:
    if chapter_number <= 1:
        return None
    matches = list(((root or ROOT) / "正文").glob(f"第{chapter_number - 1:03d}章*.md"))
    return matches[0] if len(matches) == 1 else None


def validate(chapter_path: Path, brief_path: Path, root: Path | None = None) -> tuple[dict, int]:
    root = root or ROOT
    constraints = json.loads((root / "rules" / "constraints.json").read_text(encoding="utf-8"))
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    text = chapter_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    body_text = "\n".join(lines[1:]) if lines else ""
    issues: list[dict] = []

    filename_chapter = chapter_number_from_name(chapter_path)
    if filename_chapter is None:
        add(issues, "error", "bad_filename", "正文文件名必须以第XXX章开头。")
    elif filename_chapter != brief.get("chapter"):
        add(issues, "error", "chapter_mismatch", "文件章号与任务包章号不一致。")
    expected_title = f"第{brief.get('chapter', 0):03d}章 {brief.get('title', '')}"
    if not lines or lines[0].strip() != expected_title:
        add(issues, "error", "title_mismatch", f"正文首行应为“{expected_title}”。", lines[0] if lines else "空文件")

    non_whitespace_count = len(re.sub(r"\s+", "", body_text))
    minimum = constraints["chapter"]["minimum_body_characters"]
    if non_whitespace_count < minimum:
        add(issues, "error", "chapter_too_short", f"正文主体只有{non_whitespace_count}个非空白字符，少于{minimum}。")

    for prefix in constraints["forbidden_markdown_line_prefixes"]:
        bad_lines = [str(index) for index, line in enumerate(lines[1:], 2) if line.lstrip().startswith(prefix)]
        if bad_lines:
            add(issues, "error", "markdown_in_body", f"正文含禁用Markdown行前缀“{prefix}”。", "行号：" + ", ".join(bad_lines[:10]))

    for pattern in constraints["forbidden_time_skip_patterns"]:
        if pattern in body_text:
            add(issues, "warning", "time_skip_review", f"发现时间压缩：{pattern}；检查是否跳过关系转折/关键选择，无变化等候可简写", pattern)
    for term in constraints["forbidden_legacy_terms"]:
        if term in body_text:
            add(issues, "error", "legacy_contamination", f"发现旧书污染词：{term}", term)
    for term in constraints["forbidden_meta_terms"]:
        if term in body_text:
            add(issues, "error", "meta_language", f"正文含出戏元话语：{term}", term)

    if re.search(r"狗|猫|动物", body_text) and re.search(r"感染|尸变|传播病毒|咬伤后变", body_text):
        add(issues, "error", "unresolved_animal_rule", "正文触及尚未定案的动物感染规则；先请作者决定。")
    if re.search(r"(^|\n)\s*([-*_])\2{2,}\s*($|\n)", body_text):
        add(issues, "warning", "scene_break", "发现分场线；检查是否仍围绕同一核心事件，不能只因分场禁止完整行动。")

    compiled_stage = brief.get("compiled_context", {}).get("current_state", {}).get("world_stage")
    chapter_num = filename_chapter if filename_chapter is not None else brief.get("chapter")
    if "丧尸" in body_text:
        if chapter_num is not None and chapter_num < 33:
            add(issues, "error", "pre_reveal_zombie_term", "点破前（第33章前）正文不得直接叫“丧尸”。", "丧尸")
        elif compiled_stage == 0:
            add(issues, "error", "stage_zero_zombie_confirmation", "阶段0正文不得直接确认丧尸。", "丧尸")
    if isinstance(compiled_stage, (int, float)) and compiled_stage >= 1:
        if re.search(r"后颈|断颈|砍脖子|砍颈", body_text) and not re.search(r"颅骨|脑|头骨|天灵盖|太阳穴|敲头|劈头|锤|补头|打头|劈颅", body_text):
            add(issues, "warning", "brain_damage_required", "砍颈后必须破坏脑部才能阻止活动（感染规则：严重破坏脑部可阻止活动）——检查是否补刀", "砍颈")

    for ch in "“”‘’":
        if ch in body_text:
            add(issues, "error", "curly_quote", f"正文出现全角弯引号“{ch}”，对话引号必须用直引号\"。", ch)
    speech_verb_count = len(re.findall(r"[说问喊答嚷]", body_text))
    quote_count = body_text.count('"')
    if speech_verb_count >= 20 and quote_count < speech_verb_count * 0.3:
        add(issues, "warning", "unquoted_dialogue", f"全章对话动词约{speech_verb_count}处，直引号仅{quote_count}个；检查对话是否漏加引号。")
    bare_tag_lines = [line for line in lines[1:] if re.match(r"^\s*(他说|她说)[：:].+", line)]
    if len(bare_tag_lines) >= 15:
        add(issues, "error", "dialogue_tag_pileup", f"以“他说/她说：”开头的引语行有{len(bare_tag_lines)}处；交替对话应省略标签或改用动作引语。")
    elif len(bare_tag_lines) >= 8:
        add(issues, "warning", "dialogue_tag_pileup", f"以“他说/她说：”开头的引语行有{len(bare_tag_lines)}处；建议省略标签或改用动作引语。")

    body_paras = [p for p in body_text.split("\n\n") if p.strip() and p.strip() != "（本章完）"]
    oversize = [p for p in body_paras if len(re.sub(r"\s+", "", p)) > 400]
    if oversize:
        longest = max(oversize, key=lambda p: len(re.sub(r"\s+", "", p)))
        para_len = len(re.sub(r"\s+", "", longest))
        if para_len > 700:
            add(issues, "error", "paragraph_wall", f"正文存在{para_len}字的大段落；按段落规整规则拆短（每段一至四句、段间空行）。", longest[:30])
        else:
            add(issues, "warning", "paragraph_too_long", f"正文存在{para_len}字的长段落；建议按每段一至四句拆短。", longest[:30])
    if non_whitespace_count >= minimum and len(body_paras) < 25:
        add(issues, "warning", "paragraph_density", f"正文{non_whitespace_count}字仅{len(body_paras)}个段落，段落偏大块；按每段一至四句拆短。")

    adult_scene = bool(brief.get("adult_scene"))
    if not adult_scene:
        for term in constraints.get("adult_content_watchlist", []):
            if term in body_text:
                add(issues, "error", "adult_content_in_normal_chapter", f"普通章节（adult_scene=false）出现成人内容词：{term}", term)
    else:
        adult_chars = brief.get("adult_character_ids") or []
        if any(cid in {"jiang_child","yan_child_older","yan_child_younger"} for cid in adult_chars):
            add(issues, "error", "minor_in_adult_scene", "未成年人物不得进入成人场景", "未成年")

    for phrase in constraints["repetition_watchlist"]:
        count = body_text.count(phrase)
        if count >= 3:
            add(issues, "warning", "template_phrase", f"高频模板短语“{phrase}”出现{count}次。", phrase)
    for phrase in constraints.get("explanation_watchlist", []):
        if phrase in body_text:
            add(issues, "warning", "explanatory_narration", f"发现可能替读者解释人物或反套路意图的表达：“{phrase}”。", phrase)
    for phrase in constraints.get("narrator_conclusion_watchlist", []):
        count = body_text.count(phrase)
        if count >= 2:
            add(issues, "warning", "narrator_conclusion", f"作者结论式短语“{phrase}”出现{count}次；检查是否能由动作或后果表达。", phrase)
    for phrase in constraints.get("rhetorical_watchlist", []):
        count = body_text.count(phrase)
        if count >= 4:
            add(issues, "warning", "rhetorical_overuse", f"修辞缓冲词“{phrase}”出现{count}次；检查是否形成AI式模糊语气。", phrase)
    for phrase in constraints.get("euphemism_watchlist", []):
        if phrase in body_text:
            add(issues, "error", "euphemism_used", f"正文使用规避词“{phrase}”——叙述层禁止含混指代，须直呼身体部位与性器官。", phrase)
    closing = body_text[-500:]
    for pattern in constraints.get("forbidden_omniscient_closing_patterns", []):
        if pattern in closing:
            add(issues, "error", "omniscient_closing", f"章末出现越出有限视角的未来总结：“{pattern}”。", pattern)
    duplicate_counts = Counter(sentences(body_text))
    for sentence, count in duplicate_counts.items():
        if count > 1:
            add(issues, "warning", "duplicate_sentence", f"同一句子重复{count}次。", sentence[:80])

    if filename_chapter:
        previous = previous_chapter_path(filename_chapter, root=root)
        if previous:
            previous_sentences = set(sentences(previous.read_text(encoding="utf-8")))
            repeated = sorted(set(sentences(body_text)) & previous_sentences)
            for sentence in repeated[:5]:
                add(issues, "warning", "cross_chapter_sentence_repeat", "与上一章出现完全相同的长句。", sentence[:80])

    if filename_chapter:
        try:
            recent_style = json.loads((root / "state" / "recent_style.json").read_text(encoding="utf-8"))
        except Exception:
            recent_style = {}
        issues.extend(progression_warnings(brief, recent_style))
        siblings = []
        for offset in (1, 2):
            if filename_chapter > offset:
                candidates = list((root / "正文").glob(f"第{filename_chapter - offset:03d}章*.md"))
                if len(candidates) == 1:
                    siblings.append(candidates[0])

        def edge_lines(path: Path) -> tuple[str, str]:
            raw = path.read_text(encoding="utf-8").splitlines()
            meaningful = [line.strip() for line in raw[1:] if line.strip() and line.strip() != "（本章完）"]
            if not meaningful:
                return "", ""
            return meaningful[0][:4], meaningful[-1][-12:]

        current_first, current_last = edge_lines(chapter_path)
        for sibling in siblings:
            sibling_first, sibling_last = edge_lines(sibling)
            if sibling_first and current_first and sibling_first[:2] == current_first[:2]:
                add(issues, "warning", "opening_repeat", f"本章开头与前章开头雷同（{sibling.name}）。", current_first)
            if sibling_last and current_last and sibling_last == current_last:
                add(issues, "warning", "closing_repeat", f"本章结尾与前章结尾雷同（{sibling.name}）。", current_last)

    required_fields = ["time", "location", "scene_goal", "character_goal", "central_conflict", "result_boundary"]
    if brief.get("schema_version", 1) >= 2:
        required_fields += ["story_function", "turning_point", "required_cost_or_consequence", "end_hook_type"]
    for field in required_fields:
        if not brief.get(field):
            add(issues, "error", "brief_incomplete", f"任务包缺少字段：{field}")
    if brief.get("schema_version", 0) >= 3:
        for problem in plan_errors(brief):
            add(issues, "error", "progress_plan", problem)
        current = json.loads((root / "state" / "current.json").read_text(encoding="utf-8"))
        if brief.get("chapter") == current["next_chapter"]:
            changed = stale_sources(root, brief)
            if changed:
                add(issues, "error", "stale_brief", "任务包事实/规则已变化，须归档重编：" + ", ".join(changed))
    if brief.get("major_event") and brief["major_event"].get("scale") != "major":
        add(issues, "error", "bad_major_event", "任务包主事件的scale不是major。")
    if brief.get("ambient_event") and brief["ambient_event"].get("scale") != "ambient":
        add(issues, "error", "bad_ambient_event", "任务包环境事件的scale不是ambient。")

    errors = sum(item["level"] == "error" for item in issues)
    warnings = sum(item["level"] == "warning" for item in issues)
    manual_checks = [
        {"id": "one_core_event", "question": "是否真的只有一个核心事件或一条连续行动？"},
        {"id": "limited_viewpoint", "question": "人物是否只使用自己已经获得的信息，章末是否越出有限视角？"},
        {"id": "causal_action", "question": "行动是否符合路况、负重、体力、资源和前因？"},
        {"id": "independent_motivation", "question": "配角是否按自身利益行动，而非替主角或设定清单服务？"},
        {"id": "cost_and_change", "question": "事件是否留下具体代价、关系变化、信息变化或未完成后果？"},
        {"id": "required_and_forbidden", "question": "任务包的required_facts与forbidden_outcomes是否人工核对完成？"},
        {"id": "anti_explanation", "question": "是否删除替读者解释人物边界、反套路意图和章末意义的句子？"},
        {"id": "scene_engine", "question": "视角目标、阻力、尝试、反馈与现实代价是否形成完整因果链，而非事件清单？"},
        {"id": "information_source", "question": "重要信息能否说明谁知道、怎样知道、可信到什么程度？"},
        {"id": "dialogue_subtext", "question": "对话是否在索取、试探、拒绝、隐瞒或讨价还价，而非轮流讲设定？"},
        {"id": "functional_detail", "question": "环境与身体细节是否影响判断、行动或关系，而非成组扫描？"},
        {"id": "natural_prose", "question": "是否清理整齐排比、万能动作、同长度段落和解释前句意义的总结句？"},
        {"id": "causal_character_entry", "question": "新人物或随机事件是否由地点、阶段和现有行动自然引入，并留下后果？"},
    ]
    result = {
        "schema_version": 2,
        "chapter_file": str(chapter_path),
        "brief_file": str(brief_path),
        "body_non_whitespace_characters": non_whitespace_count,
        "errors": errors,
        "warnings": warnings,
        "hard_rules_passed": errors == 0,
        "passed": errors == 0,
        "semantic_review_required": True,
        "semantic_review": "not_performed",
        "overall_passed": None,
        "issues": issues,
        "manual_checks_required": manual_checks,
    }
    return result, 0 if errors == 0 else 1


def main() -> int:
    args = parse_args()
    chapter_path = args.chapter_file.resolve()
    brief_path = args.brief.resolve()
    if not chapter_path.exists():
        raise SystemExit(f"找不到正文：{chapter_path}")
    if not brief_path.exists():
        raise SystemExit(f"找不到任务包：{brief_path}")
    result, exit_code = validate(chapter_path, brief_path)
    output = args.output or ROOT / "reports" / f"{chapter_path.stem}_validation.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "hard_rules_passed": result["hard_rules_passed"], "errors": result["errors"], "warnings": result["warnings"], "semantic_review_required": True}, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
