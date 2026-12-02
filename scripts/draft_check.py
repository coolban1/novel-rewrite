#!/usr/bin/env python3
"""写稿途中的快速预检：字数、段落、引号、标签连排与哨词扫描，不需要任务包。

用法：python scripts/draft_check.py <正文文件>
只在写完初稿、跑 validate_chapter.py 之前用，输出一目了然的短板清单，
让扩写一轮到位，不靠反复跑完整校验发现字数不够。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_json(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="正文快速预检（字数/段落/引号/哨词）")
    parser.add_argument("chapter_file", type=Path)
    args = parser.parse_args()

    path = args.chapter_file.resolve()
    if not path.exists():
        raise SystemExit(f"找不到文件：{path}")
    text = path.read_text(encoding="utf-8")

    constraints = load_json("rules/constraints.json")
    minimum = constraints["chapter"]["minimum_body_characters"]
    body = text.split("（本章完）")[0]
    body = body.split("\n", 1)[1] if body.startswith("第") and "\n" in body else body
    non_ws = len(re.sub(r"\s+", "", body))

    paras = [p for p in body.split("\n\n") if p.strip() and not p.strip().startswith("第0")]
    longest = max((len(re.sub(r"\s+", "", p)) for p in paras), default=0)

    issues: list[str] = []
    if non_ws < minimum:
        issues.append(f"字数不足：{non_ws}/{minimum}，还差{minimum - non_ws}")
    if longest > 700:
        issues.append(f"大段落：最长{longest}字（>700报error）")
    elif longest > 400:
        issues.append(f"长段落：最长{longest}字（>400报warning）")
    if non_ws >= minimum and len(paras) < 25:
        issues.append(f"段落偏少：{non_ws}字仅{len(paras)}段（会报paragraph_density）")

    for ch in "“”‘’":
        if ch in body:
            issues.append(f"弯引号{ch}：必须换成直引号\"")
    speech_verbs = len(re.findall(r"[说问喊答嚷]", body))
    quotes = body.count('"')
    if speech_verbs >= 20 and quotes < speech_verbs * 0.3:
        issues.append(f"对话可能漏引号：动词{speech_verbs}处，引号{quotes}个")
    bare_tags = [line for line in body.splitlines() if re.match(r"^\s*(他说|她说)[：:].+", line)]
    if bare_tags:
        issues.append(f"他说/她说开头的引语行：{len(bare_tags)}处（≥8报warning，≥15报error）")

    hit_groups: dict[str, list[str]] = {}
    for group, keys in {
        "模板短语": ["repetition_watchlist"],
        "替读者解释": ["explanation_watchlist", "narrator_conclusion_watchlist"],
        "修辞套词": ["rhetorical_watchlist"],
        "全知收尾": ["forbidden_omniscient_closing_patterns"],
        "规避词": ["euphemism_watchlist"],
        "成人词（普通章会报error）": ["adult_content_watchlist"],
        "时间跳跃": ["forbidden_time_skip_patterns"],
        "旧书污染": ["forbidden_legacy_terms"],
        "元话语": ["forbidden_meta_terms"],
    }.items():
        words = [w for key in keys for w in constraints.get(key, [])]
        found = [w for w in words if w in body]
        if found:
            hit_groups[group] = found
    for group, found in hit_groups.items():
        issues.append(f"{group}：{'、'.join(found)}")

    if re.search(r"狗|猫|动物", body) and re.search(r"感染|尸变|传播病毒|咬伤后变", body):
        issues.append("动物与感染词同章出现：会触发未定案动物规则error")
    result = {
        "file": str(path),
        "body_non_whitespace_characters": non_ws,
        "minimum": minimum,
        "paragraphs": len(paras),
        "longest_paragraph": longest,
        "zombie_term_count": body.count("丧尸"),
        "issues": issues,
        "passed": not issues,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
