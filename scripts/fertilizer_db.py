"""
Taiwan Fertilizer Database, Custom Fertilizer Handler, Nutrient Credit Solver, and Split-Stage Allocation Engine
包含台灣常見單肥、台肥複肥資料庫、養分 Credit 扣除 (堆肥/前作殘體/灌溉水/已施肥)、單次施用安全限額檢核與 rule_id 可追溯性引擎
"""

from typing import Dict, Any, List, Optional, Tuple, Union

# 台灣常見肥料資料庫 (名稱: {n: %, p: %, k: %, category: 'single'|'compound'|'organic'|'conditioner', note: ''})
FERTILIZER_DATABASE: Dict[str, Dict[str, Any]] = {
    # --- 單質肥料 ---
    "尿素": {"n": 46.0, "p": 0.0, "k": 0.0, "category": "single", "note": "高氮單肥，不可與石灰同時混合施用"},
    "硫酸錏": {"n": 21.0, "p": 0.0, "k": 0.0, "category": "single", "note": "生理酸性氮肥，適合中鹼性土壤"},
    "過磷酸鈣": {"n": 0.0, "p": 18.0, "k": 0.0, "category": "single", "note": "單質磷肥，溶解度好，適合做基肥"},
    "重過磷酸鈣": {"n": 0.0, "p": 46.0, "k": 0.0, "category": "single", "note": "高濃度單質磷肥"},
    "氯化鉀": {"n": 0.0, "p": 0.0, "k": 60.0, "category": "single", "note": "高鉀單肥，忌氯作物（如水蜜桃、菸草）請改用硫酸鉀"},
    "硫酸鉀": {"n": 0.0, "p": 0.0, "k": 50.0, "category": "single", "note": "高品質硫酸基鉀肥，適合各類果樹蔬菜"},

    # --- 台肥常見複合肥料 ---
    "台肥1號": {"n": 20.0, "p": 5.0, "k": 10.0, "category": "compound", "note": "高氮型複肥，適合營養生長期與水稻追肥"},
    "台肥5號": {"n": 16.0, "p": 9.0, "k": 14.0, "category": "compound", "note": "含12%有機質，促進根系發育與微生素活性"},
    "台肥39號": {"n": 12.0, "p": 18.0, "k": 12.0, "category": "compound", "note": "高磷型複肥，極適合做各類作物作畦前基肥"},
    "台肥43號": {"n": 15.0, "p": 15.0, "k": 15.0, "category": "compound", "note": "通用均衡型 (15-15-15-4-8)，含4%氧化鎂及8%有機質"},
    "硝錏基特1號": {"n": 20.0, "p": 5.0, "k": 10.0, "category": "compound", "note": "硝態氮肥速效型，作物吸收快"},
    "硝錏基特5號": {"n": 16.0, "p": 9.0, "k": 14.0, "category": "compound", "note": "硝態氮速效果樹追肥"},
    "硝錏基特43號": {"n": 15.0, "p": 15.0, "k": 15.0, "category": "compound", "note": "硝態氮通用型複肥"},

    # --- 有機與土壤改良資材 ---
    "苦土石灰": {"n": 0.0, "p": 0.0, "k": 0.0, "category": "conditioner", "note": "含碳酸鈣與碳酸鎂，酸性土壤調適資材"},
    "禽畜糞堆肥": {"n": 2.0, "p": 2.0, "k": 2.0, "category": "organic", "note": "基礎有機質肥料（一般約 2-2-2）"}
}


class FertilizerItem:
    def __init__(self, name: str, n_pct: float, p_pct: float, k_pct: float, category: str = "custom", note: str = ""):
        from validate_fertilizer import number
        if not all(number(v, 0, 100) for v in (n_pct, p_pct, k_pct)):
            raise ValueError('Fertilizer percentages must be finite in [0,100]')
        self.name = name
        self.n_pct = n_pct
        self.p_pct = p_pct
        self.k_pct = k_pct
        self.category = category
        self.note = note


class RuleSourceMeta:
    def __init__(
        self,
        rule_id: str = "UNVERIFIED",
        source: str = "REQUIRES_EXPERT_REVIEW",
        version: str = "UNVERIFIED",
        formula: str = "Total_NPK = Base_NPK * Soil_Factors - Nutrient_Credits"
    ):
        self.rule_id = rule_id
        self.source = source
        self.version = version
        self.formula = formula

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "source": self.source,
            "version": self.version,
            "formula": self.formula
        }


def resolve_fertilizers(custom_fertilizers: Optional[List[Dict[str, Any]]] = None) -> Dict[str, FertilizerItem]:
    """組裝預設與自訂肥料清單"""
    db = {}
    for name, data in FERTILIZER_DATABASE.items():
        db[name] = FertilizerItem(name, data["n"], data["p"], data["k"], data["category"], data["note"])

    if custom_fertilizers:
        for cf in custom_fertilizers:
            c_name = cf.get("name", "自訂肥料")
            db[c_name] = FertilizerItem(
                name=c_name,
                n_pct=float(cf.get("n", 0.0)),
                p_pct=float(cf.get("p", 0.0)),
                k_pct=float(cf.get("k", 0.0)),
                category="custom",
                note=cf.get("note", "使用者自訂成分肥料")
            )
    return db


def calculate_nutrient_credits(
    credit_input: Optional[Dict[str, Any]],
    ha_area: float,
    rule_meta: Optional[RuleSourceMeta] = None
) -> Dict[str, Any]:
    """
    計算四項養分 Credits (堆肥、前作殘體、灌溉水、已施肥)。
    若利用率 (avail_rate) 未知，以 [conservative, optimistic] 範圍呈現。
    """
    rule_id = rule_meta.rule_id if rule_meta else "CREDIT-RULE-STD"
    
    if not credit_input:
        return {
            "has_credits": False,
            "min_credits_kg": [0.0, 0.0, 0.0],
            "max_credits_kg": [0.0, 0.0, 0.0],
            "applied_credits_kg": [0.0, 0.0, 0.0],
            "credit_details": [],
            "rule_meta": {
                "rule_id": f"{rule_id}-NONE",
                "source": "養分 Credit 扣除規範",
                "version": "1.0",
                "formula": "Nutrient_Credit = 0.0 (未提供額外養分來源)"
            }
        }

    credit_details = []
    min_n, max_n = 0.0, 0.0
    min_p, max_p = 0.0, 0.0
    min_k, max_k = 0.0, 0.0

    # 1. 堆肥有機肥 Credit (compost)
    compost_kg = float(credit_input.get("compost_kg", 0.0))
    if compost_kg > 0:
        npk_pct = credit_input.get("compost_npk_pct", [2.0, 2.0, 2.0])
        raw_n = compost_kg * (npk_pct[0] / 100.0)
        raw_p = compost_kg * (npk_pct[1] / 100.0)
        raw_k = compost_kg * (npk_pct[2] / 100.0)

        rate = credit_input.get("compost_avail_rate", None)
        if rate is not None:
            r_min, r_max = float(rate), float(rate)
            rate_str = f"確切可利用率 {rate*100:.0f}%"
        else:
            r_min, r_max = 0.20, 0.40  # NPK 礦化率約 20% - 40%
            rate_str = "未提供確切利用率，採用礦化率範圍 [20%, 40%] 估算"

        c_min_n, c_max_n = raw_n * r_min, raw_n * r_max
        c_min_p, c_max_p = raw_p * r_min, raw_p * r_max
        c_min_k, c_max_k = raw_k * r_max, raw_k * r_max  # 鉀全可利用

        min_n += c_min_n; max_n += c_max_n
        min_p += c_min_p; max_p += c_max_p
        min_k += c_min_k; max_k += c_max_k

        credit_details.append({
            "source_type": "有機肥/堆肥 (compost)",
            "item_desc": f"施用堆肥 {compost_kg} kg ({npk_pct[0]}-{npk_pct[1]}-{npk_pct[2]}%)",
            "n_credit_range_kg": [round(c_min_n, 2), round(c_max_n, 2)],
            "p_credit_range_kg": [round(c_min_p, 2), round(c_max_p, 2)],
            "k_credit_range_kg": [round(c_min_k, 2), round(c_max_k, 2)],
            "note": rate_str
        })

    # 2. 前作殘體 Credit (crop_residue)
    residue_npk = credit_input.get("crop_residue_npk_kg", [0.0, 0.0, 0.0])
    if any(x > 0 for x in residue_npk):
        min_n += residue_npk[0] * 0.7; max_n += residue_npk[0] * 1.0
        min_p += residue_npk[1] * 0.7; max_p += residue_npk[1] * 1.0
        min_k += residue_npk[2] * 0.8; max_k += residue_npk[2] * 1.0
        credit_details.append({
            "source_type": "前作綠肥/殘體 (crop_residue)",
            "item_desc": f"殘體養分 N:{residue_npk[0]}kg, P₂O₅:{residue_npk[1]}kg, K₂O:{residue_npk[2]}kg",
            "n_credit_range_kg": [round(residue_npk[0]*0.7, 2), round(residue_npk[0], 2)],
            "p_credit_range_kg": [round(residue_npk[1]*0.7, 2), round(residue_npk[1], 2)],
            "k_credit_range_kg": [round(residue_npk[2]*0.8, 2), round(residue_npk[2], 2)],
            "note": "考量分解速率折算有效養分"
        })

    # 3. 灌溉水 Credit (irrigation_water)
    water_npk = credit_input.get("irrigation_water_npk_kg", [0.0, 0.0, 0.0])
    if any(x > 0 for x in water_npk):
        min_n += water_npk[0]; max_n += water_npk[0]
        min_p += water_npk[1]; max_p += water_npk[1]
        min_k += water_npk[2]; max_k += water_npk[2]
        credit_details.append({
            "source_type": "灌溉水質養分 (irrigation_water)",
            "item_desc": f"水質帶入養分 N:{water_npk[0]}kg, P₂O₅:{water_npk[1]}kg, K₂O:{water_npk[2]}kg",
            "n_credit_range_kg": [round(water_npk[0], 2), round(water_npk[0], 2)],
            "p_credit_range_kg": [round(water_npk[1], 2), round(water_npk[1], 2)],
            "k_credit_range_kg": [round(water_npk[2], 2), round(water_npk[2], 2)],
            "note": "灌溉水帶入之水溶性養分 100% 計入 Credit"
        })

    # 4. 已施化肥 Credit (applied_fertilizer)
    applied_npk = credit_input.get("applied_fertilizer_npk_kg", [0.0, 0.0, 0.0])
    if any(x > 0 for x in applied_npk):
        min_n += applied_npk[0]; max_n += applied_npk[0]
        min_p += applied_npk[1]; max_p += applied_npk[1]
        min_k += applied_npk[2]; max_k += applied_npk[2]
        credit_details.append({
            "source_type": "本季已施化肥 (applied_fertilizer)",
            "item_desc": f"已施用養分 N:{applied_npk[0]}kg, P₂O₅:{applied_npk[1]}kg, K₂O:{applied_npk[2]}kg",
            "n_credit_range_kg": [round(applied_npk[0], 2), round(applied_npk[0], 2)],
            "p_credit_range_kg": [round(applied_npk[1], 2), round(applied_npk[1], 2)],
            "k_credit_range_kg": [round(applied_npk[2], 2), round(applied_npk[2], 2)],
            "note": "已施化肥 100% 自本期總需求量扣除"
        })

    # 預設最終採保守/平均值作為主要扣減量，同時保留範圍
    avg_n = (min_n + max_n) / 2.0
    avg_p = (min_p + max_p) / 2.0
    avg_k = (min_k + max_k) / 2.0

    return {
        "has_credits": True,
        "min_credits_kg": [round(min_n, 2), round(min_p, 2), round(min_k, 2)],
        "max_credits_kg": [round(max_n, 2), round(max_p, 2), round(max_k, 2)],
        "applied_credits_kg": [round(avg_n, 2), round(avg_p, 2), round(avg_k, 2)],
        "credit_details": credit_details,
        "rule_meta": {
            "rule_id": f"{rule_id}-CREDIT",
            "source": "REQUIRES_EXPERT_REVIEW",
            "version": "UNVERIFIED",
            "formula": "Nutrient_Credit_Total = ∑(Organic_Mineralized + Residue + Irrigation + Applied)"
        }
    }


def solve_stage_fertilizer_weights(
    stage_name: str,
    n_req_kg: float,
    p_req_kg: float,
    k_req_kg: float,
    available_fertilizers: Dict[str, FertilizerItem],
    user_preferred_names: Optional[List[str]] = None,
    ha_area: float = 1.0
) -> Dict[str, Any]:
    """
    計算某特定階段（如基肥或追肥）為滿足 (n_req_kg, p_req_kg, k_req_kg) 所需之實體肥料重量 (kg)
    並包含單次施用安全限額檢核 (Rule 8: 單次 N <= 40kg/ha, K2O <= 50kg/ha)
    """
    result_items = []
    supplied_n = 0.0
    supplied_p = 0.0
    supplied_k = 0.0
    safety_warnings = []

    # 單次安全上限檢核 (Rule 8)
    if "追" in stage_name:
        max_single_n = 40.0 * ha_area
        max_single_k = 50.0 * ha_area
        if n_req_kg > max_single_n:
            safety_warnings.append(
                f"【單次施用安全警告】{stage_name} 單次氮素需求 ({n_req_kg:.1f}kg) 超出建議單次安全上限 ({max_single_n:.1f}kg，即 40kg/ha)。強烈建議拆分為 2 次少量多餐施用，防止肥害！"
            )
        if k_req_kg > max_single_k:
            safety_warnings.append(
                f"【單次施用安全警告】{stage_name} 單次鉀素需求 ({k_req_kg:.1f}kg) 超出建議單次安全上限 ({max_single_k:.1f}kg，即 50kg/ha)。建議分次追施。"
            )

    # 1. 決定該階段使用的肥料候選清單
    candidate_names = user_preferred_names if user_preferred_names else []

    if not candidate_names:
        if "基" in stage_name or p_req_kg > 0:
            candidate_names = ["台肥39號", "尿素", "氯化鉀"]
        else:
            candidate_names = ["尿素", "台肥1號", "硫酸鉀"]

    fert_pool = [available_fertilizers[n] for n in candidate_names if n in available_fertilizers]
    if not fert_pool and not user_preferred_names:
        fert_pool = [
            available_fertilizers.get("尿素", FertilizerItem("尿素", 46, 0, 0)),
            available_fertilizers.get("過磷酸鈣", FertilizerItem("過磷酸鈣", 0, 18, 0)),
            available_fertilizers.get("氯化鉀", FertilizerItem("氯化鉀", 0, 0, 60))
        ]

    rem_n = n_req_kg
    rem_p = p_req_kg
    rem_k = k_req_kg

    # P 補充
    p_ferts = [f for f in fert_pool if f.p_pct > 0]
    if rem_p > 0 and p_ferts:
        best_p_fert = max(p_ferts, key=lambda x: x.p_pct)
        wt = (rem_p / (best_p_fert.p_pct / 100.0))
        
        n_provided = wt * (best_p_fert.n_pct / 100.0)
        p_provided = wt * (best_p_fert.p_pct / 100.0)
        k_provided = wt * (best_p_fert.k_pct / 100.0)

        result_items.append({
            "fertilizer_name": best_p_fert.name,
            "weight_kg": wt,
            "npk_ratio": f"{best_p_fert.n_pct:.1f}-{best_p_fert.p_pct:.1f}-{best_p_fert.k_pct:.1f}",
            "note": best_p_fert.note
        })
        supplied_n += n_provided; supplied_p += p_provided; supplied_k += k_provided
        rem_n = max(0.0, rem_n - n_provided)
        rem_p = max(0.0, rem_p - p_provided)
        rem_k = max(0.0, rem_k - k_provided)

    # N 補充
    n_ferts = [f for f in fert_pool if f.n_pct > 0]
    if rem_n > 0 and n_ferts:
        best_n_fert = max(n_ferts, key=lambda x: x.n_pct)
        wt = (rem_n / (best_n_fert.n_pct / 100.0))

        n_provided = wt * (best_n_fert.n_pct / 100.0)
        p_provided = wt * (best_n_fert.p_pct / 100.0)
        k_provided = wt * (best_n_fert.k_pct / 100.0)

        result_items.append({
            "fertilizer_name": best_n_fert.name,
            "weight_kg": wt,
            "npk_ratio": f"{best_n_fert.n_pct:.1f}-{best_n_fert.p_pct:.1f}-{best_n_fert.k_pct:.1f}",
            "note": best_n_fert.note
        })
        supplied_n += n_provided; supplied_p += p_provided; supplied_k += k_provided
        rem_n = max(0.0, rem_n - n_provided)
        rem_p = max(0.0, rem_p - p_provided)
        rem_k = max(0.0, rem_k - k_provided)

    # K 補充
    k_ferts = [f for f in fert_pool if f.k_pct > 0]
    if rem_k > 0 and k_ferts:
        best_k_fert = max(k_ferts, key=lambda x: x.k_pct)
        wt = (rem_k / (best_k_fert.k_pct / 100.0))

        n_provided = wt * (best_k_fert.n_pct / 100.0)
        p_provided = wt * (best_k_fert.p_pct / 100.0)
        k_provided = wt * (best_k_fert.k_pct / 100.0)

        result_items.append({
            "fertilizer_name": best_k_fert.name,
            "weight_kg": wt,
            "npk_ratio": f"{best_k_fert.n_pct:.1f}-{best_k_fert.p_pct:.1f}-{best_k_fert.k_pct:.1f}",
            "note": best_k_fert.note
        })
        supplied_n += n_provided; supplied_p += p_provided; supplied_k += k_provided

    from validate_fertilizer import TOL
    actual = [sum(item['weight_kg'] * getattr(available_fertilizers[item['fertilizer_name']], attr) / 100
                  for item in result_items) for attr in ('n_pct', 'p_pct', 'k_pct')]
    complete = all(s + TOL >= r for s, r in zip(actual, (n_req_kg, p_req_kg, k_req_kg)))
    return {
        "status": "FEASIBLE_HEURISTIC" if complete else "INFEASIBLE",
        "algorithm": "greedy_P_N_K_not_optimal",
        "stage_name": stage_name,
        "target_npk_kg": [round(n_req_kg, 2), round(p_req_kg, 2), round(k_req_kg, 2)],
        "supplied_npk_kg": [round(supplied_n, 2), round(supplied_p, 2), round(supplied_k, 2)],
        "safety_warnings": safety_warnings,
        "fertilizers": result_items
    }


def calculate_fertilizer_plan(
    crop_name: str,
    base_n_ha: float,
    base_p_ha: float,
    base_k_ha: float,
    ha_area: float,
    n_factor: float = 1.0,
    p_factor: float = 1.0,
    k_factor: float = 1.0,
    credit_input: Optional[Dict[str, Any]] = None,
    stage_ratios: Optional[List[Dict[str, Any]]] = None,
    user_fertilizer_names: Optional[List[str]] = None,
    custom_fertilizers: Optional[List[Dict[str, Any]]] = None,
    rule_meta: Optional[RuleSourceMeta] = None
) -> Dict[str, Any]:
    """
    主要計算函式：組裝作物目標總需求量、土壤補正、養分 Credit 扣抵、分期配比與肥料求解
    包含三層用量表示與 rule_id 可追溯性
    """
    if rule_meta is None:
        rule_meta = RuleSourceMeta()

    # 1. 估算土壤補正後毛總需求量 (Gross Demand, kg)
    gross_n_kg = base_n_ha * ha_area * n_factor
    gross_p_kg = base_p_ha * ha_area * p_factor
    gross_k_kg = base_k_ha * ha_area * k_factor

    # 2. 計算養分 Credit 扣抵 (Nutrient Credits)
    credits_res = calculate_nutrient_credits(credit_input, ha_area, rule_meta)
    applied_credits = credits_res["applied_credits_kg"]

    # 3. 計算淨總需求量 (Net Demand, kg)
    net_n_kg = max(0.0, gross_n_kg - applied_credits[0])
    net_p_kg = max(0.0, gross_p_kg - applied_credits[1])
    net_k_kg = max(0.0, gross_k_kg - applied_credits[2])

    # 4. 預設分期分配
    if not stage_ratios:
        stage_ratios = [
            {"stage_name": "基肥 (整地作畦前)", "n_ratio": 40.0, "p_ratio": 100.0, "k_ratio": 30.0},
            {"stage_name": "一追 (營養生長初期/分蘖期)", "n_ratio": 30.0, "p_ratio": 0.0, "k_ratio": 30.0},
            {"stage_name": "二追 (生殖生長/開花幼果期)", "n_ratio": 30.0, "p_ratio": 0.0, "k_ratio": 40.0},
        ]

    db = resolve_fertilizers(custom_fertilizers)

    stages_result = []
    all_safety_warnings = []

    for sr in stage_ratios:
        s_name = sr.get("stage_name", "追肥")
        n_r = float(sr.get("n_ratio", 0.0)) / 100.0
        p_r = float(sr.get("p_ratio", 0.0)) / 100.0
        k_r = float(sr.get("k_ratio", 0.0)) / 100.0

        stg_n = net_n_kg * n_r
        stg_p = net_p_kg * p_r
        stg_k = net_k_kg * k_r

        stage_sol = solve_stage_fertilizer_weights(
            stage_name=s_name,
            n_req_kg=stg_n,
            p_req_kg=stg_p,
            k_req_kg=stg_k,
            available_fertilizers=db,
            user_preferred_names=user_fertilizer_names,
            ha_area=ha_area
        )
        stages_result.append(stage_sol)
        all_safety_warnings.extend(stage_sol.get("safety_warnings", []))

    # 三層用量表示法 (kg/ha, 田區總 kg, 每分地 kg)
    fen_area = ha_area / 0.0969917

    return {
        "crop_name": crop_name,
        "rule_meta": rule_meta.to_dict(),
        "gross_npk_total_kg": [round(gross_n_kg, 2), round(gross_p_kg, 2), round(gross_k_kg, 2)],
        "nutrient_credits": credits_res,
        "total_adjusted_npk_kg": [round(net_n_kg, 2), round(net_p_kg, 2), round(net_k_kg, 2)],
        "npk_per_ha": [round(net_n_kg / ha_area, 2), round(net_p_kg / ha_area, 2), round(net_k_kg / ha_area, 2)],
        "npk_per_fen": [round(net_n_kg / fen_area, 2), round(net_p_kg / fen_area, 2), round(net_k_kg / fen_area, 2)],
        "safety_warnings": all_safety_warnings,
        "stages": stages_result
    }
