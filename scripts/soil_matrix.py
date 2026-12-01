"""
Taiwan Soil Fertility Assessment & N-P-K Recommendation Adjustment Matrix
根據台灣農業部（前農委會）農改場土壤檢測標準進行診斷分級與三要素修正
支援對照方法與單位對照、風控分級 (AMENDMENT_FIRST / CAUTION / NORMAL) 及分類標籤 (deficient/low/medium/high/excessive)
"""

from typing import Dict, Any, Optional, List, Tuple


class SoilTestReport:
    def __init__(
        self,
        ph: Optional[float] = None,
        om_percent: Optional[float] = None,
        available_p_ppm: Optional[float] = None,
        p_method: Optional[str] = "bray_1",  # "bray_1", "olsen", "mehlich_3"
        p_unit: Optional[str] = "ppm",
        exchangeable_k_ppm: Optional[float] = None,
        k_method: Optional[str] = "ex_k",    # "ex_k" (1N NH4OAc)
        k_unit: Optional[str] = "ppm",
        ec_dsm: Optional[float] = None,
        ec_unit: Optional[str] = "dS/m",
        exchangeable_ca_ppm: Optional[float] = None,
        exchangeable_mg_ppm: Optional[float] = None,
        drainage_status: Optional[str] = "good",  # "good", "poor" (排水不良/淹水)
        recent_heavy_fertilization: bool = False   # 近期重肥
    ):
        self.ph = ph
        self.om_percent = om_percent
        self.available_p_ppm = available_p_ppm
        self.p_method = (p_method or "bray_1").lower()
        self.p_unit = (p_unit or "ppm").lower()
        self.exchangeable_k_ppm = exchangeable_k_ppm
        self.k_method = (k_method or "ex_k").lower()
        self.k_unit = (k_unit or "ppm").lower()
        self.ec_dsm = ec_dsm
        self.ec_unit = (ec_unit or "dS/m").lower()
        self.exchangeable_ca_ppm = exchangeable_ca_ppm
        self.exchangeable_mg_ppm = exchangeable_mg_ppm
        self.drainage_status = drainage_status
        self.recent_heavy_fertilization = recent_heavy_fertilization


def evaluate_soil_test(soil: Optional[SoilTestReport]) -> Dict[str, Any]:
    """
    評估土壤檢測數據，返回風控狀態 (AMENDMENT_FIRST/CAUTION/NORMAL)、
    三要素調整係數 (n_factor, p_factor, k_factor)、檢測等級分類標籤與改善建議。
    """
    if soil is None:
        return {
            "has_soil_data": False,
            "status": "NORMAL",
            "n_factor": 1.0,
            "p_factor": 1.0,
            "k_factor": 1.0,
            "ratings": {},
            "classifications": {},
            "method_validation": {
                "is_valid": True,
                "warnings": []
            },
            "recommendations": ["未提供土壤檢測報告，採用作物標準推薦施肥量計算。"],
            "warnings": [],
            "soil_conditioners": []
        }

    n_factor = 1.0
    p_factor = 1.0
    k_factor = 1.0
    ratings = {}
    classifications = {}
    recommendations = []
    warnings = []
    conditioners = []
    method_warnings = []

    # 1. 檢測方法與單位對照檢查 (Rule 2)
    p_method_valid = True
    if soil.available_p_ppm is not None:
        if soil.p_method not in ["bray_1", "bray1", "bray-1"]:
            p_method_valid = False
            method_warnings.append(
                f"磷素檢測方法 '{soil.p_method}' 非台灣標準 Bray No.1 法。極端土壤分析方法不一致時，無法精確對照等級。"
            )
        if soil.p_unit not in ["ppm", "mg/kg"]:
            method_warnings.append(f"磷素檢測單位 '{soil.p_unit}' 需為 ppm 或 mg/kg。")

    if soil.exchangeable_k_ppm is not None:
        if soil.k_unit not in ["ppm", "mg/kg"]:
            method_warnings.append(f"鉀素檢測單位 '{soil.k_unit}' 需為 ppm 或 mg/kg。")

    status = "NORMAL"

    k_valid = soil.k_method in ('ex_k',) and soil.k_unit in ('ppm', 'mg/kg')
    p_method_valid = p_method_valid and soil.p_unit in ('ppm', 'mg/kg')
    if soil.exchangeable_k_ppm is not None and not k_valid:
        method_warnings.append('K method/unit incompatible')
    if soil.ec_dsm is not None and soil.ec_unit != 'ds/m':
        method_warnings.append('EC unit incompatible')

    # 2. pH 評估與土壤改良資材 (石灰/苦土石灰)
    if soil.ph is not None:
        ph = soil.ph
        if ph < 5.0:
            status = "AMENDMENT_FIRST"
            classifications["pH"] = "deficient"
            ratings["pH"] = f"{ph:.1f} (強酸性 - 需優先土壤改良)"
            warnings.append("【高風險警示】土壤強酸性 (pH < 5.0)，易致鋁/錳毒害與磷高度固著。必須優先施用苦土石灰進行土壤改良！")
            conditioners.append({
                "name": "苦土石灰 (白雲石粉)",
                "rate_kg_per_ha": 2000,
                "rate_kg_per_fen": 194,
                "note": "於整地作畦前 2-3 週均勻撒施並翻耕入土 15-20cm，不可與銨態氮肥同時混合施用。"
            })
        elif 5.0 <= ph < 5.6:
            if status != "AMENDMENT_FIRST":
                status = "CAUTION"
            classifications["pH"] = "low"
            ratings["pH"] = f"{ph:.1f} (中度酸性)"
            recommendations.append("土壤偏酸 (pH 5.0-5.5)，建議施用苦土石灰改善微量元素有效性。")
            conditioners.append({
                "name": "苦土石灰 (白雲石粉)",
                "rate_kg_per_ha": 1200,
                "rate_kg_per_fen": 116,
                "note": "基肥整地前撒施入土。"
            })
        elif 5.6 <= ph <= 6.8:
            classifications["pH"] = "medium"
            ratings["pH"] = f"{ph:.1f} (適中範圍)"
            recommendations.append("土壤 pH 處於多數作物最佳吸收範圍 (5.6 - 6.8)。")
        elif 6.8 < ph <= 7.5:
            classifications["pH"] = "high"
            ratings["pH"] = f"{ph:.1f} (中性至微鹼)"
            recommendations.append("土壤呈中性偏鹼，注意微量元素（鐵、錳、鋅）之補充。")
        else:
            classifications["pH"] = "excessive"
            ratings["pH"] = f"{ph:.1f} (偏鹼性)"
            warnings.append("土壤偏鹼 (pH > 7.5)，應避免使用鹼性肥料，建議選用生理酸性肥料（如硫酸錏、硫酸鉀）。")

    # 3. 有機質 (OM %) 評估 -> 調整氮肥 (N)
    if soil.om_percent is not None:
        om = soil.om_percent
        if om < 1.5:
            classifications["OM"] = "deficient"
            ratings["OrganicMatter"] = f"{om:.2f}% (極低)"
            n_factor = 1.20
            recommendations.append(f"土壤有機質偏低 ({om:.2f}%)，氮肥推薦量增加 20%，並強烈建議補充 10-15 公噸優質有機質堆肥。")
        elif 1.5 <= om < 2.5:
            classifications["OM"] = "low"
            ratings["OrganicMatter"] = f"{om:.2f}% (偏低)"
            n_factor = 1.10
            recommendations.append(f"土壤有機質略低 ({om:.2f}%)，氮肥推薦量增加 10%，基肥宜加施有機肥。")
        elif 2.5 <= om <= 3.5:
            classifications["OM"] = "medium"
            ratings["OrganicMatter"] = f"{om:.2f}% (適中)"
            n_factor = 1.00
            recommendations.append(f"土壤有機質含量適中 ({om:.2f}%)，維持標準氮肥推薦量。")
        elif 3.5 < om <= 5.0:
            classifications["OM"] = "high"
            ratings["OrganicMatter"] = f"{om:.2f}% (豐富)"
            n_factor = 0.85
            recommendations.append(f"土壤有機質豐富 ({om:.2f}%)，礦化氮供應高，氮肥推薦量調降 15%。")
        else:
            classifications["OM"] = "excessive"
            ratings["OrganicMatter"] = f"{om:.2f}% (極高)"
            n_factor = 0.70
            recommendations.append(f"土壤有機質極高 ({om:.2f}%)，氮肥推薦量調降 30%，以防徒長或病蟲害。")

    # 4. 有效性磷 (Bray No.1 P, ppm) -> 調整磷肥 (P2O5)
    if soil.available_p_ppm is not None and p_method_valid:
        p = soil.available_p_ppm
        if p < 10:
            classifications["P"] = "deficient"
            ratings["AvailableP"] = f"{p:.1f} ppm (極低)"
            p_factor = 1.30
            recommendations.append(f"土壤有效性磷低於 10 ppm，磷肥推薦量增加 30%，建議基肥集中條施。")
        elif 10 <= p < 20:
            classifications["P"] = "low"
            ratings["AvailableP"] = f"{p:.1f} ppm (偏低)"
            p_factor = 1.15
            recommendations.append(f"土壤有效性磷略低 ({p:.1f} ppm)，磷肥推薦量增加 15%。")
        elif 20 <= p <= 40:
            classifications["P"] = "medium"
            ratings["AvailableP"] = f"{p:.1f} ppm (適中)"
            p_factor = 1.00
            recommendations.append(f"土壤有效性磷適中 ({p:.1f} ppm)，按標準量施用磷肥。")
        elif 40 < p <= 80:
            classifications["P"] = "high"
            ratings["AvailableP"] = f"{p:.1f} ppm (偏高)"
            p_factor = 0.75
            recommendations.append(f"土壤有效磷積累偏高 ({p:.1f} ppm)，磷肥推薦量調降 25%。")
        else:
            classifications["P"] = "excessive"
            ratings["AvailableP"] = f"{p:.1f} ppm (極高)"
            p_factor = 0.50
            warnings.append(f"土壤有效磷極高 ({p:.1f} ppm)，磷肥推薦量調降 50% 或暫停施用，防止拮抗鋅、鐵等微量元素。")

    # 5. 交換性鉀 (Ex-K, ppm) -> 調整鉀肥 (K2O)
    if soil.exchangeable_k_ppm is not None and k_valid:
        k = soil.exchangeable_k_ppm
        if k < 50:
            classifications["K"] = "deficient"
            ratings["ExchangeableK"] = f"{k:.1f} ppm (極低)"
            k_factor = 1.30
            recommendations.append(f"土壤交換性鉀極低 ({k:.1f} ppm)，鉀肥推薦量增加 30%，追肥宜分次補充。")
        elif 50 <= k < 80:
            classifications["K"] = "low"
            ratings["ExchangeableK"] = f"{k:.1f} ppm (偏低)"
            k_factor = 1.15
            recommendations.append(f"土壤交換性鉀偏低 ({k:.1f} ppm)，鉀肥推薦量增加 15%。")
        elif 80 <= k <= 150:
            classifications["K"] = "medium"
            ratings["ExchangeableK"] = f"{k:.1f} ppm (適中)"
            k_factor = 1.00
            recommendations.append(f"土壤交換性鉀適中 ({k:.1f} ppm)，按標準量施用。")
        elif 150 < k <= 250:
            classifications["K"] = "high"
            ratings["ExchangeableK"] = f"{k:.1f} ppm (偏高)"
            k_factor = 0.75
            recommendations.append(f"土壤交換性鉀累積偏高 ({k:.1f} ppm)，鉀肥推薦量調降 25%。")
        else:
            classifications["K"] = "excessive"
            ratings["ExchangeableK"] = f"{k:.1f} ppm (極高)"
            k_factor = 0.50
            warnings.append(f"土壤交換性鉀極高 ({k:.1f} ppm)，鉀肥推薦量調降 50%，注意防止鈣、鎂缺乏症。")

    # 6. 電導度 (EC, dS/m) 與鹽害風控
    if soil.ec_dsm is not None and soil.ec_unit == "ds/m":
        ec = soil.ec_dsm
        if ec > 2.5:
            status = "AMENDMENT_FIRST"
            classifications["EC"] = "excessive"
            ratings["EC"] = f"{ec:.2f} dS/m (嚴重鹽害風險)"
            warnings.append(f"【高風險警示】土壤電導度 EC 極高 ({ec:.2f} dS/m)，屬嚴重積鹽/鹽害區！必須優先漫灌洗鹽或暫停化肥施用。")
        elif 1.5 < ec <= 2.5:
            if status != "AMENDMENT_FIRST":
                status = "CAUTION"
            classifications["EC"] = "high"
            ratings["EC"] = f"{ec:.2f} dS/m (積鹽風險)"
            warnings.append(f"土壤 EC 偏高 ({ec:.2f} dS/m)，存在積鹽風險！化肥應實施減量封頂，並加強灌水洗鹽。")
        elif 0.8 <= ec <= 1.5:
            if status == "NORMAL":
                status = "CAUTION"
            classifications["EC"] = "medium"
            ratings["EC"] = f"{ec:.2f} dS/m (稍高)"
            recommendations.append(f"土壤 EC 稍高 ({ec:.2f} dS/m)，化肥宜少量多餐施用，避免高鹽傷害。")
        else:
            classifications["EC"] = "low"
            ratings["EC"] = f"{ec:.2f} dS/m (正常)"

    # 7. 排水與近期重肥風險
    if soil.drainage_status == "poor":
        if status == "NORMAL":
            status = "CAUTION"
        warnings.append("田區排水不良/易淹水，追肥請分多次少量施用，並選用溶解度高、不宜造成根腐之資材。")

    if soil.recent_heavy_fertilization:
        if status == "NORMAL":
            status = "CAUTION"
        warnings.append("近期曾施用重肥，化肥處方將強制實施減量折減，防止肥害。")

    return {
        "agronomic_status": "REQUIRES_EXPERT_REVIEW",
        "has_soil_data": True,
        "status": status,
        "n_factor": round(n_factor, 2),
        "p_factor": round(p_factor, 2),
        "k_factor": round(k_factor, 2),
        "ratings": ratings,
        "classifications": classifications,
        "method_validation": {
            "is_valid": len(method_warnings) == 0,
            "warnings": method_warnings
        },
        "recommendations": recommendations,
        "warnings": warnings,
        "soil_conditioners": conditioners
    }
