#!/usr/bin/env python3
"""作者确认、机械检查及有证据的语义审查均完成后提交。"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import json
import os
import shutil
import tempfile
from framework import digest, stale_sources, receipt_inputs, review_errors
from submission import STATE_FILES, inspect_submission

ROOT = Path(__file__).resolve().parents[1]


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(text)
        name = handle.name
    os.replace(name, path)


def commit_files(root, result, chapter_path, brief_path, delta_path, review_path):
    number = result["brief"]["chapter"]
    history = root / "state/history" / f"before_ch{number:03d}"
    timeline = root / "state/timeline.jsonl"
    previous_timeline = timeline.read_text(encoding="utf-8") if timeline.exists() else ""
    entries = [json.loads(line) for line in previous_timeline.splitlines() if line.strip()]
    if [entry["chapter"] for entry in entries] != list(range(1, number)):
        raise ValueError("时间线与本次章号不连续，拒绝提交")
    entry = {"chapter": number, "title": result["brief"]["title"],
             "confirmed_at": datetime.now(timezone.utc).isoformat(),
             "event_summary": result["delta"]["event_summary"], "consequences": result["delta"]["consequences"],
             "knowledge_changes": result["delta"].get("knowledge_changes", []),
             "open_thread_changes": result["delta"].get("open_thread_changes", []),
             "revision_id": result["brief"]["revision_id"],
             "source_hashes": {"chapter": digest(chapter_path), "brief": digest(brief_path),
                               "delta": digest(delta_path), "review": digest(review_path)}}
    journal = root / "state/commit_in_progress.json"
    with journal.open("x", encoding="utf-8") as handle:
        json.dump({"chapter": number, "backup": str(history)}, handle, ensure_ascii=False)
    originals = {}
    try:
        if stale_sources(root, result["brief"]):
            raise ValueError("检查后来源发生变化，停止提交")
        if result["inputs"] != receipt_inputs(chapter_path, brief_path, delta_path):
            raise ValueError("检查后待提交文件发生变化，停止提交")
        receipt = json.loads(review_path.read_text(encoding="utf-8"))
        if review_errors(receipt, receipt_inputs(chapter_path, brief_path, delta_path),
                         chapter_path.read_text(encoding="utf-8"),
                         [x for x in result["validation"]["issues"] if x["level"] == "warning"]):
            raise ValueError("检查后正文/方案/增量/审查发生变化")
        history.mkdir(parents=True, exist_ok=True)
        for name in [*STATE_FILES.values(), "state/timeline.jsonl"]:
            source = root / name
            target = history / source.name
            if target.exists() and source.exists() and digest(target) != digest(source):
                raise ValueError("已有章前备份不匹配，拒绝覆盖：" + str(target))
            if source.exists():
                originals[source] = source.read_text(encoding="utf-8")
                if not target.exists():
                    shutil.copy2(source, target)
            else:
                originals[source] = None
        for key, document in result["after"].items():
            if key != "current":
                atomic_write(root / STATE_FILES[key], json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        atomic_write(timeline, previous_timeline + json.dumps(entry, ensure_ascii=False) + "\n")
        atomic_write(root / STATE_FILES["current"], json.dumps(result["after"]["current"], ensure_ascii=False, indent=2) + "\n")
    except BaseException:
        for path, text in originals.items():
            if text is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, text)
        journal.unlink()
        raise
    journal.unlink()
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapter_file", type=Path)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--delta", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--confirmed-by-user", action="store_true")
    args = parser.parse_args()
    if not args.confirmed_by_user:
        raise SystemExit("未获作者确认，不得提交")
    try:
        brief = json.loads(args.brief.read_text(encoding="utf-8"))
        review = args.review or ROOT / "reports" / f"ch{brief['chapter']:03d}-review.json"
        result = inspect_submission(ROOT, args.chapter_file, args.brief, args.delta, review, require_review=True)
        history = commit_files(ROOT, result, args.chapter_file, args.brief, args.delta, review)
        print(json.dumps({"committed_chapter": brief["chapter"], "history_dir": str(history),
                          "mechanical_checks": "passed", "semantic_review": "evidence_recorded", "author_confirmation": True}, ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(json.dumps({"committed": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
