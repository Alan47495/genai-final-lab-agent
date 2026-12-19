"""工具單元測試：答案都先手算過（算式寫在註解）。"""
import pytest

from labagent.tools import (CHEMICALS, chem_hazard, dilution, find_chemical, master_mix,
                            molarity_mass, rpm_to_g, validate_call)


def test_chemical_table_loads_and_has_enough_rows():
    assert len(CHEMICALS) >= 20
    for cid, c in CHEMICALS.items():
        assert c["name_zh"] and c["ppe"] and c["waste"], cid


@pytest.mark.parametrize("name,expected", [
    ("EtBr", "EtBr"), ("溴化乙錠", "EtBr"), ("β-ME", "b-ME"), ("beta-mercaptoethanol", "b-ME"),
    ("TRIzol", "Trizol"), ("氯仿", "Chloroform"), ("EDTA", "EDTA"), ("Tris-HCl", "Tris-HCl"),
    ("tris", "Tris"), ("70% 酒精", "Ethanol"), ("PFA", "Formaldehyde"), ("不存在", None),
])
def test_find_chemical(name, expected):
    assert find_chemical(name) == expected


def test_molarity_mass():
    # 0.5 mol/L × 0.25 L × 372.24 g/mol = 46.53 g
    assert molarity_mass("EDTA", 0.5, "M", 250, "mL")["weigh"] == "46.53 g"
    # 0.15 × 0.1 × 58.44 = 0.8766 g
    assert molarity_mass("NaCl", 150, "mM", 100, "mL")["weigh"] == "876.6 mg"
    # 1 × 1 × 121.14 = 121.14 → 4 位有效數字
    assert molarity_mass("Tris", 1, "M", 1, "L")["weigh"] == "121.1 g"
    # 1% (w/v) × 50 mL = 0.5 g
    assert molarity_mass("agarose", 1, "%", 50, "mL")["weigh"] == "500 mg"
    # 液體：0.1 × 0.01 × 78.13 = 0.07813 g；÷ 1.114 g/mL = 0.070135 mL
    r = molarity_mass("β-ME", 0.1, "M", 10, "mL")
    assert r["weigh"] == "78.13 mg" and r["liquid_volume"] == "70.13 µL"
    assert molarity_mass("不存在", 1, "M", 1, "L")["ok"] is False
    assert molarity_mass("NaCl", 1, "X", 1, "L")["ok"] is False


def test_dilution():
    tae = dilution(50, "X", 1, "X", 500, "mL")
    assert (tae["stock_volume"], tae["diluent_volume"]) == ("10 mL", "490 mL")
    assert dilution(5, "M", 150, "mM", 100, "mL")["stock_volume"] == "3 mL"
    # 70 / 95 × 100 = 73.68 mL；水 26.32 mL
    etoh = dilution(95, "%", 70, "%", 100, "mL")
    assert (etoh["stock_volume"], etoh["diluent_volume"]) == ("73.68 mL", "26.32 mL")
    assert dilution(10, "uM", 20, "uM", 100, "uL")["ok"] is False      # 越稀釋越濃
    assert dilution(1, "M", 10, "mg/mL", 10, "mL")["ok"] is False      # 單位類別不同
    assert dilution(100, "uM", 10, "nM", 10, "uL")["warnings"]         # 取 0.001 µL → 警告
    assert dilution(10, "µM", 1, "μM", 50, "µL")["stock_volume"] == "5 µL"  # µ／μ 都認得


def test_master_mix_default_pcr():
    # 13 份（12+1）；每管 12.5 / 1 / 1 / 水 25-12.5-2-1 = 9.5
    r = master_mix(12)
    assert [x["total_ul"] for x in r["recipe"]] == ["162.5", "13", "13", "123.5"]
    assert r["aliquot_per_tube_ul"] == "24"
    assert master_mix(12.0)["ok"] is False
    assert master_mix(0)["ok"] is False


def test_master_mix_custom_components():
    # 20 µL qPCR：2X SYBR 10 µL、primer 10 µM→0.5 µM 各 1 µL、template 2 µL → 水 6 µL；8+1 份
    r = master_mix(8, reaction_volume_ul=20, template_ul=2, components=[
        {"name": "2X SYBR mix", "stock": 2, "final": 1},
        {"name": "F primer", "stock": 10, "final": 0.5},
        {"name": "R primer", "stock": 10, "final": 0.5}])
    assert [x["total_ul"] for x in r["recipe"]] == ["90", "9", "9", "54"]
    too_much = master_mix(4, reaction_volume_ul=10, components=[{"name": "x", "per_reaction_ul": 11}])
    assert too_much["ok"] is False


def test_rpm_to_g():
    # 1.118e-5 × 8.5 × 13000² = 16060
    assert rpm_to_g(13000, radius_cm=8.5)["rcf_g"] == "16060"
    # √(16000 / (1.118e-5 × 8.5)) = 12975.6 → 12980
    assert rpm_to_g(16000, mode="g_to_rpm", radius_cm=8.5)["rpm"] == "12980"
    assert rpm_to_g(13000)["ok"] is False  # 沒有半徑不能算


def test_chem_hazard():
    etbr = chem_hazard("EtBr")
    assert etbr["ok"] and etbr["hazardous"] and "EtBr" in etbr["waste"]
    assert chem_hazard("NaCl")["hazardous"] is False
    assert chem_hazard("ABC123")["ok"] is False


@pytest.mark.parametrize("name,args", [
    ("delete_file", {}),
    ("master_mix", {"reactions": 12.0}),
    ("master_mix", {"reactions": True}),
    ("molarity_mass", {"reagent": "NaCl", "concentration": "0.5", "conc_unit": "M", "volume": 1, "volume_unit": "L"}),
    ("dilution", {"stock_conc": 50, "stock_unit": "X"}),
    ("chem_hazard", {"name": "EtBr", "extra": 1}),
])
def test_validate_call_rejects(name, args):
    with pytest.raises(ValueError):
        validate_call(name, args)


def test_molarity_mass_solvent():
    r = molarity_mass("agarose", 1, "%", 50, "mL", solvent="1X TAE")
    assert "1X TAE" in r["steps"][1] and r["weigh"] == "500 mg"
    validate_call("molarity_mass", {"reagent": "agarose", "concentration": 1, "conc_unit": "%",
                                    "volume": 50, "volume_unit": "mL", "solvent": "1X TAE"})
