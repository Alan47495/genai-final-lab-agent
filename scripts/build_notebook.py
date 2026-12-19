"""產生 Colab 筆記本 Final_LabAgent.ipynb（用程式產生，避免手動編輯 JSON 出錯）。"""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Alan47495/genai-final-lab-agent"
nb = nbf.v4.new_notebook()
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md(f"""
# 🧑‍🔬 阿哲學長 Lab Agent：會規劃、會計算、會查守則的實驗室 AI 助理

**中興 4113052132 生科3 蔡宸維｜生成式 AI 期末專案**

> 輸入「明天要做什麼實驗」，Agent 會自己拆步驟（**Planning**）、呼叫 Python 工具算配方（**Tool Use**）、
> 到實驗室安全衛生守則裡查注意事項（**RAG**），再由「審稿學姊」檢查數字與引用（**Reflection**），輸出一張「實驗當日準備單」。

- 🎬 Demo 影片：（YouTube 連結）
- 💻 程式碼：{REPO}

## 🔑 助教執行方式
1. Colab 左側 🔑「密鑰」新增名稱 **`Groq`** 的 Groq API key，並開啟本筆記本存取權。
2. **執行階段 → 全部執行**。程式碼與向量庫都會自動從 GitHub 下載。
3. 第 6 節會出現 `gradio.live` 公開網址，點開即可使用 4 個分頁。

> ⚠️ Groq 免費額度：gpt-oss-120b **每分鐘 8000 tokens、每天 20 萬 tokens（約 7 次完整規劃）與 100 次請求**。一次「實驗規劃」約用 4～6 次請求、1～3 分鐘（碰到每分鐘上限會自動等待）。

## 系統架構
```
使用者：「明天要做質體小量萃取，6 管菌液，之後跑 1% 膠」
   │
   ▼  ① Planner（Planning）：LLM 輸出 JSON 計畫（標準流程、要算什麼、要查哪些化學品）
   ▼  ② Executor（Tool Use + RAG）：LLM 為每個步驟選工具與參數 → Python 檢查後執行
   │      🧮 dilution  ⚖️ molarity_mass  🧪 master_mix  🌀 rpm_to_g  ☣️ chem_hazard  🧯 search_rules（HW7 FAISS）
   ▼  ③ Writer：阿哲學長只根據工具結果寫準備單（配方表／時間表／安全／廢液／檢查清單）
   ▼  ④ Reviewer（Reflection）：Python 硬性檢查（數字、引用、危害化學品）＋審稿學姊 LLM（流程正確性）
   │      有問題 → 補查工具（退回 Executor）→ Writer 修改，最多 2 輪
   ▼
📋 實驗當日準備單（Markdown，可下載）
```
""")

md("## 1. 安裝套件、下載程式碼\n與 HW7／HW8 相同版本。程式碼放在 GitHub 的 `labagent/` 套件裡，筆記本只負責展示與說明。")
code(f"""
%pip install -q "aisuite[groq]==0.2.0" "groq==0.37.1" "gradio==6.30.0" "sentence-transformers==6.1.0" "transformers==5.20.1" "faiss-cpu==1.15.1" tiktoken pytest
!rm -rf genai-final-lab-agent && git clone -q --depth 1 {REPO}.git
%cd genai-final-lab-agent
!ls labagent labagent/data results
""")

md("## 2. 連接 Groq\n從 Colab 密鑰 `Groq` 讀取，不寫進程式、也不印出來。")
code("""
import os
from getpass import getpass
key = ""
try:
    from google.colab import userdata
    key = userdata.get("Groq") or ""
except Exception:
    pass
if not key.strip():
    key = getpass("請輸入 Groq API key（輸入不會顯示）：")
os.environ["GROQ_API_KEY"] = key.strip()
del key
print("已設定 Groq 金鑰；模型：", os.environ.get("LAB_AGENT_MODEL", "groq:openai/gpt-oss-120b"))
""")

md("""
## 3. 工具與 Agent 流程的自動測試（不花 API 額度）
- `test_tools.py`：5 個計算／查表工具，答案都先手算過（例如 0.5 M × 0.25 L × 372.24 = 46.53 g）
- `test_agent.py`：用「照劇本回答的假模型」測 Agent 流程：正常通過、Reflection 抓到錯誤並修改、修改 2 輪仍失敗、Executor JSON 壞掉時的保底路由、拒絕捏造數據、誤判（「原廠 SDS」不是十二烷基硫酸鈉）
- `test_eval_calc.py`：確認評估用的 20 題標準答案正確
""")
code("!python -m pytest -q tests")

md("## 4. 工具箱：計算一律交給 Python\nLLM 只決定「用哪個工具、參數是什麼」；工具會擋掉不合理的請求（例如越稀釋越濃、單位類別不同）。")
code("""
import json
from labagent.tools import dilution, molarity_mass, master_mix, rpm_to_g, chem_hazard, CHEMICALS
show = lambda r: print(json.dumps({k: v for k, v in r.items() if k != "key_numbers"}, ensure_ascii=False, indent=1))
show(dilution(50, "X", 1, "X", 500, "mL"))
show(molarity_mass("agarose", 1, "%", 50, "mL"))
show(master_mix(12))
show(rpm_to_g(13000, radius_cm=8.5))
show(dilution(10, "uM", 20, "uM", 100, "uL"))   # 做不到 → ok=False，不會硬擠數字
print("化學品表：", len(CHEMICALS), "種：", "、".join(CHEMICALS))
show(chem_hazard("溴化乙錠"))
""")

md("## 5. 載入 HW7 的安全守則向量庫（RAG）\n`rag-data.zip` 從 HW7 的 GitHub 自動下載，沿用 EmbeddingGemma 2 + FAISS；模型載不起來時自動改用關鍵字檢索（保底）。")
code("""
from labagent.rag import load_rule_base
rules = load_rule_base()
for h in rules.search("EtBr 污染的膠與廢液怎麼處理", 3):
    print(h["doc_id"], h["title"], round(h["score"], 3))
""")

md("""
## 6. 一步一步看 Agent 怎麼做事（會呼叫 Groq，約 4～6 次請求）
`run_agent()` 是產生器，每完成一個階段就回報一次，這裡把每個階段攤開。
""")
code("""
from IPython.display import Markdown, display
from labagent.agent import run_agent
from labagent.app import plan_md, calls_rows, review_md
import pandas as pd

REQUEST = "明天要做質體小量萃取，6 管菌液，之後要跑 1% agarose 膠確認"
RUN_DEMO = True
trace = None
if RUN_DEMO:
    for stage, trace in run_agent(REQUEST, rules=rules):
        print("✔ 階段完成：", stage)
    print(trace["status"])
""")
code("""
if trace:
    display(Markdown("### ① Planner 的計畫\\n" + plan_md(trace)))
    display(Markdown("### ② Executor 的工具呼叫"))
    display(pd.DataFrame(calls_rows(trace), columns=["#", "步驟", "工具", "參數（LLM 決定）", "結果（Python 計算）"]))
""")
code("""
if trace:
    display(Markdown(review_md(trace)))
    if len(trace["drafts"]) > 1:
        display(Markdown("---\\n### 第一版草稿（審稿前）\\n" + trace["drafts"][0]))
""")
code("""
if trace:
    display(Markdown("---\\n### 📋 最終準備單（審稿後）\\n" + trace["final"]))
""")

md("""
## 7. 評估結果（提案第八節）
以下讀取我在本機跑完的結果（`results/`），不重新花額度；要重跑可執行 `scripts/run_eval_calc.py`、`scripts/run_eval_scenarios.py`。
""")
code("""
display(Markdown(open("results/eval_calc_gpt-oss-120b.md", encoding="utf-8").read().split("| # |")[0]))
display(Markdown(open("results/eval_calc_gpt-oss-20b.md", encoding="utf-8").read()))
""")
code("""display(Markdown(open("results/eval_scenarios.md", encoding="utf-8").read()))""")

md("## 8. Gradio 介面（4 個分頁）\n`share=True` 會產生臨時公開網址：**拿到網址的人可以用你的 Groq 額度**，只在展示時啟動。")
code("""
from labagent.app import build_app, CSS
demo = build_app(rules)
demo.queue(max_size=8, default_concurrency_limit=1)
demo.launch(share=True, inline=False, css=CSS)
""")
code("""
STOP_DEMO = False   # 展示結束後改成 True 執行，關閉服務
if STOP_DEMO:
    demo.close()
""")

nb["cells"] = cells
nb["metadata"] = {"colab": {"provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"},
                  "language_info": {"name": "python"}}
out = ROOT / "Final_LabAgent.ipynb"
nbf.write(nb, out)
print("wrote", out)
