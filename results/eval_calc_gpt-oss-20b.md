# 評估 1：計算正確率（groq:openai/gpt-oss-20b）

純 LLM：**19/20**　Agent（LLM 選工具＋Python 計算）：**18/20**　（相對誤差 ≤ 1% 算對）

> 備註：整段 JSON 不合法，逐題撿回 18 題 

| # | 題目 | 標準答案 | 純 LLM | Agent | Agent 用的工具 |
|---|---|---|---|---|---|
| 1 | 配 250 mL 0.5 M EDTA（Na2EDTA·2H2O，FW 372.24）要秤幾 g？ | 46.53 g | ✅ 46.53 | ✅ 46.53 | molarity_mass |
| 2 | 配 100 mL 150 mM NaCl 要秤幾 g？ | 0.8766 g | ✅ 0.8766 | ✅ 0.8766 | molarity_mass |
| 3 | 配 1 L 1 M Tris base 要秤幾 g？ | 121.14 g | ✅ 121.14 | ✅ 121.1 | molarity_mass |
| 4 | 配 350 mL 12.5 mM MgCl2（用 MgCl2·6H2O）要秤幾 g？ | 0.8894 g | ✅ 0.889 | ✅ 0.8894 | molarity_mass |
| 5 | 配 200 mL 0.1 M CaCl2（用 CaCl2·2H2O）要秤幾 g？ | 2.94 g | ✅ 2.9396 | ✅ 2.94 | molarity_mass |
| 6 | 配 50 mL 1% (w/v) agarose 膠要秤幾 g agarose？ | 0.5 g | ✅ 0.5 | ✅ 0.5 | molarity_mass |
| 7 | 配 120 mL 1.5% (w/v) agarose 膠要秤幾 g agarose？ | 1.8 g | ✅ 1.8 | ✅ 1.8 | molarity_mass |
| 8 | 配 10 mL 100 mM IPTG 要秤幾 g？ | 0.2383 g | ✅ 0.2383 | ✅ 0.2383 | molarity_mass |
| 9 | 配 500 mL 10% (w/v) SDS 要秤幾 g？ | 50 g | ✅ 50 | ✅ 50.0 | molarity_mass |
| 10 | 配 1 L 25 mM Tris + 192 mM glycine 的 running buffer，glycine 要秤幾 g？ | 14.41 g | ✅ 14.42 | ✅ 14.41 | molarity_mass |
| 11 | 50X TAE 稀釋成 1X、總量 500 mL，要取幾 mL 50X TAE？ | 10 mL | ✅ 10 | ✅ 10.0 | dilution |
| 12 | 10X PBS 稀釋成 1X、總量 2 L，要取幾 mL 10X PBS？ | 200 mL | ✅ 200 | ❌ 這題的 JSON 格式壞掉，沒有可執行的工具請求 | None |
| 13 | 95% 酒精稀釋成 70%、總量 100 mL，要取幾 mL 95% 酒精？ | 73.68 mL | ✅ 74 | ✅ 73.68 | dilution |
| 14 | 5 M NaCl 稀釋成 150 mM、總量 100 mL，要取幾 mL 5 M NaCl？ | 3 mL | ✅ 3 | ✅ 3.0 | dilution |
| 15 | 100 µM primer stock 稀釋成 10 µM、總量 50 µL，要取幾 µL stock？ | 5 uL | ✅ 5 | ✅ 5.0 | dilution |
| 16 | 質體 250 ng/µL 稀釋成 10 ng/µL、總量 20 µL，要取幾 µL 質體？ | 0.8 uL | ✅ 0.8 | ✅ 0.8 | dilution |
| 17 | 12 管 PCR，每管 25 µL，用 2X master mix，多配 1 份（n+1），2X mix 總共要加幾 µL？ | 162.5 uL | ✅ 162.5 | ✅ 162.5 | master_mix |
| 18 | 8 管 qPCR，每管 20 µL，primer 10 µM 終濃度 0.5 µM，多配 1 份，forward primer 總共要加幾 µL？ | 9 uL | ❌ 8 | ✅ 9.0 | master_mix |
| 19 | 離心機轉子半徑 8.5 cm，13,000 rpm 約等於幾 × g？ | 16060 g-force | ✅ 16100 | ✅ 16060.0 | rpm_to_g |
| 20 | 離心機轉子半徑 7 cm，要達到 12,000 × g 需要幾 rpm？ | 12380 rpm | ✅ 12380 | ❌ 這題的 JSON 格式壞掉，沒有可執行的工具請求 | None |