"""
Taiwan Crop Rationalized Fertilizer Calculator CLI Engine
臺灣作物合理化施肥決策引擎
整合資料完整性驗證 (NEED_MORE_DATA)、風控分級 (AMENDMENT_FIRST/CAUTION/NORMAL)、
RAG 規則追溯 (rule_id)、養分 Credit 扣抵、單次安全限額檢核與三層用量表示。
"""

import sys
import json
import argparse
from typing import Dict, Any, Optional, List

from unit_converter import convert_area_to_ha, ha_to_fen
from soil_matrix import SoilTestReport, evaluate_soil_test
from fertilizer_db import calculate_fertilizer_plan, RuleSourceMeta
from optimization import solve_evidence_model


def run_evidence_optimization(model: Dict[str, Any]) -> Dict[str, Any]:
    """Run the explicit evidence-bounded model; no legacy defaults are used."""
    result = solve_evidence_model(model)
    status = result.get("status")
    result["markdown_report"] = (
        f"# 肥料產品最小重量模型\n\n"
        f"- 求解狀態：`{status}`\n"
        f"- 目標：每公頃肥料產品總重量最小化\n"
        f"- 求解器：{result.get('solver', '尚未求解')}\n"
        f"- 產品方案：{result.get('products', [])}\n"
        f"- 養分供應：{result.get('supplied_kg_per_ha', {})}\n"
    )
    return result


def generate_markdown_report(result_json: Dict[str, Any]) -> str:
    """
    將計算結果 JSON 轉換為包含狀態標籤、RAG 規則追溯、風控警示與表格的美觀施肥建議報告
    """
    status = result_json.get("status", "NORMAL")
    crop = result_json.get("crop_name", "作物")
    area_desc = result_json.get("area_description", "")
    ha = result_json.get("ha_area", 0.0)
    fen = ha_to_fen(ha) if ha > 0 else 0.0
    soil_eval = result_json.get("soil_assessment", {})
    rule_meta = result_json.get("rule_meta", {})
    missing_fields = result_json.get("missing_fields", [])

    md = []
    
    # 狀態標題列
    if status == "NEED_MORE_DATA":
        md.append(f"# ⚠️ 【資料不完整 - 需補充資訊】{crop} 施肥評估")
        md.append("> [!WARNING]\n> **無法產生最終施肥處方！** 缺乏必要之栽培參數、土壤分析方法或官方/經驗證之推薦規則。依合理化施肥規範，禁止盲目編造施肥公斤數。\n")
        md.append("## ❓ 缺漏必要欄位清單 (missing_fields)")
        for mf in missing_fields:
            md.append(f"- ❌ **{mf}**")
        md.append("\n**請補充上述數據或提供官方驗證對照規則後重新計算。**")
        return "\n".join(md)

    elif status == "AMENDMENT_FIRST":
        md.append(f"# 🚨 【高風險 - 土壤改良優先】{crop} 施肥診斷與改良計畫")
        md.append(f"**栽培面積**: {area_desc}\n")
        md.append("> [!CAUTION]\n> **化學肥料處方暫停發放！** 田區存在強酸性 (pH < 5.0) 或嚴重鹽害 (EC > 2.5 dS/m) 極端風險，必須優先實施土壤改良或洗鹽，避免施肥加劇根系毒害。\n")

    elif status == "CAUTION":
        md.append(f"# ⚠️ 【需注意 - 減量處方】{crop} 合理化施肥建議報告")
        md.append(f"**栽培面積**: {area_desc}\n")
        md.append("> [!WARNING]\n> **本計畫已實施風控減量！** 土壤存在中度酸性、高 EC 積鹽風險、排水不良或近期施用重肥，處方已進行上限封頂或減量。\n")

    else:
        md.append(f"# 🌿 {crop} 合理化施肥建議報告")
        md.append(f"**栽培面積**: {area_desc}\n")

    # 1. RAG 規則追溯資訊 (Rule 7)
    if rule_meta:
        md.append("## 📜 施肥推薦規則與資料追溯 (Rule Traceability)")
        md.append(f"- **規則編號 (rule_id)**: `{rule_meta.get('rule_id', 'N/A')}`")
        md.append(f"- **資料來源**: {rule_meta.get('source', 'N/A')}")
        md.append(f"- **版本/年份**: {rule_meta.get('version', 'N/A')}")
        md.append(f"- **計算推導公式**: `{rule_meta.get('formula', 'N/A')}`\n")

    # 2. 土壤診斷與風控
    md.append("## 🧪 土壤背景診斷與修修正評估")
    if soil_eval.get("has_soil_data", False):
        ratings = soil_eval.get("ratings", {})
        rating_str = ", ".join([f"{k}: {v}" for k, v in ratings.items()])
        md.append(f"**土壤檢測指標與分級**: {rating_str}")
        md.append(f"- **三要素修正係數**: 氮 (N): `{soil_eval.get('n_factor', 1.0)}x` | 磷 (P₂O₅): `{soil_eval.get('p_factor', 1.0)}x` | 鉀 (K₂O): `{soil_eval.get('k_factor', 1.0)}x`\n")

        for warn in soil_eval.get("warnings", []):
            md.append(f"> [!WARNING]\n> {warn}\n")
        
        for rec in soil_eval.get("recommendations", []):
            md.append(f"> [!NOTE]\n> {rec}\n")
            
        for cond in soil_eval.get("soil_conditioners", []):
            md.append(f"> [!IMPORTANT]\n> **土壤改良資材**: 建議施用 **{cond['name']}** 約 `{cond['rate_kg_per_fen']} kg/分地` (全田計 `{round(cond['rate_kg_per_fen']*fen, 1)} kg`)。{cond['note']}\n")
    else:
        md.append("> [!NOTE]\n> 未提供土壤檢測數據，已依據手冊標準推薦量計算。\n")

    # 若為 AMENDMENT_FIRST，不輸出化肥表格
    if status == "AMENDMENT_FIRST":
        md.append("## 🛑 化肥處方說明")
        md.append("請先依據上述土壤改良資材完成整地改善，待 2-3 週後重新檢測土壤 pH 與 EC，確認恢復正常後方可進行化學肥料施用。")
        return "\n".join(md)

    # 3. 養分 Credit 扣抵說明
    credits = result_json.get("nutrient_credits", {})
    if credits.get("has_credits", False):
        md.append("## 🔄 養分 Credit 扣除明細 (Nutrient Credits)")
        md.append("| 養分來源項目 | 內容說明 | 氮 (N) 扣減 (kg) | 磷 (P₂O₅) 扣減 (kg) | 鉀 (K₂O) 扣減 (kg) | 備註說明 |")
        md.append("| :--- | :--- | :---: | :---: | :---: | :--- |")
        for cd in credits.get("credit_details", []):
            n_range = cd["n_credit_range_kg"]
            p_range = cd["p_credit_range_kg"]
            k_range = cd["k_credit_range_kg"]
            md.append(f"| **{cd['source_type']}** | {cd['item_desc']} | {n_range[0]} ~ {n_range[1]} kg | {p_range[0]} ~ {p_range[1]} kg | {k_range[0]} ~ {k_range[1]} kg | {cd['note']} |")
        
        applied = credits.get("applied_credits_kg", [0, 0, 0])
        md.append(f"\n* **採計扣除總量**: 氮 (N): `-{applied[0]}kg` | 磷 (P₂O₅): `-{applied[1]}kg` | 鉀 (K₂O): `-{applied[2]}kg`\n")

    # 4. 三層養分需求對照表
    gross_npk = result_json.get("gross_npk_total_kg", [0, 0, 0])
    net_npk = result_json.get("total_adjusted_npk_kg", [0, 0, 0])
    npk_ha = result_json.get("npk_per_ha", [0, 0, 0])
    npk_fen = result_json.get("npk_per_fen", [0, 0, 0])

    md.append("## 📊 三要素總需求量對照 (三層用量表示)")
    md.append("| 養分項目 | 手冊與土壤補正總量 (kg) | 扣除 Credit 後全田總需求 (kg) | 每公頃平均需求 (kg/ha) | 每分地平均需求 (kg/分) |")
    md.append("| :--- | :---: | :---: | :---: | :---: |")
    md.append(f"| **氮素 (N)** | {gross_npk[0]} kg | **{net_npk[0]} kg** | {npk_ha[0]} kg/ha | {npk_fen[0]} kg/分 |")
    md.append(f"| **磷酸 (P₂O₅)** | {gross_npk[1]} kg | **{net_npk[1]} kg** | {npk_ha[1]} kg/ha | {npk_fen[1]} kg/分 |")
    md.append(f"| **氧化鉀 (K₂O)** | {gross_npk[2]} kg | **{net_npk[2]} kg** | {npk_ha[2]} kg/ha | {npk_fen[2]} kg/分 |")
    md.append("")

    # 5. 安全警示 (Rule 8)
    safety_warns = result_json.get("safety_warnings", [])
    if safety_warns:
        md.append("## 🛡️ 單次施用安全限額警示")
        for sw in safety_warns:
            md.append(f"> [!WARNING]\n> {sw}\n")

    # 6. 分期施肥配方推薦表
    stages = result_json.get("stages", [])
    md.append("## 🚜 分期施肥配方與實體肥料推薦表")
    for stage in stages:
        s_name = stage.get("stage_name", "施肥期")
        target_npk = stage.get("target_npk_kg", [0, 0, 0])
        ferts = stage.get("fertilizers", [])
        
        md.append(f"### 📍 {s_name}")
        md.append(f"- **階段目標養分**: N: `{target_npk[0]}kg` | P₂O₅: `{target_npk[1]}kg` | K₂O: `{target_npk[2]}kg`")
        md.append("| 推薦肥料名稱 | N-P-K 配比 | 實體重量 (kg) | 參考包數 (40kg/包) | 施用說明 |")
        md.append("| :--- | :---: | :---: | :---: | :--- |")
        
        if ferts:
            for f in ferts:
                w = f["weight_kg"]
                bags = round(w / 40.0, 1)
                md.append(f"| **{f['fertilizer_name']}** | {f['npk_ratio']} | **{w} kg** | 約 {bags} 包 | {f['note']} |")
        else:
            md.append("| -(無須施肥)- | - | 0 kg | 0 包 | 本期無需補充肥料 |")
        md.append("")

    # 7. 施肥操作注意事項
    md.append("## 💡 農業合理化施肥技術提醒")
    md.append("1. **基肥全面撒施與翻耕**: 基肥及有機肥應於整地開溝時均勻混入土壤 15-20 公分深，避免肥料露於表面流失。")
    md.append("2. **追肥少量多餐**: 追肥請沿樹冠滴水線或作物根系附近條施覆土，並配合適當灌水促進吸收。")
    md.append("3. **石灰資材安全間隔**: 若有施用苦土石灰，請務必與化學氮肥（如尿素、硫酸錏）隔開 2-3 週以上，防止氨氣揮發毒害根系。")
    
    return "\n".join(md)


def _run_calculator(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    執行 rationalized 施肥計算主流程
    包含資料完整性與 RAG 規則檢查 (NEED_MORE_DATA)、風控分級與多養分優化
    """
    if input_data.get("optimization_model") is not None:
        return run_evidence_optimization(input_data["optimization_model"])

    crop_name = input_data.get("crop_name")
    area_value = input_data.get("area_value")
    area_unit = input_data.get("area_unit")
    system = input_data.get("system")
    rec_rule = input_data.get("recommendation_rule")

    soil_dict = input_data.get("soil")
    soil_method = input_data.get("soil_method") or (soil_dict.get("p_method") if isinstance(soil_dict, dict) else None)
    soil_unit = input_data.get("soil_unit") or (soil_dict.get("p_unit") if isinstance(soil_dict, dict) else None)

    # 步驟 A: 驗證資料完整性與 RAG 推薦規則 (Rule 1, 3, 9)
    missing_fields = []
    if not crop_name:
        missing_fields.append("crop_name (作物名稱)")
    if area_value is None:
        missing_fields.append("area_value (栽培面積數值)")
    if not area_unit:
        missing_fields.append("area_unit (栽培面積單位)")
    if not system:
        missing_fields.append("system (栽培系統，如：露地栽培、設施栽培、有機栽培)")
    if soil_dict and not soil_method:
        missing_fields.append("soil_method (土壤檢測分析方法，如 Bray-1 P, Ex-K)")
    if not rec_rule or not isinstance(rec_rule, dict) or not rec_rule.get("rule_id"):
        missing_fields.append("recommendation_rule (官方或經驗證之 RAG 推薦規則與 rule_id)")

    if isinstance(rec_rule, dict) and 'base_npk_ha' not in rec_rule:
        missing_fields.append('recommendation_rule.base_npk_ha')
    if missing_fields:
        output = {
            "status": "NEED_MORE_DATA",
            "crop_name": crop_name or "未知作物",
            "missing_fields": missing_fields,
            "message": "缺少必要之作物、面積、栽培系統或 RAG 推薦規則 (rule_id)。禁止盲目編造施肥處方。"
        }
        output["markdown_report"] = generate_markdown_report(output)
        return output

    # 提取 RAG 推薦規則參數
    rule_id = rec_rule.get("rule_id", "RAG-RECOMMENDED-RULE")
    source = rec_rule.get("source", "REQUIRES_EXPERT_REVIEW")
    version = rec_rule.get("version", "UNVERIFIED")
    formula = rec_rule.get("formula", "Net_NPK = Gross_NPK - Nutrient_Credits")
    base_npk_ha = rec_rule["base_npk_ha"]
    stage_ratios = rec_rule.get("stage_ratios", input_data.get("stage_ratios"))

    rule_meta = RuleSourceMeta(rule_id=rule_id, source=source, version=version, formula=formula)

    # 面積轉換
    trees_per_ha = float(input_data.get("trees_per_ha", 400.0))
    tree_count = input_data.get("tree_count", None)
    ha_area, area_desc = convert_area_to_ha(
        area_value=float(area_value),
        unit=str(area_unit),
        tree_count=tree_count,
        trees_per_ha=trees_per_ha
    )

    # 土壤評估
    soil_report = None
    if soil_dict and isinstance(soil_dict, dict):
        soil_report = SoilTestReport(
            ph=soil_dict.get("ph"),
            om_percent=soil_dict.get("om_percent"),
            available_p_ppm=soil_dict.get("available_p_ppm"),
            p_method=soil_method or soil_dict.get("p_method"),
            p_unit=soil_unit or soil_dict.get("p_unit"),
            exchangeable_k_ppm=soil_dict.get("exchangeable_k_ppm"),
            k_method=soil_dict.get("k_method"),
            k_unit=soil_dict.get("k_unit"),
            ec_dsm=soil_dict.get("ec_dsm"),
            ec_unit=soil_dict.get("ec_unit"),
            drainage_status=soil_dict.get("drainage_status", "good"),
            recent_heavy_fertilization=bool(soil_dict.get("recent_heavy_fertilization", False))
        )

    soil_eval = evaluate_soil_test(soil_report)

    # 檢查是否觸發 AMENDMENT_FIRST (極端 pH/EC 風控防线)
    status = soil_eval.get("status", "NORMAL")

    if status == "AMENDMENT_FIRST":
        output = {
            "status": "AMENDMENT_FIRST",
            "crop_name": crop_name,
            "ha_area": ha_area,
            "area_description": area_desc,
            "soil_assessment": soil_eval,
            "rule_meta": rule_meta.to_dict(),
            "message": "土壤存在極端酸性或高鹽害風險，化肥處方暫停。必須優先執行土壤改良計畫。"
        }
        output["markdown_report"] = generate_markdown_report(output)
        return output

    # 施肥計畫求解 (含 Credits 扣除與安全檢核)
    credit_input = input_data.get("nutrient_credits")
    plan = calculate_fertilizer_plan(
        crop_name=crop_name,
        base_n_ha=base_npk_ha[0],
        base_p_ha=base_npk_ha[1],
        base_k_ha=base_npk_ha[2],
        ha_area=ha_area,
        n_factor=soil_eval["n_factor"],
        p_factor=soil_eval["p_factor"],
        k_factor=soil_eval["k_factor"],
        credit_input=credit_input,
        stage_ratios=stage_ratios,
        user_fertilizer_names=input_data.get("user_fertilizers"),
        custom_fertilizers=input_data.get("custom_fertilizers"),
        rule_meta=rule_meta
    )

    output = {
        "status": status,
        "crop_name": crop_name,
        "ha_area": ha_area,
        "area_description": area_desc,
        "rule_meta": rule_meta.to_dict(),
        "base_npk_per_ha": base_npk_ha,
        "soil_assessment": soil_eval,
        "gross_npk_total_kg": plan["gross_npk_total_kg"],
        "nutrient_credits": plan["nutrient_credits"],
        "total_adjusted_npk_kg": plan["total_adjusted_npk_kg"],
        "npk_per_ha": plan["npk_per_ha"],
        "npk_per_fen": plan["npk_per_fen"],
        "safety_warnings": plan["safety_warnings"],
        "stages": plan["stages"]
    }

    output["markdown_report"] = generate_markdown_report(output)
    return output


def run_calculator(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """Mandatory fail-closed validation boundary used by both CLI and Python API."""
    if isinstance(input_data, dict) and 'schema_version' in input_data:
        from skill_v2 import run
        return run(input_data)
    from validate_fertilizer import validate_legacy_input, validate_legacy_result, report
    errors = validate_legacy_input(input_data)
    if errors:
        result = {'status': 'INVALID_INPUT', 'errors': errors}
        validation = report([{'name':'input','status':'FAIL','detail':errors}])
    else:
        try:
            result = _run_calculator(input_data)
            validation = result.get('validation') or validate_legacy_result(input_data, result)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
            result = {'status':'INVALID_INPUT','message':str(exc)}
            validation = report([{'name':'execution','status':'FAIL','detail':str(exc)}])
    result['validation'] = validation
    result['prescription_authorized'] = False
    # All built-in agronomic rules remain unreviewed. Numeric candidates are audit-only.
    result['markdown_report'] = (
        f"# {result.get('crop_name', '施肥')} 計算稽核\n\n"
        f"狀態：`{result['status']}`；驗證：`{validation['status']}`\n\n"
        "尚未核准正式施肥處方。計算候選值僅供稽核；農藝規則、產品成分及適用條件需專家審查。"
    )
    return result


def main():
    parser = argparse.ArgumentParser(description="Taiwan Crop Rationalized Fertilizer Decision CLI Engine")
    parser.add_argument("--input", type=str, help="Path to input JSON file")
    parser.add_argument("--json-str", type=str, help="Input JSON string")
    parser.add_argument("--format", type=str, choices=["json", "markdown", "both"], default="both", help="Output format")
    
    args = parser.parse_args()
    
    input_data = {}
    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            input_data = json.load(f)
    elif args.json_str:
        input_data = json.loads(args.json_str)
    else:
        # 示範範例 (具備 RAG 規則與完整數據)
        input_data = {
            "crop_name": "水稻 (稉稻)",
            "area_value": 3.0,
            "area_unit": "分",
            "system": "露地慣行栽培",
            "soil_method": "bray_1",
            "soil_unit": "ppm",
            "recommendation_rule": {
                "rule_id": "RAG-TW-RICE-2024",
                "source": "《台灣作物施肥手冊》水稻推薦用量",
                "version": "2024.1",
                "formula": "Net_NPK = Gross_NPK(Soil_Adj) - Compost_Credit",
                "base_npk_ha": [120.0, 60.0, 60.0]
            },
            "soil": {
                "ph": 5.4,
                "om_percent": 1.8,
                "available_p_ppm": 12.0,
                "exchangeable_k_ppm": 65.0,
                "p_method": "bray_1"
            },
            "nutrient_credits": {
                "compost_kg": 500.0,
                "compost_npk_pct": [2.0, 2.0, 2.0]
            },
            "user_fertilizers": ["台肥39號", "尿素", "氯化鉀"]
        }

    res = run_calculator(input_data)
    
    if args.format == "json":
        res_copy = dict(res)
        res_copy.pop("markdown_report", None)
        print(json.dumps(res_copy, ensure_ascii=False, indent=2))
    elif args.format == "markdown":
        print(res["markdown_report"])
    else:
        print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
