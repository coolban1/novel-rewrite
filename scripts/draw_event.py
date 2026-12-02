#!/usr/bin/env python3
"""按故事阶段、地点、风险和冷却期抽取零或一个主事件。"""

from __future__ import annotations

import argparse
import json
import random
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = ROOT / "generators" / "events.json"
RULES_PATH = ROOT / "generators" / "event_rules.json"
STATE_PATH = ROOT / "state" / "current.json"
HISTORY_PATH = ROOT / "state" / "event_history.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成与阶段和地点相容的事件候选")
    parser.add_argument("--stage", type=int, choices=[0, 1, 2, 3], required=True)
    parser.add_argument("--location", default="any")
    parser.add_argument("--time", choices=["any", "day", "night"], default="any")
    parser.add_argument("--risk", choices=["low", "medium", "high"], default="medium")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--force-major", action="store_true")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def weighted_pick(
    rng: random.Random,
    events: list[dict],
    category_weights: dict[str, float],
    location: str,
    legacy_source_weight: float,
    causal_card_weight: float,
) -> dict:
    weights: list[float] = []
    for event in events:
        weight = float(category_weights.get(event["category"], 1))
        if location != "any":
            if location in event["locations"]:
                weight *= 2.5
            elif "any" in event["locations"]:
                weight *= 1.0
            else:
                weight *= 0.15
        if str(event.get("source", "")).startswith("旧事件池"):
            weight *= legacy_source_weight
        if event.get("prerequisites") and event.get("possible_consequences"):
            weight *= causal_card_weight
        weights.append(weight)
    return rng.choices(events, weights=weights, k=1)[0]


def main() -> int:
    args = parse_args()
    seed = args.seed if args.seed is not None else secrets.randbits(63)
    rng = random.Random(seed)
    catalog = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))["events"]
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))["selection"]
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8")) if HISTORY_PATH.exists() else {"uses": []}
    recent = {item["event_id"] for item in history.get("uses", [])[-rules["recent_event_cooldown"]:]}
    if args.stage != state.get("world_stage"):
        raise SystemExit(f"抽取阶段{args.stage}与当前世界阶段{state.get('world_stage')}不一致")

    allowed_severity = {
        "low": {"low"},
        "medium": {"low", "medium"},
        "high": {"low", "medium", "high"}
    }[args.risk]
    compatible = [
        event for event in catalog
        if event["min_stage"] <= args.stage
        and event.get("max_stage", 3) >= args.stage
        and event["id"] not in recent
        and (args.time == "any" or event["time"] in {"any", args.time})
        and event["severity"] in allowed_severity
        and (args.location == "any" or args.location in event["locations"] or "any" in event["locations"])
    ]
    major_pool = [event for event in compatible if event["scale"] == "major"]
    ambient_pool = [event for event in compatible if event["scale"] == "ambient"]
    category_weights = rules["category_weights_by_stage"][str(args.stage)]

    no_event_probability = max(
        0.05,
        min(0.80, rules["base_no_major_event_probability"] + rules["risk_adjustment"][args.risk])
    )
    has_major = args.force_major or rng.random() >= no_event_probability
    major = weighted_pick(
        rng,
        major_pool,
        category_weights,
        args.location,
        rules.get("legacy_source_weight", 0.30),
        rules.get("causal_card_weight", 1.80),
    ) if has_major and major_pool else None
    ambient = None
    if ambient_pool and rng.random() < rules["ambient_event_probability"]:
        ambient = weighted_pick(
            rng,
            ambient_pool,
            category_weights,
            args.location,
            rules.get("legacy_source_weight", 0.30),
            rules.get("causal_card_weight", 1.80),
        )

    preview_pool = major_pool[:]
    rng.shuffle(preview_pool)
    candidate_ids = [item["id"] for item in preview_pool[:8]]
    payload = {
        "schema_version": 1,
        "seed": seed,
        "inputs": {"stage": args.stage, "location": args.location, "time": args.time, "risk": args.risk},
        "no_major_event_probability": round(no_event_probability, 3),
        "candidate_major_event_ids": candidate_ids,
        "major_event": major,
        "ambient_event": ambient,
        "selection_reason": (
            "本次没有主事件；保留路程、观察与压力本身。"
            if major is None
            else "事件通过故事阶段、时间、近期冷却和地点权重筛选；仍需由写作者检查因果后决定是否采用。"
        ),
        "instructions": [
            "最多采用一个主事件和一个环境小事件。",
            "抽取不是剧情命令；不符合当前路线、人物目标或因果时应弃用。",
            "采用前逐项验证prerequisites；无法满足时必须弃用，不得改写前文强行满足。",
            "涉及新人物时另行生成角色卡，并在正式登场前交用户确认。",
            "事件采用后必须在状态增量中记录代价、信息或后果。"
        ]
    }
    output = args.output or ROOT / "reports" / f"event_draw_{seed}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "seed": seed, "major_event_id": major and major["id"], "ambient_event_id": ambient and ambient["id"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
