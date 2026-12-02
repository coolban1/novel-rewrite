#!/usr/bin/env python3
"""生成已提交章修订影响清单；不读取归档、不回滚、不重放旧增量。"""
from pathlib import Path
import argparse
import json
from framework import digest

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-chapter", type=int, required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    current = json.loads((ROOT / "state/current.json").read_text(encoding="utf-8"))
    if not 1 <= args.from_chapter <= current["last_committed_chapter"]:
        raise SystemExit("只用于已提交章；待确认稿直接按修改流程处理")
    affected = []
    for chapter in range(args.from_chapter, current["next_chapter"] + 1):
        sources = list((ROOT / "正文").glob(f"第{chapter:03d}章*.md"))
        if not sources:
            continue
        if len(sources) != 1:
            raise SystemExit("同号正文不唯一，停止规划")
        sources += [ROOT / f"briefs/ch{chapter:03d}.json", ROOT / f"briefs/ch{chapter:03d}-delta.json"]
        review = ROOT / f"reports/ch{chapter:03d}-review.json"
        if review.exists():
            sources.append(review)
        affected.append({"chapter": chapter, "status": "must_reassess_after_revision",
                         "files": {str(path.relative_to(ROOT)): digest(path) for path in sources if path.exists()}})
    result = {"mode": "plan_only", "reason": args.reason, "affected": affected,
              "base_snapshot_to_verify_after_author_approval": f"state/history/before_ch{args.from_chapter:03d}",
              "warning": "不读取该快照。须先获修订范围确认，再在隔离副本中核实快照、逐章重编与重审；旧人工车辆状态可能不完整，不自动推断。",
              "workflow_ref": "rules/framework.md#已提交章节修订"}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        if args.output.exists():
            raise SystemExit("影响清单已存在，拒绝覆盖")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
