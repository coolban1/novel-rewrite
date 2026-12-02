#!/usr/bin/env python3
"""生成可复现、带叙事因果的角色候选卡。只使用Python标准库。"""

from __future__ import annotations

import argparse
import json
import random
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "generators" / "character_rules.json"
SURNAMES = list("李王张刘陈杨赵黄周吴徐孙马朱胡郭何高林罗郑梁谢宋唐许韩冯邓曹彭曾肖田董袁潘蒋蔡余杜叶程苏魏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤")
FEMALE_GIVEN_YOUNG = [
    "静怡", "晓彤", "思雨", "佳琪", "欣妍", "诗涵", "雨欣", "雪晴", "星月", "茉莉", "白露", "小满",
    "以安", "若晴", "可欣", "嘉宁", "子涵", "语桐", "安然", "清妍", "依琳", "若曦", "梦琪", "心怡"
]
FEMALE_GIVEN_MATURE = [
    "晓芳", "晓丽", "雪梅", "红霞", "丽华", "文静", "慧敏", "静怡", "海燕", "飞燕", "茉莉", "丁香",
    "若梅", "以安", "晴晴", "杜鹃", "晓琴", "雅雯", "丽娟", "春燕", "佳慧", "秀云", "彩霞", "晨露"
]
MALE_GIVEN = [
    "志强", "建国", "建军", "永刚", "海涛", "明远", "大勇", "俊杰", "伟峰", "文斌", "浩然",
    "启明", "少华", "家豪", "庆国", "德胜", "向东", "卫民", "景川", "承志", "立新", "振华", "世杰",
    "国栋", "长顺", "金宝", "守业", "铁柱", "永昌", "绍辉", "志远", "宏达", "万山", "宝田",
    "学良", "广生", "春生", "福来", "玉堂", "金山", "有才", "长青"
]
CUP_DIFF = {letter: 10 + index * 2.5 for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}

# 固定角色已占用的职业/配偶职业，生成候选时排除，避免身份模糊
RESERVED_OCCUPATIONS = {"运动博主", "裱花学徒"}
RESERVED_SPOUSE_OCCUPATIONS = {"铝材厂工人"}

# 叙事化外貌提示：按体型/肤色/职业/风格各取一个可观察特征（供正文首现使用，非数据清单）
BODY_APPEARANCE = {
    "清瘦": "骨架明显，衣服在她身上晃晃荡荡",
    "苗条": "腰身收得利落，走路带风",
    "匀称": "肩背挺直，站姿很正",
    "微胖": "脸上带着点肉，笑起来眼睛弯成一条线",
    "肉感": "手臂和小腿都肉乎乎的，袖口勒出一道印子",
    "丰腴": "腰臀的弧度藏在宽大的外套下面",
    "圆润": "步子比旁人沉，走快了两颊就泛红",
    "肥胖": "呼吸比旁人重一些，上台阶要歇一歇",
}
BODY_APPEARANCE_EXTREME = "身形比门框都宽，转身时总要留出空当"
SKIN_APPEARANCE = {
    "雪白": "皮肤白得晃眼，是晒不到太阳的那种白",
    "白净": "皮肤白净，手背干干净净",
    "偏白": "肤色偏白，但看得出常在外头走",
    "嫩白": "皮肤嫩白，透着一点粉",
    "黄白": "肤色黄白，带着常年风吹的痕迹",
    "小麦色": "皮肤是晒出来的小麦色",
}
JOB_APPEARANCE = {
    ("护士", "药房", "护理"): "指节上有洗不掉的消毒水味",
    ("会计", "行政", "客服", "收银"): "手指干净，指甲修得整齐",
    ("面点", "饭店", "粮油", "厨师"): "围裙腰带上别着块布，手上总有洗不净的面粉",
    ("老师", "幼儿园"): "说话时会习惯性地先抬手",
    ("骑手", "司机", "驾校", "快递"): "手腕上有戴防晒袖套留下的印子",
    ("维修", "打印", "手机"): "指缝里带着干掉的油墨",
    ("花店", "宠物"): "衣领上粘着一片细小的花瓣或毛絮",
}
JOB_APPEARANCE_FALLBACK = ["衣角总是熨得平整", "袖口磨得发白，洗得干干净净"]
STYLE_APPEARANCE = {
    "清冷": "眼神淡淡的，不主动搭话",
    "文静": "说话前会先抿一下嘴",
    "倔强": "下巴微抬，像是随时准备反驳",
    "清纯": "看人的时候眼睛亮亮的，没什么防备",
    "邻家": "笑起来很家常，像楼下常见的那种邻居",
    "甜美": "声音软糯，尾音微微上扬",
    "温柔": "动作轻轻的，连关门都怕吵到人",
    "泼辣": "嗓门不小，说事的时候手会叉腰",
    "贤惠": "习惯性地整理手边的东西",
    "御姐": "站着的时候重心放在一只脚上，姿态从容",
    "飒爽": "步子大，说话干脆",
    "冷艳": "漂亮但不带笑，让人不敢多看",
    "风情": "眼波流转，走路时腰肢有起伏",
    "熟女": "举止大方，看人的目光坦荡",
}


def narrative_appearance(rng: random.Random, body: str, bmi: float, skin: str, job: str, style: str) -> str:
    parts = [BODY_APPEARANCE.get(body, "身形很普通")]
    if bmi >= 36:
        parts.append(BODY_APPEARANCE_EXTREME)
    parts.append(SKIN_APPEARANCE.get(skin, "肤色普通"))
    for tokens, sentence in JOB_APPEARANCE.items():
        if any(token in job for token in tokens):
            parts.append(sentence)
            break
    else:
        parts.append(rng.choice(JOB_APPEARANCE_FALLBACK))
    if style in STYLE_APPEARANCE:
        parts.append(STYLE_APPEARANCE[style])
    return "。".join(parts[:3]) + "。"


MALE_BODY_APPEARANCE = {
    "瘦弱": "骨架撑不起衣服，走路有点含胸",
    "精瘦": "干瘦，手臂上绷着筋",
    "匀称": "身板笔直，衣服合身",
    "壮实": "肩膀宽，胳膊粗，袖子绷着",
    "微胖": "肚子微微凸起，脸圆",
    "肥胖": "体重大，走几步就喘",
    "魁梧": "个头压人，站着像堵墙",
}
MALE_LOOKS_APPEARANCE = {
    "普通": "长相普通，扔人堆里认不出来",
    "端正": "五官周正，看着踏实",
    "斯文": "戴眼镜，说话慢条斯理",
    "粗犷": "胡子拉碴，嗓门粗",
    "凶相": "眉骨高，看人的眼神带着凶",
    "帅气": "轮廓好看，女人会多看他两眼",
    "憨厚": "一脸老实相，笑起来憨",
    "丑": [
        "五官不周正，门牙有些龅，笑起来不大好看",
        "脸上有道旧疤，眉眼挤在一起，看着不招人待见",
        "鼻子有点歪，皮肤糙，五官怎么摆都不协调",
        "眼小嘴大，牙齿发黄，凑近了能看见牙缝里的烟渍"
    ],
}
MALE_JOB_APPEARANCE = {
    ("消防员", "退伍军人", "保安"): "手掌全是厚茧，站姿笔直",
    ("货车司机", "外卖骑手", "快递员"): "手臂晒得黑红，袖口磨得发白",
    ("医生", "护士"): "手指干净，指甲修得短",
    ("电焊工", "维修工", "电工", "水暖工"): "手背上有烫疤，指缝带机油",
    ("教师",): "说话习惯先推一下眼镜",
    ("社区工作者",): "口袋里总揣着个本子",
    ("厨师",): "围裙上洗不净的油点子",
    ("会计", "仓库管理员"): "指节粗，惯用右手",
    ("失业者",): "衣服洗得发白，袖口起毛",
}
MALE_STYLE_APPEARANCE = {
    "粗犷": "嗓门大，说话带唾沫星子",
    "斯文": "话不多，但每句都在点上",
    "憨厚": "笑的时候先搓手",
    "阴沉": "很少抬头看人",
    "爽朗": "笑声隔着墙都能听见",
    "寡言": "半天憋不出一句话",
    "精明": "眼睛转得快，打量人先看兜",
    "莽撞": "走路带风，说干就干",
    "圆滑": "见谁都笑，话留三分",
    "老成": "话少事稳，像见过大风浪",
    "痞气": "走路晃着肩，说话带痞腔",
    "木讷": "嘴笨，急的时候只会挠头",
    "豪爽": "拍胸脯打包票，嗓门比谁都大",
    "幽默": "三句话不离笑话，能把人说笑",
    "温和": "说话慢声细气，从不跟人红脸",
    "精细": "做什么都先盘算，连水电表都记着数",
    "懦弱": "遇事先往后缩，眼神躲闪",
    "世故": "看人下菜碟，见什么人说什么话",
}


def male_narrative_appearance(rng: random.Random, body: str, looks: str, job: str, style: str) -> str:
    parts = [MALE_BODY_APPEARANCE.get(body, "身板普通")]
    looks_desc = MALE_LOOKS_APPEARANCE.get(looks, "长相普通")
    if isinstance(looks_desc, list):
        looks_desc = rng.choice(looks_desc)
    parts.append(looks_desc)
    for tokens, sentence in MALE_JOB_APPEARANCE.items():
        if any(token in job for token in tokens):
            parts.append(sentence)
            break
    else:
        parts.append(rng.choice(JOB_APPEARANCE_FALLBACK))
    if style in MALE_STYLE_APPEARANCE:
        parts.append(MALE_STYLE_APPEARANCE[style])
    return "。".join(parts[:3]) + "。"


def weighted_choice(rng: random.Random, mapping: dict[str, float]) -> str:
    return rng.choices(list(mapping), weights=list(mapping.values()), k=1)[0]


def age_from_bands(rng: random.Random, bands: list[dict]) -> int:
    band = rng.choices(bands, weights=[item["weight"] for item in bands], k=1)[0]
    return rng.randint(band["min"], band["max"])


def female_name(rng: random.Random, age: int) -> str:
    pool = FEMALE_GIVEN_YOUNG if age <= 29 else FEMALE_GIVEN_MATURE
    return rng.choice(SURNAMES) + rng.choice(pool)


def draw_cup(rng: random.Random, female_rules: dict) -> str:
    cup = weighted_choice(rng, female_rules["cup_weights"])
    if cup != "K":
        return cup
    index = ord("K") - ord("A")
    while index < 25 and rng.random() < female_rules["cup_tail_continue_probability"]:
        index += 1
    return chr(ord("A") + index)


def body_label(bmi: float) -> str:
    if bmi < 18.5:
        return "清瘦"
    if bmi < 20.5:
        return "苗条"
    if bmi < 22.5:
        return "匀称"
    if bmi < 24:
        return "微胖"
    if bmi < 26:
        return "肉感"
    if bmi < 28.5:
        return "丰腴"
    if bmi < 31:
        return "圆润"
    return "肥胖"


def marital_status(rng: random.Random, age: int) -> str:
    roll = rng.random()
    if age <= 22:
        return "未婚" if roll < 0.85 else "已婚"
    if age <= 29:
        if roll < 0.45:
            return "未婚"
        return "已婚" if roll < 0.95 else "离异"
    if roll < 0.10:
        return "未婚"
    if roll < 0.70:
        return "已婚"
    return "离异" if roll < 0.95 else "丧偶"


def child_count(rng: random.Random, marital: str) -> int:
    if marital == "未婚":
        return 0
    roll = rng.random()
    if roll < 0.30:
        return 0
    return 1 if roll < 0.75 else 2


def skill_for_job(rng: random.Random, job: str, fallback: list[str]) -> str:
    if any(token in job for token in ["护士", "药房", "医院", "护理"]):
        return "基础护理"
    if any(token in job for token in ["会计", "行政", "客服", "收银", "管理员", "运营"]):
        return "记账与物资盘点"
    if any(token in job for token in ["骑手", "司机", "驾校", "快递"]):
        return rng.choice(["驾驶", "地图记录"])
    if any(token in job for token in ["维修", "打印", "手机"]):
        return "修理小电器"
    if any(token in job for token in ["老师", "幼儿园"]):
        return rng.choice(["儿童照护", "组织排队和分工"])
    if any(token in job for token in ["裱花", "面点", "饭店", "粮油"]):
        return "做饭与食物保存"
    return rng.choice(fallback)


def aesthetic_tier(age: int, skin: str, cup: str, looks: str, bmi: float, tier_rules: dict) -> tuple[str, list[str]]:
    if age < tier_rules["age_min"] or age > tier_rules["age_max"]:
        return "不入眼", ["年龄超出陆衡的主观门槛"]
    reasons: list[str] = []
    cup_index = ord(cup) - ord("A")
    if cup_index >= ord(tier_rules["first_tier_min_cup"]) - ord("A"):
        reasons.append("G杯以上")
    if reasons:
        return "第一档", reasons
    if looks == tier_rules["second_tier_looks"]:
        return "第二档", ["顶美"]
    if cup_index >= ord(tier_rules["prey_min_cup"]) - ord("A"):
        return "猎物档", ["E杯以上"]
    return "不入眼", ["未达到主观分级条件"]


def female_candidate(rng: random.Random, rules: dict, stage: int, index: int, template_override: dict | None = None) -> dict:
    female = rules["female"]
    narrative = rules["narrative"]
    age = age_from_bands(rng, female["age_bands"])
    height_band = rng.choices(female["height_bands"], weights=[b["weight"] for b in female["height_bands"]], k=1)[0]
    height = gauss_clamped(rng, height_band["mean"], 1.5, height_band["min"], height_band["max"])
    cup = draw_cup(rng, female)
    diff = CUP_DIFF[cup]
    noise = rng.gauss(0, 1.2)
    bmi = 15 + (diff - 9 - noise) / 1.1
    minimum_for_weight = female["minimum_weight_kg"] / ((height / 100) ** 2)
    bmi = round(max(female["minimum_bmi"], minimum_for_weight, min(female["maximum_bmi"], bmi)), 1)
    weight = round(bmi * (height / 100) ** 2, 1)
    under = max(58.0, min(92.0, 60 + (bmi - 15) * 1.4 + (height - 160) * 0.15))
    bust = round(under + diff, 1)
    waist = round(55 + (bmi - 15) * 1.9, 1)
    hip = round(80 + (bmi - 15) * 1.8, 1)
    body = body_label(bmi)

    job_environment = rng.choices(["indoor", "outdoor"], weights=[82, 18], k=1)[0]
    job_pool = [j for j in female["jobs"][job_environment] if j not in RESERVED_OCCUPATIONS]
    job = rng.choice(job_pool or female["jobs"][job_environment])
    skin_weights = female["skin_outdoor_weights"] if job_environment == "outdoor" else female["skin_indoor_weights"]
    skin = weighted_choice(rng, skin_weights)
    looks = weighted_choice(rng, female["looks_weights"])
    style = rng.choice(female["styles_by_body"].get(body) or female["styles_independent"])
    marital = marital_status(rng, age)
    children = child_count(rng, marital)
    tier, tier_reasons = aesthetic_tier(age, skin, cup, looks, bmi, female["aesthetic_tier_rules"])
    name = female_name(rng, age)

    dependents: list[str] = []
    if children:
        dependents.append(f"{children}个孩子")
    template = template_override or rng.choice(narrative["coherence_templates"][str(stage)])
    reserve_level = weighted_choice(rng, female["reserve_weights"])
    if template_override is None and reserve_level in {"很主动", "放得开"} and rng.random() < 0.6:
        entry_cause = rng.choice({
            0: ["店铺交易产生交集", "邻里事务产生交集"],
            1: ["封控中寻求药物", "因职业技能被邻居求助"],
            2: ["以技能换取食物", "带着关键路线或物资情报"],
            3: ["带着稀缺技能寻求庇护", "为被扣押的家人寻找筹码"],
        }[stage])
    else:
        entry_cause = template["entry_cause"]
    goal = template["current_goal"]
    pressure = template["immediate_pressure"]
    if marital != "已婚" and pressure.startswith("丈夫或父母"):
        pressure = pressure.replace("丈夫或父母", "父母", 1)
    effective_template = dict(template)
    effective_template["immediate_pressure"] = pressure
    resource = template["resource_or_leverage"]
    boundary = template["boundary"]
    secret = rng.choice(narrative["secrets_by_stage"][str(stage)])
    attitude = rng.choice(narrative["initial_attitudes"])
    skill = skill_for_job(rng, job, narrative["survival_skills"])
    spouse = None
    spouse_status = None
    marital_note = None
    if marital == "已婚":
        spouse_pool = [j for j in female["spouse_jobs"] if j not in RESERVED_SPOUSE_OCCUPATIONS]
        spouse = rng.choice(spouse_pool or female["spouse_jobs"])
        spouse_status = weighted_choice(rng, narrative["spouse_status_by_stage"][str(stage)])
    elif marital == "丧偶":
        marital_note = "配偶已故（角色背景设定，非剧情处理）"
    family_background = rng.choice(female["family_backgrounds"])
    knows_lu_heng = (
        "旧相识" if entry_cause == "旧有熟人关系重新联系"
        else weighted_choice(rng, narrative["knows_pool_by_stage"][str(stage)])
    )
    fertility_intent = weighted_choice(rng, female["fertility_intent_weights"])
    intimacy_experience = weighted_choice(rng, female["intimacy_experience_weights"])

    return {
        "candidate_id": f"female-{index:02d}",
        "canon_status": "candidate_requires_user_confirmation",
        "name": name,
        "gender": "女",
        "age": age,
        "occupation": job,
        "marital_status": marital,
        "spouse_occupation": spouse,
        "spouse_status": spouse_status,
        "marital_note": marital_note,
        "children": children,
        "family_background": family_background,
        "dependents": dependents,
        "knows_lu_heng": knows_lu_heng,
        "relationship_checks": ["已婚角色的配偶状态必须在正文引入前核实，不能默认死亡、失踪或主动让出关系"] if marital == "已婚" else [],
        "narrative": {
            "coherence_template": effective_template,
            "entry_cause": entry_cause,
            "current_goal": goal,
            "immediate_pressure": pressure,
            "survival_skill": skill,
            "resource_or_leverage": resource,
            "boundary": boundary,
            "hidden_information": secret,
            "initial_attitude_to_lu_heng": attitude,
            "causal_chain": f"因为“{pressure}”，她通过“{entry_cause}”进入场景；她想“{goal}”，可交换的是“{resource}”，同时坚持“{boundary}”。"
        },
        "appearance": {
            "height_cm": height,
            "weight_kg": weight,
            "bmi": bmi,
            "measurements_cm": {"bust": bust, "waist": waist, "hip": hip},
            "cup": cup,
            "body_type": body,
            "skin": skin,
            "looks": looks,
            "style": style,
            "narrative_appearance": narrative_appearance(rng, body, bmi, skin, job, style)
        },
        "cycle_tracking": weighted_choice(rng, narrative["cycle_tracking_weights"]),
        "reserve_level": reserve_level,
        "reserve": female["reserve_levels"][reserve_level],
        "fertility_intent": fertility_intent,
        "fertility_intent_note": female["fertility_intent_levels"][fertility_intent],
        "intimacy_experience": intimacy_experience,
        "intimacy_experience_note": female["intimacy_experience_levels"][intimacy_experience],
        "lu_heng_subjective_tier": tier,
        "tier_reasons": tier_reasons,
        "relationship_rule": "分级只代表陆衡的主观注意，不决定她的选择或关系结果"
    }


def gauss_clamped(rng: random.Random, mean: float, sd: float, lo: float, hi: float) -> float:
    value = rng.gauss(mean, sd)
    return round(min(hi, max(lo, value)), 1)


def weighted_sample_n(rng: random.Random, mapping: dict, n: int) -> list:
    pool = list(mapping)
    out: list = []
    for _ in range(min(n, len(pool))):
        weights = [mapping[x] for x in pool]
        chosen = rng.choices(pool, weights=weights, k=1)[0]
        out.append(chosen)
        pool.remove(chosen)
    return out


def male_candidate(rng: random.Random, rules: dict, stage: int, index: int, template_override: dict | None = None) -> dict:
    male = rules["male"]
    narrative = rules["narrative"]
    # 关联链：年龄先行（职业/驱动力/体型都依赖年龄带）
    age = age_from_bands(rng, male["age_bands"])
    age_band = "young" if age < 30 else ("middle" if age < 45 else "older")
    desire = weighted_choice(rng, male["desire_weights"])
    # 驱动力：按年龄带加权抽取，再叠加欲望联动（极度好色→欲望第一，好色→欲望第二，冷淡/克制→无欲望）
    band_drives = male["drives_by_age"][age_band]
    non_desire_band = {k: v for k, v in band_drives.items() if k != "欲望"}
    drives = weighted_sample_n(rng, band_drives, 3)
    if desire == "极度好色":
        drives = [d for d in drives if d != "欲望"]
        drives.insert(0, "欲望")
    elif desire == "好色":
        drives = [d for d in drives if d != "欲望"]
        drives.insert(1, "欲望")
    elif desire in {"冷淡", "克制"}:
        drives = weighted_sample_n(rng, non_desire_band, 3)
    if len(drives) < 3:
        drives += weighted_sample_n(rng, non_desire_band, 3 - len(drives))
    # 职业：按年龄带加权
    job = weighted_choice(rng, male["occupations_by_age"][age_band])
    mapped_role = male["job_function_map"].get(job)
    functional_role = mapped_role if mapped_role else "普通劳动力"
    # 体型：年龄带权重 + 职业偏移
    body_weights = dict(male["body_types_by_age"][age_band])
    for body_kind, delta in male.get("body_shift_by_job", {}).get(job, {}).items():
        body_weights[body_kind] = max(0, body_weights.get(body_kind, 0) + delta)
    body = weighted_choice(rng, body_weights)
    # 床上风格：按好色程度加权 + 相貌偏移 + 风格偏移（人格一致性）
    looks = weighted_choice(rng, male["looks_weights"])
    style_base = dict(male["style_weights"])
    for kind, delta in male.get("drives_style_shift", {}).get(drives[0], {}).items():
        style_base[kind] = max(0, style_base.get(kind, 0) + delta)
    style = weighted_choice(rng, style_base)
    style_weights = dict(male["sex_style_by_desire"][desire])
    for kind, delta in male.get("sex_style_shift_by_looks", {}).get(looks, {}).items():
        style_weights[kind] = max(0, style_weights.get(kind, 0) + delta)
    for kind, delta in male.get("style_sex_style_shift", {}).get(style, {}).items():
        style_weights[kind] = max(0, style_weights.get(kind, 0) + delta)
    sex_style = weighted_choice(rng, style_weights)
    # 作恶倾向：按世界阶段加权 + 相貌/床上风格/好色程度/风格偏移
    pred_weights = dict(male["predation_weights_by_stage"][str(stage)])
    for shift_key, shifts in male.get("predation_shift", {}).items():
        if shift_key == "looks":
            cur = looks
        elif shift_key == "sex_style":
            cur = sex_style
        else:
            cur = desire
        for kind, delta in shifts.get(cur, {}).items():
            pred_weights[kind] = max(0, pred_weights.get(kind, 0) + delta)
    for kind, delta in male.get("style_predation_shift", {}).get(style, {}).items():
        pred_weights[kind] = max(0, pred_weights.get(kind, 0) + delta)
    for kind, delta in male.get("drives_predation_shift", {}).get(drives[0], {}).items():
        pred_weights[kind] = max(0, pred_weights.get(kind, 0) + delta)
    predation = weighted_choice(rng, pred_weights)
    preference = None if desire in {"冷淡", "克制"} and rng.random() < 0.6 else rng.choice(male["attraction_preferences"])
    template = template_override or rng.choice(narrative["coherence_templates"][str(stage)])
    # 目标：40% 按功能位候选池替换（保留模板多样性）
    if template_override is None and rng.random() < 0.4:
        goal_pool = male.get("goals_by_role", {}).get(functional_role, [])
        if goal_pool:
            template = dict(template)
            template["current_goal"] = rng.choice(goal_pool)
    height_band = rng.choices(male["height_bands"], weights=[b["weight"] for b in male["height_bands"]], k=1)[0]
    height = gauss_clamped(rng, height_band["mean"], 1.8, height_band["min"], height_band["max"])
    penis = male["penis"]
    erect = gauss_clamped(rng, penis["erect_mean"], penis["erect_sd"], penis["erect_min"], penis["erect_max"])
    flaccid = gauss_clamped(rng, erect * penis["flaccid_ratio"], penis["flaccid_sd"], penis["flaccid_min"], penis["flaccid_max"])
    knows_lu_heng = (
        "旧相识" if template["entry_cause"] == "旧有熟人关系重新联系"
        else weighted_choice(rng, narrative["knows_pool_by_stage"][str(stage)])
    )
    return {
        "candidate_id": f"male-{index:02d}",
        "canon_status": "candidate",
        "name": rng.choice(SURNAMES) + rng.choice(MALE_GIVEN),
        "gender": "男",
        "age": age,
        "occupation": job,
        "functional_role": functional_role,
        "drives": {"primary": drives[0], "secondary": drives[1], "suppressed": drives[2]},
        "desire_level": desire,
        "attraction_preference": preference,
        "sex_style": sex_style,
        "sex_style_note": male["sex_style_levels"][sex_style],
        "predation_level": predation,
        "predation_note": male["predation_levels"][predation],
        "knows_lu_heng": knows_lu_heng,
        "appearance": {
            "height_cm": height,
            "body_type": body,
            "penis_erect_cm": erect,
            "penis_flaccid_cm": flaccid,
            "looks": looks,
            "style": style,
            "narrative_appearance": male_narrative_appearance(rng, body, looks, job, style)
        },
        "narrative": {
            "coherence_template": template,
            "entry_cause": template["entry_cause"],
            "current_goal": template["current_goal"],
            "immediate_pressure": template["immediate_pressure"],
            "resource_or_leverage": template["resource_or_leverage"],
            "boundary": template["boundary"],
            "hidden_information": rng.choice(narrative["secrets_by_stage"][str(stage)])
        },
        "generation_note": "性欲只是驱动力之一，行动优先由主要目标和压力决定"
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成可复现、带叙事动机的角色候选")
    parser.add_argument("--gender", choices=["female", "male"], default="female")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--stage", type=int, choices=range(0, 4), default=0)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.count < 1 or args.count > 50:
        raise SystemExit("--count 必须在1到50之间")
    seed = args.seed if args.seed is not None else secrets.randbits(63)
    rng = random.Random(seed)
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    builder = female_candidate if args.gender == "female" else male_candidate
    canon_path = ROOT / "canon" / "characters.json"
    canon_names = {
        item.get("name")
        for item in json.loads(canon_path.read_text(encoding="utf-8")).get("characters", [])
        if item.get("name")
    }
    candidates: list[dict] = []
    used_names = set(canon_names)
    used_givens: set[str] = set()
    templates = list(rules["narrative"]["coherence_templates"][str(args.stage)])
    rng.shuffle(templates)
    for index in range(1, args.count + 1):
        template = templates[(index - 1) % len(templates)]
        for _ in range(100):
            candidate = builder(rng, rules, args.stage, index, template)
            if candidate["name"] in used_names:
                continue
            given = candidate["name"][1:]
            given_pool_size = len(MALE_GIVEN) if args.gender == "male" else len(FEMALE_GIVEN_YOUNG + FEMALE_GIVEN_MATURE)
            if given in used_givens and len(used_givens) < given_pool_size:
                continue
            used_names.add(candidate["name"])
            used_givens.add(given)
            candidates.append(candidate)
            break
        else:
            raise SystemExit("无法在100次内生成不重复姓名")
    payload = {
        "schema_version": 1,
        "seed": seed,
        "stage": args.stage,
        "gender": args.gender,
        "count": args.count,
        "candidates": candidates,
        "instruction": "候选仅供过目。用户确认前不得写入人物正典或正文。"
    }
    output = args.output or ROOT / "reports" / f"character_candidates_{seed}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "seed": seed, "count": args.count}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
