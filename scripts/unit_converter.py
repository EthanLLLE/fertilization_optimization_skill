"""
Taiwan Agricultural Land Area and Dosage Unit Converter
支援台灣常用農地面積單位（分地、公頃、坪、甲、平方公尺）與按株數（果樹類）計量換算
"""

from typing import Dict, Union, Tuple

# 1 公頃 (ha) = 10,000 m²
# 1 分地 ≈ 969.917 m² (0.0969917 ha)
# 1 甲 ≈ 9699.17 m² (0.969917 ha = 10 分)
# 1 坪 ≈ 3.305785 m²
AREA_TO_HA: Dict[str, float] = {
    "ha": 1.0,
    "公頃": 1.0,
    "fen": 0.0969917,
    "分": 0.0969917,
    "分地": 0.0969917,
    "jia": 0.969917,
    "甲": 0.969917,
    "ping": 0.0003305785,
    "坪": 0.0003305785,
    "m2": 0.0001,
    "sqm": 0.0001,
    "平方公尺": 0.0001,
}

def convert_area_to_ha(area_value: float, unit: str, tree_count: Union[int, float, None] = None, trees_per_ha: float = 400.0) -> Tuple[float, str]:
    """
    將傳入的栽培面積或株數轉換為標準「公頃 (ha)」與說明訊息。

    Parameters:
    - area_value: 數值（面積或株數）
    - unit: 單位名稱 ('分', '公頃', '坪', '甲', '平方公尺', '株', 'tree')
    - tree_count: 如果按株計算，可傳入株數
    - trees_per_ha: 若以株計量且未指定密度，預設每公頃株數 (果樹預設約 400 株/ha)

    Returns:
    - (ha_value, description)
    """
    from validate_fertilizer import number
    if not number(area_value) or area_value == 0 or not number(trees_per_ha) or trees_per_ha == 0:
        raise ValueError('Area/count and density must be finite and positive')
    unit_clean = unit.strip().lower()
    
    if unit_clean in ["株", "tree", "trees", "棵"]:
        count = area_value if area_value is not None else (tree_count if tree_count is not None else 0)
        display_count = int(count) if count == int(count) else count
        ha_val = count / trees_per_ha
        return ha_val, f"按株數計算：{display_count} 株 (以預設密度 {trees_per_ha:.0f} 株/公頃 換算約 {ha_val:.4f} 公頃)"
    
    if unit_clean not in AREA_TO_HA:
        raise ValueError(f"不支援的面積單位: '{unit}'。可採用的單位包含：分、分地、公頃、坪、甲、平方公尺、株")
    
    ha_factor = AREA_TO_HA[unit_clean]
    ha_val = area_value * ha_factor
    
    # 計算常見單位換算供顯示
    fen_val = ha_val / 0.0969917
    return ha_val, f"栽培面積：{area_value} {unit} (相當於 {ha_val:.4f} 公頃 / {fen_val:.2f} 分地)"

def ha_to_fen(ha_value: float) -> float:
    """將公頃轉換為分地"""
    return ha_value / 0.0969917

def fen_to_ha(fen_value: float) -> float:
    """將分地轉換為公頃"""
    return fen_value * 0.0969917
