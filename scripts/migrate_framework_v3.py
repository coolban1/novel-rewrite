#!/usr/bin/env python3
"""一次性、可备份的框架数据迁移；不改变正文、章号、时钟或资源数量。"""
from pathlib import Path
from copy import deepcopy
from datetime import datetime
from uuid import uuid4
import argparse
import json
import shutil
from commit_chapter import atomic_write

ROOT = Path(__file__).resolve().parents[1]


def migrate(outline, threads, current, locations):
    outline, threads = deepcopy(outline), deepcopy(threads)
    if outline.get("framework_version") == 3 and threads.get("framework_version") == 3:
        return outline, threads
    candidate = outline.get("next_window_plan", {})
    day = current["story_clock"]["relative_day"]
    days = candidate.get("relative_days", [])
    if len(days) != 2 or not days[0] <= day <= days[1] or not candidate.get("main_line"):
        raise ValueError("没有已存在且覆盖当前时钟的候选窗口，不能猜测迁移")
    outline["previous_window_summary"] = outline["current_window"]
    outline["current_window"] = candidate
    outline["current_window"]["chapter_functions"] = [s.replace("五口人", "六口人") for s in candidate.get("chapter_functions", [])]
    outline["next_window_plan"] = {}
    outline["framework_version"] = 3
    outline["note"] = "2026-09-29框架迁移：将已有第62章起窗口提升为当前窗口；不重定爆发日、不升级阶段，窗口过期须另行规划。"
    index = {x["id"]: x for x in threads["threads"]}
    original = index.get("t001_outbreak_rumor")
    if not original or original.get("opened_in") != 1:
        raise ValueError("原疫情线程不符合已审计结构，停止迁移")
    transport = {
        "id": "t_vehicle_exit", "topic": "evacuation_transport", "question": "怎样取得能载六口人的车辆并确认可撤路线？",
        "summary": original.get("summary", ""), "status": "open", "priority": "high", "opened_in": 64,
        "progress": [x for x in original.get("progress", []) if x.get("chapter", 0) >= 64],
        "next_allowed": "按已知报价和实际替代方案选择；允许谈成、谈崩或换渠道，不预设必须再次等待。",
        "source_refs": ["原t001_outbreak_rumor最新摘要及第64-69章进展"],
    }
    original["topic"] = "outbreak"
    original["summary"] = "跟踪疫情性质与升级风险；最新知识以现行knowledge账本为准。原混入的车辆摘要已移至t_vehicle_exit，历史进展仅供审计，不能当下一章计划。"
    original["next_allowed"] = "只推进疫情相关观察与知情范围，不再用本线程承载找车或家庭关系；世界阶段变化由作者裁决。"
    original["legacy_progress"] = original.pop("progress", [])
    original["progress"] = []
    original["progress_scope"] = "既有混合进展保留作历史来源；编译只显示最近三项，不据此自动产生新事实。"
    for item in [transport]:
        if item["id"] in index:
            raise ValueError("目标线程已存在，拒绝重复创建")
        threads["threads"].append(item)
    place = next(x for x in locations["locations"] if x["id"] == "north_freight_yard")
    threads["threads"].append({
        "id": "t_base_selection", "topic": "base_selection", "question": "哪个候选落脚点能满足家庭需要，且有可兑现的进入与退出条件？",
        "summary": "；".join(place.get("facts", [])), "status": "open", "priority": "medium", "opened_in": 65,
        "progress": [], "next_allowed": "物流园是候选，不把有人留守的一处小货场等同整个园区；可比较和放弃候选。",
        "source_refs": ["canon/locations.json:north_freight_yard"],
    })
    for cid, topic, opened, question in [
        ("yan_moli", "relationship_moli", 30, "陆衡与茉莉如何在照顾、依赖、私心和各自边界之间改变关系？"),
        ("jiang_xinyan", "relationship_jiang", 25, "陆衡与蒋欣妍的报信欠账和照看承诺如何兑现或明确边界？"),
    ]:
        relation = current.get("relationships", {}).get("lu_heng__" + cid)
        if relation:
            threads["threads"].append({"id": "t_" + topic, "topic": topic, "question": question,
                "summary": relation, "status": "open", "priority": "medium", "opened_in": opened,
                "progress": [], "next_allowed": "按双方当下利益与回应推进，不固定亲密戏频率，不将好色从普通情节删除。",
                "source_refs": ["state/current.json:relationships.lu_heng__" + cid]})
    threads["framework_version"] = 3
    return outline, threads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    paths = [ROOT / "planning/rolling_outline.json", ROOT / "state/open_threads.json"]
    originals = [p.read_text(encoding="utf-8") for p in paths]
    current = json.loads((ROOT / "state/current.json").read_text(encoding="utf-8"))
    locations = json.loads((ROOT / "canon/locations.json").read_text(encoding="utf-8"))
    updated = migrate(*(json.loads(s) for s in originals), current, locations)
    if all(json.loads(old) == new for old, new in zip(originals, updated)):
        print(json.dumps({"changed": False, "reason": "already_migrated"}))
        return 0
    backup = None
    if args.apply:
        backup = ROOT / "archive" / ("framework_data_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8])
        backup.mkdir(parents=True)
        for path in paths:
            shutil.copy2(path, backup / path.name)
        try:
            for path, document in zip(paths, updated):
                atomic_write(path, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        except BaseException:
            for path, text in zip(paths, originals):
                atomic_write(path, text)
            raise
    print(json.dumps({"changed": args.apply, "backup": str(backup) if backup else None,
                      "current_window": updated[0]["current_window"]["relative_days"],
                      "thread_topics": [x.get("topic") for x in updated[1]["threads"]],
                      "last_committed_chapter": current["last_committed_chapter"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
