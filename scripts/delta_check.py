#!/usr/bin/env python3
"""在内存中运行与正式提交相同的检查及状态变换，不写账本。"""
from pathlib import Path
import argparse
import json
from submission import inspect_submission, read_json

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delta_file", type=Path)
    parser.add_argument("brief_file", type=Path)
    parser.add_argument("--chapter-file", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--require-review", action="store_true")
    args = parser.parse_args()
    try:
        brief = read_json(args.brief_file)
        candidates = list((ROOT / "正文").glob(f"第{brief['chapter']:03d}章*.md"))
        chapter = args.chapter_file or (candidates[0] if len(candidates) == 1 else None)
        if chapter is None:
            raise ValueError("本章正文不存在或不唯一")
        result = inspect_submission(ROOT, chapter, args.brief_file, args.delta_file,
                                    args.review, args.require_review)
        print(json.dumps({"passed": True, "mode": "dry_run", "chapter": brief["chapter"],
                          "warnings": result["validation"]["warnings"],
                          "semantic_review": result["semantic_review"],
                          "submit_ready": result["semantic_review"] == "evidence_recorded"}, ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(json.dumps({"passed": False, "issues": [str(exc)]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
