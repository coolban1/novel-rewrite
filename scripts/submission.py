"""预检与提交的唯一入口：同一正文、同一方案、同一增量、同一人工审查。"""
from pathlib import Path
import json
from framework import stale_sources, receipt_inputs, review_errors, select_window
from state_engine import apply_delta
from validate_chapter import validate

STATE_FILES = {
    "characters": "canon/characters.json", "locations": "canon/locations.json",
    "current": "state/current.json", "knowledge": "state/knowledge.json",
    "threads": "state/open_threads.json", "resources": "state/resources.json",
    "arcs": "state/character_arcs.json", "style": "state/recent_style.json", "events": "state/event_history.json",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_states(root):
    return {key: read_json(root / name) for key, name in STATE_FILES.items()}


def inspect_submission(root, chapter_path, brief_path, delta_path, review_path=None, require_review=False):
    if (root / "state/commit_in_progress.json").exists():
        raise ValueError("存在中断的提交事务，须先恢复，不能继续写入")
    states = load_states(root)
    brief, delta = read_json(brief_path), read_json(delta_path)
    body = chapter_path.read_text(encoding="utf-8")
    matches = list((root / "正文").glob(f"第{brief['chapter']:03d}章*.md"))
    if len(matches) != 1 or matches[0].resolve() != chapter_path.resolve():
        raise ValueError("本章正文必须唯一且位于现行正文目录")
    if brief.get("schema_version", 0) < 3:
        raise ValueError("待确认稿仍用旧任务包；须归档重编并按新框架复审，不能直接提交")
    changed = stale_sources(root, brief)
    if changed:
        raise ValueError("任务包引用的事实/规则已变化：" + ", ".join(changed))
    current = states["current"]
    select_window(read_json(root / "planning/rolling_outline.json"), brief["chapter"],
                  brief["time"]["relative_day"], current["world_stage"])
    validation, code = validate(chapter_path, brief_path, root=root)
    if code:
        raise ValueError("机械校验未通过：" + "；".join(x["message"] for x in validation["issues"] if x["level"] == "error"))
    updated = apply_delta(states, brief, delta, body)
    warnings = [item for item in validation["issues"] if item["level"] == "warning"]
    reviewed = False
    if review_path is not None and review_path.is_file():
        receipt = read_json(review_path)
        if receipt.get("chapter") != brief["chapter"]:
            raise ValueError("审查章号不匹配")
        problems = review_errors(receipt, receipt_inputs(chapter_path, brief_path, delta_path), body, warnings)
        if problems:
            raise ValueError("；".join(problems))
        reviewed = True
    elif require_review:
        raise ValueError("缺少当前版本的A-H人工审查记录；作者确认不替代审查")
    return {"before": states, "after": updated, "brief": brief, "delta": delta,
            "inputs": receipt_inputs(chapter_path, brief_path, delta_path),
            "validation": validation, "semantic_review": "evidence_recorded" if reviewed else "not_checked"}
