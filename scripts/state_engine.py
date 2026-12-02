"""纯内存状态变换，预检与正式提交共用；不会读写文件。"""
from __future__ import annotations
from copy import deepcopy
from math import isfinite
from framework import FRAMEWORK_VERSION, evidence_errors, plan_errors

def deep_merge(base: dict, delta: dict) -> dict:
    merged = dict(base)
    for key, value in delta.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged



def apply_knowledge_changes(document: dict, changes: list[dict]) -> None:
    index = {item["id"]: item for item in document["facts"]}
    for change in changes:
        operation = change.get("op")
        if operation == "upsert":
            fact = change.get("fact", {})
            if not fact.get("id") or not fact.get("statement"):
                raise ValueError("knowledge upsert缺少fact.id或fact.statement")
            fact.setdefault("status", "active")
            if fact["id"] in index:
                index[fact["id"]].update(fact)
            else:
                document["facts"].append(fact)
                index[fact["id"]] = fact
        elif operation in {"update", "retire"}:
            fact_id = change.get("id")
            if fact_id not in index:
                raise ValueError(f"knowledge变更引用未知事实：{fact_id}")
            if operation == "retire":
                index[fact_id]["status"] = "retired"
                index[fact_id]["resolution"] = change.get("resolution")
            else:
                index[fact_id].update(change.get("patch", {}))
        else:
            raise ValueError(f"未知knowledge操作：{operation}")


def apply_thread_changes(document: dict, changes: list[dict], chapter: int) -> None:
    index = {item["id"]: item for item in document["threads"]}
    for change in changes:
        operation = change.get("op")
        if operation == "open":
            thread = change.get("thread", {})
            if not thread.get("id") or not thread.get("question"):
                raise ValueError("open thread缺少id或question")
            if thread["id"] in index:
                raise ValueError(f"未决线索已存在：{thread['id']}")
            thread.setdefault("status", "open")
            thread.setdefault("opened_in", chapter)
            thread.setdefault("progress", [])
            document["threads"].append(thread)
            index[thread["id"]] = thread
        elif operation in {"update", "resolve"}:
            thread_id = change.get("id")
            if thread_id not in index:
                raise ValueError(f"未决线索不存在：{thread_id}")
            thread = index[thread_id]
            thread.update(change.get("patch", {}))
            if change.get("note"):
                thread.setdefault("progress", []).append({"chapter": chapter, "note": change["note"]})
            if operation == "resolve":
                thread["status"] = "resolved"
                thread["resolved_in"] = chapter
                thread["resolution"] = change.get("resolution")
        else:
            raise ValueError(f"未知open_thread操作：{operation}")


def apply_resource_changes(document: dict, changes: list[dict]) -> None:
    inventories = document["inventories"]
    for change in changes:
        operation = change.get("op")
        inventory_id = change.get("inventory_id")
        if operation in {"set", "adjust"} and inventory_id not in inventories:
            raise ValueError(f"资源账本不存在：{inventory_id}")
        if operation == "set":
            item_id = change.get("item_id")
            item = change.get("item", {})
            if not item_id or "quantity" not in item:
                raise ValueError("resource set缺少item_id或quantity")
            inventories[inventory_id]["items"][item_id] = item
        elif operation == "adjust":
            item_id = change.get("item_id")
            items = inventories[inventory_id]["items"]
            if item_id not in items:
                raise ValueError(f"要调整的物资不存在：{inventory_id}/{item_id}")
            quantity = items[item_id]["quantity"] + change.get("delta", 0)
            if quantity < 0:
                raise ValueError(f"物资数量不能为负：{inventory_id}/{item_id}")
            items[item_id]["quantity"] = quantity
        elif operation == "move":
            source_id = change.get("from_inventory")
            target_id = change.get("to_inventory")
            item_id = change.get("item_id")
            quantity = change.get("quantity", 0)
            if source_id not in inventories or target_id not in inventories or quantity <= 0:
                raise ValueError("resource move参数非法")
            source_items = inventories[source_id]["items"]
            if item_id not in source_items or source_items[item_id]["quantity"] < quantity:
                raise ValueError(f"转移物资不足：{source_id}/{item_id}")
            source_items[item_id]["quantity"] -= quantity
            item_copy = dict(source_items[item_id])
            target_items = inventories[target_id]["items"]
            if item_id in target_items:
                target_items[item_id]["quantity"] += quantity
            else:
                item_copy["quantity"] = quantity
                target_items[item_id] = item_copy
        else:
            raise ValueError(f"未知resource操作：{operation}")


def apply_arc_changes(document: dict, changes: list[dict]) -> None:
    characters = document["characters"]
    for change in changes:
        character_id = change.get("character_id")
        if not character_id:
            raise ValueError("character_arc_change缺少character_id")
        characters[character_id] = deep_merge(characters.get(character_id, {}), change.get("patch", {}))


def apply_character_canon_changes(document: dict, changes: list[dict]) -> None:
    index = {item["id"]: item for item in document["characters"]}
    for change in changes:
        character_id = change.get("character_id")
        if character_id not in index:
            raise ValueError(f"人物正典变更引用未知人物：{character_id}")
        index[character_id].update(change.get("patch", {}))


def apply_location_changes(document: dict, changes: list[dict]) -> None:
    index = {item["id"]: item for item in document["locations"]}
    for change in changes:
        operation = change.get("op")
        if operation == "add_location":
            location = change.get("location", {})
            if not location.get("id") or not location.get("name"):
                raise ValueError("add_location缺少location.id或location.name")
            if location["id"] in index:
                raise ValueError(f"地点ID已存在：{location['id']}")
            document["locations"].append(location)
            index[location["id"]] = location
        elif operation == "update_location":
            location_id = change.get("id")
            if location_id not in index:
                raise ValueError(f"地点不存在：{location_id}")
            index[location_id].update(change.get("patch", {}))
        elif operation == "add_edge":
            edge = change.get("edge", {})
            if edge.get("from") not in index or edge.get("to") not in index:
                raise ValueError("add_edge引用未知地点")
            document.setdefault("edges", []).append(edge)
        else:
            raise ValueError(f"未知location操作：{operation}")


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def apply_vehicle_changes(document, changes, location_ids):
    vehicles = document.setdefault("vehicles", {})
    for change in changes:
        vid = change.get("vehicle_id")
        op = change.get("op")
        if op == "add":
            if not vid or vid in vehicles:
                raise ValueError("车辆新增ID为空或已存在")
            vehicles[vid] = deepcopy(change.get("vehicle", {}))
        elif op == "update" and vid in vehicles:
            vehicles[vid] = deep_merge(vehicles[vid], change.get("patch", {}))
        else:
            raise ValueError("未知车辆或车辆操作")
        vehicle = vehicles[vid]
        if vehicle.get("location") not in location_ids:
            raise ValueError("车辆位置不存在")
        if not vehicle.get("type") or not vehicle.get("owner"):
            raise ValueError("车辆必须有类型和所有者")
        charge = vehicle.get("charge", {})
        if charge:
            amount, capacity = charge.get("amount"), charge.get("capacity")
            if not finite_number(amount) or not finite_number(capacity) or not 0 <= amount <= capacity:
                raise ValueError("车辆电量/燃料数量越界")
            if not charge.get("unit"):
                raise ValueError("车辆电量/燃料缺少单位")


def apply_delta(states, brief, delta, body_text):
    """成功返回全部新账本；失败抛ValueError。输入不变，因而可安全预检与重放。"""
    delta = deepcopy(delta)
    errors = plan_errors(brief)
    if errors:
        raise ValueError("；".join(errors))
    result = deepcopy(states)
    current = result["current"]
    chapter = brief["chapter"]
    if current.get("review_gate", {}).get("continue_writing_allowed") is False:
        raise ValueError("审稿门禁禁止继续；不能绕过状态名称")
    if chapter != current["next_chapter"] or delta.get("chapter") != chapter:
        raise ValueError("任务包、增量与当前章号不一致")
    if delta.get("schema_version") != FRAMEWORK_VERSION or delta.get("brief_revision_id") != brief["revision_id"]:
        raise ValueError("增量不是当前任务包版本；不得混用旧方案")
    if not delta.get("event_summary") or not delta.get("consequences"):
        raise ValueError("状态增量缺少摘要/后果")
    patch = delta.get("state_patch", {})
    protected = {"last_committed_chapter", "last_confirmed_chapter", "next_chapter", "review_gate", "knowledge_refs"}
    if protected.intersection(patch):
        raise ValueError("增量不得覆盖章号/门禁/知识索引等框架字段")
    clock = patch.get("story_clock", {})
    start = brief.get("time", {})
    for day, minute in [(clock.get("relative_day"), clock.get("minute_of_day")),
                        (start.get("relative_day"), start.get("start_minute"))]:
        if type(day) is not int or type(minute) is not int or not 0 <= minute < 1440:
            raise ValueError("起止时钟必须为整数且分钟在0至1439之间")
    if not clock.get("display"):
        raise ValueError("缺少结束时钟显示")
    old = current["story_clock"]
    start_pair = (start["relative_day"], start["start_minute"])
    end_pair = (clock["relative_day"], clock["minute_of_day"])
    if start_pair < (old["relative_day"], old["minute_of_day"]) or end_pair < start_pair:
        raise ValueError("时间倒退")
    hours = start.get("maximum_elapsed_hours", 6)
    if not finite_number(hours) or hours <= 0 or (hours > 6 and not brief.get("authorized_long")):
        raise ValueError("章节时长非法或超六小时未经授权")
    elapsed = (end_pair[0] - start_pair[0]) * 1440 + end_pair[1] - start_pair[1]
    if elapsed > hours * 60:
        raise ValueError("章节经过时间超过任务包上限")
    stage = patch.get("world_stage", current["world_stage"])
    if type(stage) is not int or stage not in {0, 1, 2, 3}:
        raise ValueError("世界阶段非法")
    if stage != current["world_stage"] and not delta.get("stage_change_authorization", "").strip():
        raise ValueError("阶段变化须附作者裁决依据，不能自行升级")

    character_ids = {x["id"] for x in result["characters"]["characters"]}
    for category in ("knowledge_changes", "open_thread_changes", "resource_changes", "vehicle_changes",
                     "character_arc_changes", "character_canon_changes", "location_changes"):
        for change in delta.get(category, []):
            problems = evidence_errors(change.get("evidence", []), body_text, category)
            if problems:
                raise ValueError("；".join(problems))
    evidence_map = delta.get("state_evidence", {})
    for key, value in patch.items():
        if value not in ({}, [], None) and value != current.get(key):
            problems = evidence_errors(evidence_map.get(key, []), body_text, "state_patch." + key)
            if problems:
                raise ValueError("；".join(problems))

    for change in delta.get("knowledge_changes", []):
        fact = change.get("fact", {}) if change.get("op") == "upsert" else change.get("patch", {})
        if change.get("op") != "retire":
            if fact.get("kind") not in {"observation", "report", "inference", "confirmed"}:
                raise ValueError("知识须区分观察、转述、推断、确证；计划不能写成事实")
            if not fact.get("known_by") or set(fact["known_by"]) - character_ids:
                raise ValueError("知识缺少合法知情人")
            fact["last_updated_chapter"] = chapter
            fact["source_chapter"] = chapter
            fact["evidence"] = change["evidence"]

    for change in delta.get("open_thread_changes", []):
        if change.get("op") == "open" and not change.get("thread", {}).get("topic"):
            raise ValueError("新线程须声明独立主题")
        if change.get("op") == "update":
            existing = next((x for x in result["threads"]["threads"] if x["id"] == change.get("id")), {})
            if any(change.get("patch", {}).get(k, existing.get(k)) != existing.get(k) for k in ("question", "topic")):
                raise ValueError("不得覆盖线程问题或主题；另开线程并保留关联")

    for change in delta.get("resource_changes", []):
        op = change.get("op")
        value = change.get("delta") if op == "adjust" else change.get("quantity") if op == "move" else change.get("item", {}).get("quantity")
        if not finite_number(value) or (op != "adjust" and value < 0):
            raise ValueError("物资数量必须为有限数字")
        if op == "move":
            inv = result["resources"]["inventories"]
            source = inv.get(change.get("from_inventory"), {}).get("items", {}).get(change.get("item_id"), {})
            target = inv.get(change.get("to_inventory"), {}).get("items", {}).get(change.get("item_id"))
            if target and source.get("unit") != target.get("unit"):
                raise ValueError("物资转移单位不一致")
    for change in delta.get("character_arc_changes", []):
        if change.get("character_id") not in character_ids:
            raise ValueError("人物动态引用未知人物")
    for change in delta.get("character_canon_changes", []):
        fields = set(change.get("patch", {}))
        if "first_appearance_chapter" in fields:
            if change["patch"]["first_appearance_chapter"] != chapter or change.get("character_id") not in brief.get("debut_character_ids", []):
                raise ValueError("首次登场须是本章获准登场人物且章号一致")
        if fields - {"first_appearance_chapter"} and not change.get("author_authorization", "").strip():
            raise ValueError("稳定人物设定变更须附作者授权，不得为适配正文改卡")
    for change in delta.get("location_changes", []):
        if change.get("op") == "update_location" and "facts" in change.get("patch", {}):
            old_location = next((x for x in result["locations"]["locations"] if x["id"] == change.get("id")), {})
            if any(fact not in change["patch"]["facts"] for fact in old_location.get("facts", [])):
                if not change.get("retirement_reason"):
                    raise ValueError("删除旧地点事实须说明失效原因，不能整组覆盖遗漏")

    apply_location_changes(result["locations"], delta.get("location_changes", []))
    locations = {x["id"] for x in result["locations"]["locations"]}
    if patch.get("location") not in locations:
        raise ValueError("结束地点不存在")
    for cid, lid in patch.get("character_locations", {}).items():
        if cid not in character_ids or lid not in locations:
            raise ValueError("人物位置引用未知人物/地点")
    if set(patch.get("present_characters", [])) - character_ids:
        raise ValueError("在场人物ID非法")
    apply_knowledge_changes(result["knowledge"], delta.get("knowledge_changes", []))
    apply_thread_changes(result["threads"], delta.get("open_thread_changes", []), chapter)
    apply_resource_changes(result["resources"], delta.get("resource_changes", []))
    apply_vehicle_changes(result["resources"], delta.get("vehicle_changes", []), locations)
    apply_arc_changes(result["arcs"], delta.get("character_arc_changes", []))
    apply_character_canon_changes(result["characters"], delta.get("character_canon_changes", []))
    if any(fact.get("status") not in {"active", "retired"} for fact in result["knowledge"]["facts"]):
        raise ValueError("知识状态非法")
    if any(thread.get("status") not in {"open", "resolved"} for thread in result["threads"]["threads"]):
        raise ValueError("线程状态非法")
    for inventory in result["resources"].get("inventories", {}).values():
        if inventory.get("location") not in locations:
            raise ValueError("物资位置不存在")
        for item in inventory.get("items", {}).values():
            if not finite_number(item.get("quantity")) or item["quantity"] < 0 or not item.get("unit"):
                raise ValueError("物资数量或单位非法")

    record = delta.get("style_record") or {}
    for field in ("scene_type", "conflict_source", "ending_type", "action_pattern", "choice_change"):
        if not record.get(field):
            raise ValueError("实际文风/推进记录缺少：" + field)
    if record["ending_type"] != brief.get("end_hook_type"):
        raise ValueError("实际结尾类型与方案不符；重编方案，不伪填标签")
    if record["action_pattern"] != brief.get("progress_contract", {}).get("action_pattern"):
        raise ValueError("实际行动模式与方案不符；重编并检查推进，不能只改标签")
    result["style"]["chapters"] = (result["style"].get("chapters", []) + [{"chapter": chapter, **record}])[-8:]
    planned = {brief[key]["id"] for key in ("major_event", "ambient_event") if brief.get(key)}
    used = set(delta.get("used_event_ids", []))
    if used - planned:
        raise ValueError("采用事件未在本章方案中；先重编任务包")
    for key in ("major_event", "ambient_event"):
        event = brief.get(key)
        if event and event["id"] in used:
            result["events"].setdefault("uses", []).append({"chapter": chapter, "event_id": event["id"], "scale": event["scale"]})
    updated = deep_merge(current, patch)
    updated.update({
        "knowledge_refs": [x["id"] for x in result["knowledge"]["facts"] if x.get("status") == "active"],
        "story_started": True, "last_committed_chapter": chapter, "last_confirmed_chapter": chapter,
        "next_chapter": chapter + 1,
    })
    result["current"] = updated
    return result

