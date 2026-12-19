"""評估 1：計算正確率。20 題配方題，「純 LLM 直接回答」vs「Agent：LLM 選工具＋Python 計算」。

為了省 Groq 免費額度（每天 100 次請求），兩種方法都把 20 題放在同一次請求裡：
- 純 LLM：一次回答 20 題，輸出 JSON 數字。
- Agent：一次為 20 題各選一個工具與參數（和 Executor 相同的工具說明），Python 執行。
標準答案由手算（並用工具 assert 交叉驗證）而來；相對誤差 ≤ 1% 算對。
"""
from __future__ import annotations

import json
import re

from . import prompts
from .llm import parse_json
from .tools import TOOL_SPECS, validate_call

# (題目, 標準答案數值, 單位, 答案說明)  —— 標準答案的算式寫在說明裡
QUESTIONS = [
    ("配 250 mL 0.5 M EDTA（Na2EDTA·2H2O，FW 372.24）要秤幾 g？", 46.53, "g", "0.5×0.25×372.24"),
    ("配 100 mL 150 mM NaCl 要秤幾 g？", 0.8766, "g", "0.15×0.1×58.44"),
    ("配 1 L 1 M Tris base 要秤幾 g？", 121.14, "g", "1×1×121.14"),
    ("配 350 mL 12.5 mM MgCl2（用 MgCl2·6H2O）要秤幾 g？", 0.8894, "g", "0.0125×0.35×203.30"),
    ("配 200 mL 0.1 M CaCl2（用 CaCl2·2H2O）要秤幾 g？", 2.940, "g", "0.1×0.2×147.01"),
    ("配 50 mL 1% (w/v) agarose 膠要秤幾 g agarose？", 0.5, "g", "1/100×50"),
    ("配 120 mL 1.5% (w/v) agarose 膠要秤幾 g agarose？", 1.8, "g", "1.5/100×120"),
    ("配 10 mL 100 mM IPTG 要秤幾 g？", 0.2383, "g", "0.1×0.01×238.30"),
    ("配 500 mL 10% (w/v) SDS 要秤幾 g？", 50, "g", "10/100×500"),
    ("配 1 L 25 mM Tris + 192 mM glycine 的 running buffer，glycine 要秤幾 g？", 14.41, "g", "0.192×1×75.07"),
    ("50X TAE 稀釋成 1X、總量 500 mL，要取幾 mL 50X TAE？", 10, "mL", "500/50"),
    ("10X PBS 稀釋成 1X、總量 2 L，要取幾 mL 10X PBS？", 200, "mL", "2000/10"),
    ("95% 酒精稀釋成 70%、總量 100 mL，要取幾 mL 95% 酒精？", 73.68, "mL", "70×100/95"),
    ("5 M NaCl 稀釋成 150 mM、總量 100 mL，要取幾 mL 5 M NaCl？", 3, "mL", "0.15×100/5"),
    ("100 µM primer stock 稀釋成 10 µM、總量 50 µL，要取幾 µL stock？", 5, "uL", "10×50/100"),
    ("質體 250 ng/µL 稀釋成 10 ng/µL、總量 20 µL，要取幾 µL 質體？", 0.8, "uL", "10×20/250"),
    ("12 管 PCR，每管 25 µL，用 2X master mix，多配 1 份（n+1），2X mix 總共要加幾 µL？", 162.5, "uL", "12.5×13"),
    ("8 管 qPCR，每管 20 µL，primer 10 µM 終濃度 0.5 µM，多配 1 份，forward primer 總共要加幾 µL？", 9, "uL", "20×0.5/10×9"),
    ("離心機轉子半徑 8.5 cm，13,000 rpm 約等於幾 × g？", 16060, "g-force", "1.118e-5×8.5×13000²"),
    ("離心機轉子半徑 7 cm，要達到 12,000 × g 需要幾 rpm？", 12380, "rpm", "√(12000/(1.118e-5×7))"),
]

PURE_PROMPT = prompts.PURE_LLM_PROMPT + """
你會收到一個 JSON 陣列，每題有 id 與 question。請逐題算出答案，只輸出 JSON 物件：
{"answers": [{"id": 題號, "value": 數字, "unit": "g"|"mL"|"uL"|"g-force"|"rpm"}]}
value 只能是數字（不要字串、不要單位）。不要任何說明文字。"""

ROUTER_PROMPT = prompts.EXECUTOR_PROMPT.split("只輸出一個 JSON 物件")[0] + """
這次你會收到一個 JSON 陣列，每題有 id 與 question。請為每題選一個最適合的工具與參數（不要自己算答案）。
只輸出 JSON 物件：{"calls": [{"id": 題號, "tool": 工具名稱, "arguments": {...}}]}，不要任何說明文字。
"""


def _payload():
    return json.dumps([{"id": i + 1, "question": q} for i, (q, *_rest) in enumerate(QUESTIONS)], ensure_ascii=False)


def _to_unit(value_text: str) -> tuple[float, str]:
    """把工具輸出的 '46.53 g'、'876.6 mg'、'10 mL'、'800 nL'… 換成標準單位。"""
    num, unit = value_text.split()[:2]
    v = float(num)
    table = {"g": (1, "g"), "mg": (1e-3, "g"), "µg": (1e-6, "g"), "L": (1000, "mL"), "mL": (1, "mL"), "µL": (1, "uL")}
    f, u = table[unit]
    return v * f, u


def tool_value(tool, result, question_index):
    """從工具結果取出和標準答案同單位的數值。"""
    if not result.get("ok"):
        return None
    unit = QUESTIONS[question_index][2]
    if tool == "molarity_mass":
        return _to_unit(result["weigh"])[0]
    if tool == "dilution":
        v, u = _to_unit(result["stock_volume"])
        return v if u == unit else (v * 1000 if unit == "uL" else v / 1000)
    if tool == "master_mix":
        q = QUESTIONS[question_index][0]
        want = "primer" if "primer" in q else "master"
        for r in result["recipe"]:
            if want in r["component"].lower() or (want == "master" and "mix" in r["component"].lower()):
                return float(r["total_ul"])
    if tool == "rpm_to_g":
        return float(result["rcf_g"] if unit == "g-force" else result["rpm"])
    return None


def score(value, answer):
    return value is not None and answer != 0 and abs(value - answer) / abs(answer) <= 0.01


def salvage_items(raw, key):
    """整段 JSON 合法就直接用；不合法時逐一撿回格式正確的 {"id": ...} 物件（壞掉的那題算錯）。"""
    try:
        return {x.get("id"): x for x in parse_json(raw).get(key, []) if isinstance(x, dict)}, None
    except (ValueError, AttributeError):
        pass
    dec, items, i = json.JSONDecoder(), {}, 0
    while (i := raw.find('{"id"', i)) != -1:
        try:
            obj, end = dec.raw_decode(raw, i)
            items[obj.get("id")] = obj
            i = end
        except json.JSONDecodeError:
            i += 1
    return items, f"整段 JSON 不合法，逐題撿回 {len(items)} 題"


def score_raw(pure_raw, route_raw):
    pure, pure_err = salvage_items(pure_raw, "answers")
    routes, route_err = salvage_items(route_raw, "calls")
    rows = []
    for i, (q, ans, unit, how) in enumerate(QUESTIONS):
        pid = i + 1
        p = pure.get(pid, {})
        pv = p.get("value") if isinstance(p.get("value"), (int, float)) else None
        c = routes.get(pid, {})
        tool, args = c.get("tool"), c.get("arguments", {})
        try:
            validate_call(tool, args)
            result = TOOL_SPECS[tool]["func"](**args)
        except (ValueError, TypeError) as exc:
            result = {"ok": False, "error": str(exc) if c else "這題的 JSON 格式壞掉，沒有可執行的工具請求"}
        tv = tool_value(tool, result, i)
        rows.append({"id": pid, "question": q, "answer": ans, "unit": unit, "formula": how,
                     "pure_llm": pv, "pure_ok": score(pv, ans),
                     "tool": tool, "arguments": args, "agent": tv, "agent_ok": score(tv, ans),
                     "tool_error": None if result.get("ok") else result.get("error")})
    summary = {"n": len(rows), "pure_llm_correct": sum(r["pure_ok"] for r in rows),
               "agent_correct": sum(r["agent_ok"] for r in rows), "pure_parse_note": pure_err, "agent_parse_note": route_err}
    return rows, summary


def run(llm):
    """llm(system, user, temperature, max_tokens, reasoning=...)；回傳 (rows, summary, raw)。"""
    pure_raw = llm(PURE_PROMPT, _payload(), 0, 6000, reasoning="low")
    route_raw = llm(ROUTER_PROMPT, _payload(), 0, 6000, reasoning="low")
    rows, summary = score_raw(pure_raw, route_raw)
    return rows, summary, {"pure_raw": pure_raw, "route_raw": route_raw}
