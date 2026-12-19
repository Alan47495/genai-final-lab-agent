"""阿哲學長 Lab Agent 的計算與查表工具。

這個檔案完全不呼叫 AI：輸入參數 → 檢查 → 計算 → 回傳 dict。
每個工具都回傳 ok；失敗時回傳 error 說明原因，讓 Agent 解釋「為什麼做不到」，
而不是讓 LLM 自己擠出一個數字。key_numbers 是 Reviewer 用來核對「最終準備單有沒有照抄工具數字」的關鍵值。
"""
from __future__ import annotations

import csv
import math
import re
from decimal import Decimal
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

# ---------------------------------------------------------------- 單位與格式

CONC_UNITS = {
    "M": ("molar", 1.0), "mM": ("molar", 1e-3), "uM": ("molar", 1e-6), "nM": ("molar", 1e-9),
    "X": ("fold", 1.0),
    "%": ("percent", 1.0),
    "mg/mL": ("mass", 1.0), "ug/mL": ("mass", 1e-3), "ng/uL": ("mass", 1e-3), "g/L": ("mass", 1.0),
}
VOLUME_UNITS = {"L": 1000.0, "mL": 1.0, "uL": 1e-3}  # 換算成 mL
_UNIT_ALIASES = {"x": "X", "ml": "mL", "ul": "uL", "l": "L", "mm": "mM", "um": "uM", "nm": "nM",
                 "mg/ml": "mg/mL", "ug/ml": "ug/mL", "ng/ul": "ng/uL", "g/l": "g/L",
                 "%w/v": "%", "%(w/v)": "%", "%v/v": "%", "%(v/v)": "%", "w/v%": "%", "v/v%": "%"}


def norm_unit(unit) -> str:
    if not isinstance(unit, str):
        return ""
    u = unit.strip().replace("µ", "u").replace("μ", "u").replace("×", "X").replace(" ", "")
    if u in CONC_UNITS or u in VOLUME_UNITS:
        return u
    return _UNIT_ALIASES.get(u.lower(), u)


def fmt(x: float) -> str:
    """4 位有效數字、去掉多餘的 0。這是最終準備單要「照抄」的寫法。"""
    return format(Decimal(f"{x:.4g}").normalize(), "f")


def show_volume(ml: float) -> str:
    if ml >= 1000:
        return f"{fmt(ml / 1000)} L"
    if ml >= 1:
        return f"{fmt(ml)} mL"
    return f"{fmt(ml * 1000)} µL"


def show_mass(g: float) -> str:
    if g >= 1:
        return f"{fmt(g)} g"
    if g >= 1e-3:
        return f"{fmt(g * 1000)} mg"
    return f"{fmt(g * 1e6)} µg"


def _num(text: str) -> str:
    return text.split()[0]


def _positive(*values) -> bool:
    return all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in values)


# ---------------------------------------------------------------- 化學品表

def _key(text) -> str:
    text = str(text).lower().replace("β", "b").replace("beta", "b")
    return re.sub(r"[\s·・.\-_()（）]", "", text)


def load_chemicals(path: Path | None = None) -> dict:
    path = path or DATA_DIR / "chemicals.csv"
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    table = {}
    for row in rows:
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"chemicals.csv 欄位數不對：{row.get('id')}")
        row["aliases"] = [a for a in row["aliases"].split("|") if a]
        row["ghs"] = [g for g in row["ghs"].split("|") if g]
        row["mw"] = float(row["mw"]) if row["mw"] else None
        row["density_g_per_ml"] = float(row["density_g_per_ml"]) if row["density_g_per_ml"] else None
        table[row["id"]] = row
    return table


CHEMICALS = load_chemicals()
_LOOKUP = {}
for _cid, _info in CHEMICALS.items():
    for _name in [_cid, _info["name_zh"], *_info["aliases"]]:
        _LOOKUP.setdefault(_key(_name), _cid)


def find_chemical(name) -> str | None:
    if not isinstance(name, str) or not name.strip():
        return None
    return _LOOKUP.get(_key(name))


HAZARD_GHS = ("GHS01", "GHS02", "GHS03", "GHS04", "GHS05", "GHS06", "GHS08", "GHS09")


def is_hazardous(chem_id: str) -> bool:
    """GHS07（只有刺激）以外的 GHS 圖示視為「需要特別寫防護具與廢液」的危害化學品。"""
    return any(g.startswith(HAZARD_GHS) for g in CHEMICALS[chem_id]["ghs"])


# ---------------------------------------------------------------- 工具 1：稀釋

def dilution(stock_conc, stock_unit, final_conc, final_unit, final_volume, volume_unit):
    """C1V1 = C2V2。擋下：單位類別不同、目標比 stock 濃、取量 < 1 µL（警告）。"""
    su, fu, vu = norm_unit(stock_unit), norm_unit(final_unit), norm_unit(volume_unit)
    if su not in CONC_UNITS or fu not in CONC_UNITS:
        return {"ok": False, "error": f"看不懂濃度單位「{stock_unit}」或「{final_unit}」。"}
    if CONC_UNITS[su][0] != CONC_UNITS[fu][0]:
        return {"ok": False, "error": f"stock（{su}）和目標（{fu}）是不同種類的濃度單位，不能直接 C1V1 = C2V2。"}
    if vu not in VOLUME_UNITS:
        return {"ok": False, "error": f"看不懂體積單位「{volume_unit}」，請用 L、mL 或 uL。"}
    if not _positive(stock_conc, final_conc, final_volume):
        return {"ok": False, "error": "濃度與體積都必須是大於 0 的數字。"}
    c1 = stock_conc * CONC_UNITS[su][1]
    c2 = final_conc * CONC_UNITS[fu][1]
    if c2 > c1:
        return {"ok": False, "error": f"目標濃度 {fmt(final_conc)} {fu} 比 stock {fmt(stock_conc)} {su} 還高，稀釋做不到。"}
    final_ml = final_volume * VOLUME_UNITS[vu]
    stock_ml = c2 * final_ml / c1
    diluent_ml = final_ml - stock_ml
    warnings = []
    if stock_ml * 1000 < 1:
        warnings.append("要取的 stock 小於 1 µL，pipette 誤差很大，建議先做 10 倍或 100 倍的中間稀釋。")
    sv, dv, fv = show_volume(stock_ml), show_volume(diluent_ml), show_volume(final_ml)
    keys = [_num(sv)] + ([_num(dv)] if diluent_ml > 0 else [])
    return {
        "ok": True, "dilution_fold": fmt(c1 / c2),
        "formula_used": f"V1 = {fmt(final_conc)} {fu} × {fv} ÷ {fmt(stock_conc)} {su} = {sv}",
        "stock_volume": sv, "diluent_volume": dv, "final_volume": fv,
        "summary": f"取 {sv} stock（{fmt(stock_conc)} {su}）+ {dv} 溶劑 → {fv}、{fmt(final_conc)} {fu}",
        "warnings": warnings, "key_numbers": keys,
    }


# ---------------------------------------------------------------- 工具 2：秤重

def molarity_mass(reagent, concentration, conc_unit, volume, volume_unit, solvent="純水"):
    """配溶液要秤多少。莫耳濃度用 M × L × MW；% (w/v) 與 mg/mL 不需要分子量。"""
    cu, vu = norm_unit(conc_unit), norm_unit(volume_unit)
    if cu not in CONC_UNITS or CONC_UNITS[cu][0] == "fold":
        return {"ok": False, "error": f"秤重需要 M／mM／uM／nM、%(w/v) 或 mg/mL，收到「{conc_unit}」。"}
    if vu not in VOLUME_UNITS:
        return {"ok": False, "error": f"看不懂體積單位「{volume_unit}」，請用 L、mL 或 uL。"}
    if not _positive(concentration, volume):
        return {"ok": False, "error": "濃度與體積都必須是大於 0 的數字。"}
    final_ml = volume * VOLUME_UNITS[vu]
    chem_id = find_chemical(reagent)
    name = chem_id or str(reagent)
    kind = CONC_UNITS[cu][0]
    note, extra = "", {}
    if chem_id == "Agarose" and solvent == "純水":  # 膠一定是用電泳 buffer 煮，不是純水
        solvent = "1X 電泳 buffer（TAE／TBE）"
    if kind == "molar":
        if chem_id is None or CHEMICALS[chem_id]["mw"] is None:
            return {"ok": False, "error": f"化學品表裡查不到「{reagent}」的分子量，不能用莫耳濃度算秤重；請提供分子量或改用 % (w/v)。",
                    "known_reagents": [c for c in CHEMICALS if CHEMICALS[c]["mw"]]}
        mw = CHEMICALS[chem_id]["mw"]
        mol_per_l = concentration * CONC_UNITS[cu][1]
        grams = mol_per_l * final_ml / 1000 * mw
        formula = f"{fmt(mol_per_l)} mol/L × {fmt(final_ml / 1000)} L × {mw:.2f} g/mol = {fmt(grams)} g"
        extra["mw_g_per_mol"] = f"{mw:.2f}"
        note = CHEMICALS[chem_id]["handling"]
    elif kind == "percent":
        grams = concentration / 100 * final_ml
        formula = f"{fmt(concentration)}% (w/v) × {fmt(final_ml)} mL ÷ 100 = {fmt(grams)} g"
        note = "這裡把 % 當作 w/v（g/100 mL）；液體試劑的 % v/v 請改用稀釋計算。"
    else:  # mass concentration, mg/mL
        grams = concentration * CONC_UNITS[cu][1] * final_ml / 1000
        formula = f"{fmt(concentration * CONC_UNITS[cu][1])} mg/mL × {fmt(final_ml)} mL = {fmt(grams * 1000)} mg"
    weigh = show_mass(grams)
    keys = [_num(weigh)]
    density = CHEMICALS[chem_id]["density_g_per_ml"] if chem_id else None
    if density:
        liquid = show_volume(grams / density)
        extra["liquid_volume"] = liquid
        extra["liquid_note"] = f"這是液體試劑（密度 {density} g/mL），純品約取 {liquid}；若手上是稀釋過的溶液要另外換算。"
        keys.append(_num(liquid))
    return {
        "ok": True, "reagent": name, "target": f"{fmt(concentration)} {cu}、{show_volume(final_ml)}",
        "formula_used": formula, "weigh": weigh, **extra,
        "solvent": solvent,
        "summary": f"{name}：秤 {weigh}，用{solvent}定量到 {show_volume(final_ml)}",
        "steps": [f"秤 {weigh} {name}", f"先加約 {show_volume(final_ml * 0.8)} {solvent}溶解（要調 pH 在這步調）",
                  f"用{solvent}定量到 {show_volume(final_ml)}"],
        "note": note, "key_numbers": keys,
    }


# ---------------------------------------------------------------- 工具 3：master mix

_DEFAULT_PCR = [  # (成分, stock 濃度, 終濃度) ；同單位相除就是體積比例
    ("2X PCR master mix", 2, 1, "X"),
    ("Forward primer (10 µM)", 10, 0.4, "uM"),
    ("Reverse primer (10 µM)", 10, 0.4, "uM"),
]


def master_mix(reactions, reaction_volume_ul=25, template_ul=1, extra_reactions=1, components=None):
    """多管反應液配方：每管體積 × (n + extra) 份。

    components 省略時用常見的 PCR 配方（2X master mix、primer 10 µM → 0.4 µM）。
    自訂 components：[{"name": ..., "stock": 數字, "final": 數字}]（stock 與 final 同單位），
    或 [{"name": ..., "per_reaction_ul": 數字}]；剩下的體積自動補水。
    """
    if type(reactions) is not int or not 1 <= reactions <= 96:
        return {"ok": False, "error": "反應數必須是 1～96 的整數。"}
    if not _positive(reaction_volume_ul) or not 5 <= reaction_volume_ul <= 200:
        return {"ok": False, "error": "每管反應體積請在 5～200 µL 之間。"}
    if type(template_ul) not in (int, float) or not 0 <= template_ul <= reaction_volume_ul * 0.5:
        return {"ok": False, "error": "template 體積需介於 0 到反應體積的一半。"}
    if type(extra_reactions) not in (int, float) or not 0 <= extra_reactions <= 10:
        return {"ok": False, "error": "多配份數請在 0～10 之間（常見做法是多配 1 份，n+1）。"}
    vol = reaction_volume_ul
    parts = []
    if components is None:
        parts = [(name, vol * final / stock) for name, stock, final, _ in _DEFAULT_PCR]
        assumptions = "2X master mix 稀釋到 1X；primer stock 10 µM、終濃度各 0.4 µM；template 每管各自加。"
    else:
        if not isinstance(components, list) or not 1 <= len(components) <= 12:
            return {"ok": False, "error": "components 必須是 1～12 個成分的清單。"}
        for c in components:
            if not isinstance(c, dict) or not isinstance(c.get("name"), str):
                return {"ok": False, "error": "每個成分都要有 name。"}
            if "per_reaction_ul" in c and _positive(c["per_reaction_ul"]):
                parts.append((c["name"], float(c["per_reaction_ul"])))
            elif _positive(c.get("stock"), c.get("final")) and c["final"] <= c["stock"]:
                parts.append((c["name"], vol * c["final"] / c["stock"]))
            else:
                return {"ok": False, "error": f"成分「{c['name']}」需要 per_reaction_ul，或 stock ≥ final 的兩個正數。"}
        assumptions = "依使用者提供的成分濃度計算；template 每管各自加。"
    water = vol - sum(v for _, v in parts) - template_ul
    if water < -1e-9:
        return {"ok": False, "error": f"各成分加起來超過每管 {fmt(vol)} µL，配方不成立。"}
    parts.append(("無菌水", max(water, 0.0)))
    scale = reactions + extra_reactions
    recipe = [{"component": n, "per_reaction_ul": fmt(v), "total_ul": fmt(v * scale)} for n, v in parts]
    aliquot = vol - template_ul
    return {
        "ok": True, "reactions": reactions, "prepare_for": f"{fmt(scale)} 份（{reactions} 管 + 多配 {fmt(extra_reactions)} 份）",
        "reaction_volume": f"{fmt(vol)} µL", "recipe": recipe, "mix_total_ul": fmt(aliquot * scale),
        "aliquot_per_tube_ul": fmt(aliquot), "template_per_tube_ul": fmt(template_ul),
        "assumptions": assumptions,
        "summary": f"配 {fmt(scale)} 份 master mix，每管分 {fmt(aliquot)} µL，再加 {fmt(template_ul)} µL template",
        "key_numbers": [r["total_ul"] for r in recipe if float(r["total_ul"]) > 0] + [fmt(aliquot)],
    }


# ---------------------------------------------------------------- 工具 4：離心換算

RCF_CONST = 1.118e-5  # RCF = 1.118 × 10⁻⁵ × r(cm) × rpm²


def rpm_to_g(value, mode="rpm_to_g", radius_cm=None):
    """離心轉速 ↔ g 值。radius_cm 是轉子半徑（cm），不同離心機不一樣，不能用猜的。"""
    if mode not in ("rpm_to_g", "g_to_rpm"):
        return {"ok": False, "error": "mode 必須是 rpm_to_g 或 g_to_rpm。"}
    if radius_cm is None:
        return {"ok": False, "error": "需要轉子半徑 radius_cm（看離心機或轉子說明，桌上型微量離心機常見約 7～9 cm）。"}
    if not _positive(value, radius_cm) or radius_cm > 50:
        return {"ok": False, "error": "轉速／g 值與半徑都必須是正數，半徑請在 50 cm 以內。"}
    if mode == "rpm_to_g":
        g = RCF_CONST * radius_cm * value ** 2
        out = {"rpm": fmt(value), "rcf_g": fmt(g), "summary": f"{fmt(value)} rpm（半徑 {fmt(radius_cm)} cm）≈ {fmt(g)} × g"}
        key = fmt(g)
    else:
        rpm = math.sqrt(value / (RCF_CONST * radius_cm))
        out = {"rcf_g": fmt(value), "rpm": fmt(rpm), "summary": f"{fmt(value)} × g（半徑 {fmt(radius_cm)} cm）≈ {fmt(rpm)} rpm"}
        key = fmt(rpm)
    return {"ok": True, **out, "radius_cm": fmt(radius_cm),
            "formula_used": "RCF = 1.118 × 10⁻⁵ × r(cm) × rpm²", "key_numbers": [key]}


# ---------------------------------------------------------------- 工具 5：化學品危害

def chem_hazard(name):
    chem_id = find_chemical(name)
    if chem_id is None:
        return {"ok": False, "error": f"自建化學品表裡沒有「{name}」；請以原廠 SDS 為準，不要讓 AI 猜危害。",
                "known_chemicals": list(CHEMICALS)}
    c = CHEMICALS[chem_id]
    return {"ok": True, "chemical": chem_id, "name_zh": c["name_zh"], "ghs": c["ghs"],
            "hazardous": is_hazardous(chem_id), "hazard": c["hazard_summary"], "ppe": c["ppe"],
            "handling": c["handling"], "waste": c["waste"], "rule_query": c["rule_query"],
            "source_note": "自建教學用表，實際以試劑原廠 SDS 為準", "key_numbers": []}


# ---------------------------------------------------------------- 工具登記表

TOOL_SPECS = {
    "dilution": {"func": dilution, "label": "🧮 稀釋 C1V1=C2V2",
                 "required": {"stock_conc": "number", "stock_unit": "text", "final_conc": "number",
                              "final_unit": "text", "final_volume": "number", "volume_unit": "text"},
                 "optional": {}},
    "molarity_mass": {"func": molarity_mass, "label": "⚖️ 秤重計算",
                      "required": {"reagent": "text", "concentration": "number", "conc_unit": "text",
                                   "volume": "number", "volume_unit": "text"},
                      "optional": {"solvent": "text"}},
    "master_mix": {"func": master_mix, "label": "🧪 Master mix",
                   "required": {"reactions": "int"},
                   "optional": {"reaction_volume_ul": "number", "template_ul": "number",
                                "extra_reactions": "number", "components": "list"}},
    "rpm_to_g": {"func": rpm_to_g, "label": "🌀 離心換算",
                 "required": {"value": "number", "radius_cm": "number"},
                 "optional": {"mode": "text"}},
    "chem_hazard": {"func": chem_hazard, "label": "☣️ 化學品危害",
                    "required": {"name": "text"}, "optional": {}},
}


def type_ok(value, kind) -> bool:
    if kind == "text":
        return isinstance(value, str) and 0 < len(value.strip()) <= 200
    if kind == "int":
        return type(value) is int
    if kind == "number":
        return type(value) in (int, float) and math.isfinite(value)
    if kind == "list":
        return isinstance(value, list)
    return False


def validate_call(name, args, specs=None) -> None:
    """LLM 只能「請求」工具；名稱、參數、型別由 Python 檢查，不合格就拒絕（raise ValueError）。"""
    specs = specs or TOOL_SPECS
    if name not in specs:
        raise ValueError(f"不允許的工具「{name}」。")
    if not isinstance(args, dict):
        raise ValueError(f"{name} 的 arguments 必須是物件。")
    spec = specs[name]
    allowed = {**spec["required"], **spec["optional"]}
    missing = set(spec["required"]) - set(args)
    extra = set(args) - set(allowed)
    if missing or extra:
        raise ValueError(f"{name} 參數不符：缺少 {sorted(missing)}、多出 {sorted(extra)}。")
    for key, value in args.items():
        if not type_ok(value, allowed[key]):
            raise ValueError(f"{name} 的參數 {key} 型別不對（需要 {allowed[key]}，收到 {value!r}）。")
