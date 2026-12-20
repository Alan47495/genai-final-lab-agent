# 🧑‍🔬 阿哲學長 Lab Agent

中興大學 生科3 蔡宸維｜生成式 AI 課程期末專案

輸入「明天要做什麼實驗」，Agent 會自己拆步驟（**Planning**）、呼叫 Python 工具算配方（**Tool Use**）、到實驗室《安全衛生工作守則》裡查注意事項（**RAG**），再由「審稿學姊」檢查數字與引用（**Reflection**），輸出一張「實驗當日準備單」。實驗失敗時，同一個學長也能幫忙除錯。

- 🎬 Demo 影片：https://youtu.be/VXKqXd7xLYE
- 📓 Colab：[Final_LabAgent.ipynb](https://colab.research.google.com/drive/1K8bVxi3ihlxADEdgAIRt-EeO8MKkyWHd?usp=sharing)

## 架構

| 階段 | 方法 | 誰負責 |
|---|---|---|
| ① Planner | Planning | LLM 輸出 JSON 計畫：標準流程、要算什麼、要查哪些化學品 |
| ② Executor | Tool Use + RAG | LLM 選工具與參數，Python 檢查名稱／參數／型別後才執行 |
| ③ Writer | — | 阿哲學長只根據工具結果寫準備單 |
| ④ Reviewer | Reflection | Python 硬性檢查（數字照抄、引用存在、危害化學品有寫防護與廢液）＋審稿學姊 LLM（流程正確性）；有問題就補查工具並修改，最多 2 輪 |

工具：`dilution`（C1V1=C2V2）、`molarity_mass`（秤重，M 或 % w/v）、`master_mix`（n+1）、`rpm_to_g`、`chem_hazard`（自建 38 種化學品表）、`search_rules`（HW7 的 FAISS 向量庫，35 節守則）。

## 檔案

| 路徑 | 說明 |
|---|---|
| `labagent/tools.py` | 5 個計算／查表工具與工具登記表（不呼叫 AI） |
| `labagent/data/chemicals.csv` | 自建化學品危害表（GHS、防護具、廢液分類、分子量、密度） |
| `labagent/rag.py` | 載入 HW7 `rag-data.zip`，包成 `search_rules()`；embedding 載入失敗時改用關鍵字檢索 |
| `labagent/prompts.py` | Planner／Executor／Writer／Reviewer／除錯／安全問答的 system prompt |
| `labagent/agent.py` | Agent 主流程與 Python 審稿檢查 |
| `labagent/app.py` | Gradio 介面（📋 實驗規劃、🧮 快速計算、🧯 安全問答、🔍 實驗除錯） |
| `labagent/eval_calc.py` | 評估 1：20 題計算，純 LLM vs Agent |
| `tests/` | 40 個離線測試（假模型，不花 API 額度） |
| `results/` | 評估結果 |
| `scripts/` | 本機啟動、評估、產生筆記本 |

## 本機執行

```bash
pip install "aisuite[groq]==0.2.0" "groq==0.37.1" "gradio==6.30.0" "sentence-transformers==6.1.0" "transformers==5.20.1" "faiss-cpu==1.15.1" torchvision tiktoken pytest
python -m pytest -q tests            # 不需要金鑰
export GROQ_API_KEY=...              # Windows PowerShell：$env:GROQ_API_KEY="..."
python scripts/serve.py              # http://127.0.0.1:7860
```

## 限制

- 守則是 104 年版，化學品表是教學用自建表；實際以學校環安中心規定、實驗室 SOP 與原廠 SDS 為準。
- Groq 免費額度每分鐘 8000 tokens、每天 20 萬 tokens（約 7 次完整規劃）與 100 次請求：一次規劃約 4～6 次請求、1～3 分鐘。
- 審稿的 Python 檢查只能確認「數字有照抄、引用存在、危害化學品有寫到」，不能保證整段流程在科學上完全正確；流程正確性靠 LLM 審稿，仍需人工確認。
