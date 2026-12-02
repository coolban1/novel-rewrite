#!/usr/bin/env python3
"""只生成未完成的人工审查表；绝不自动宣称语义通过。"""
from pathlib import Path
import argparse
import json
from framework import REVIEW_AREAS, receipt_inputs, warning_key
from validate_chapter import validate

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapter_file", type=Path)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--delta", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    brief = json.loads(args.brief.read_text(encoding="utf-8"))
    output = args.output or ROOT / "reports" / f"ch{brief['chapter']:03d}-review.json"
    if output.exists():
        raise SystemExit("审查表已存在；先保留旧版，再生成新表，禁止覆盖已有判断")
    validation, _ = validate(args.chapter_file, args.brief)
    result = {"schema_version": 3, "chapter": brief["chapter"],
              "inputs": receipt_inputs(args.chapter_file, args.brief, args.delta),
              "areas": {key: {"question": value, "verdict": "pending", "reason": "", "evidence": []}
                        for key, value in REVIEW_AREAS.items()},
              "warnings": {warning_key(item): {"issue": item, "disposition": "pending", "reason": ""}
                           for item in validation["issues"] if item["level"] == "warning"},
              "note": "逐项人工填写；证据须为当前正文原句。B/C/E/H不得不适用。修正文后重新绑定，不能只保留旧通过结论。"}
    if brief["chapter"] % 10 == 0:
        result["rule_health_check"] = {"status": "pending", "summary": "", "changes": []}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"review_template": str(output), "semantic_review": "pending"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
