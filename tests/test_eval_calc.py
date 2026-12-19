"""確認評估題的標準答案正確：用「正確的工具呼叫」跑一次，每題都要對；並測試評分流程（假模型）。"""
import json

from labagent import eval_calc as E

ORACLE = [
    ("molarity_mass", {"reagent": "EDTA", "concentration": 0.5, "conc_unit": "M", "volume": 250, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "NaCl", "concentration": 150, "conc_unit": "mM", "volume": 100, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "Tris", "concentration": 1, "conc_unit": "M", "volume": 1, "volume_unit": "L"}),
    ("molarity_mass", {"reagent": "MgCl2", "concentration": 12.5, "conc_unit": "mM", "volume": 350, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "CaCl2", "concentration": 0.1, "conc_unit": "M", "volume": 200, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "agarose", "concentration": 1, "conc_unit": "%", "volume": 50, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "agarose", "concentration": 1.5, "conc_unit": "%", "volume": 120, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "IPTG", "concentration": 100, "conc_unit": "mM", "volume": 10, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "SDS", "concentration": 10, "conc_unit": "%", "volume": 500, "volume_unit": "mL"}),
    ("molarity_mass", {"reagent": "glycine", "concentration": 192, "conc_unit": "mM", "volume": 1, "volume_unit": "L"}),
    ("dilution", {"stock_conc": 50, "stock_unit": "X", "final_conc": 1, "final_unit": "X", "final_volume": 500, "volume_unit": "mL"}),
    ("dilution", {"stock_conc": 10, "stock_unit": "X", "final_conc": 1, "final_unit": "X", "final_volume": 2, "volume_unit": "L"}),
    ("dilution", {"stock_conc": 95, "stock_unit": "%", "final_conc": 70, "final_unit": "%", "final_volume": 100, "volume_unit": "mL"}),
    ("dilution", {"stock_conc": 5, "stock_unit": "M", "final_conc": 150, "final_unit": "mM", "final_volume": 100, "volume_unit": "mL"}),
    ("dilution", {"stock_conc": 100, "stock_unit": "uM", "final_conc": 10, "final_unit": "uM", "final_volume": 50, "volume_unit": "uL"}),
    ("dilution", {"stock_conc": 250, "stock_unit": "ng/uL", "final_conc": 10, "final_unit": "ng/uL", "final_volume": 20, "volume_unit": "uL"}),
    ("master_mix", {"reactions": 12}),
    ("master_mix", {"reactions": 8, "reaction_volume_ul": 20, "components": [
        {"name": "2X SYBR mix", "stock": 2, "final": 1}, {"name": "Forward primer", "stock": 10, "final": 0.5},
        {"name": "Reverse primer", "stock": 10, "final": 0.5}]}),
    ("rpm_to_g", {"value": 13000, "radius_cm": 8.5}),
    ("rpm_to_g", {"value": 12000, "radius_cm": 7, "mode": "g_to_rpm"}),
]


def oracle_llm(system, user, temperature=0, max_tokens=0, **kw):
    if system == E.PURE_PROMPT:  # 假的純 LLM：前 10 題答對、後 10 題故意差 5%
        return json.dumps({"answers": [{"id": i + 1, "value": q[1] * (1 if i < 10 else 1.05)}
                                       for i, q in enumerate(E.QUESTIONS)]})
    return json.dumps({"calls": [{"id": i + 1, "tool": t, "arguments": a} for i, (t, a) in enumerate(ORACLE)]})


def test_ground_truth_matches_tools():
    rows, summary, _ = E.run(oracle_llm)
    wrong = [(r["id"], r["agent"], r["answer"]) for r in rows if not r["agent_ok"]]
    assert wrong == []
    assert (summary["pure_llm_correct"], summary["agent_correct"]) == (10, 20)
