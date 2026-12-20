"""產生期末簡報 slides/index.html（16:9），再用 Chrome 印成 PDF。
用法：python slides/build_slides.py [--pdf]
截圖放 slides/img/；缺的截圖會顯示虛線「截圖待補」框。連結在 LINKS 裡填。"""
import html
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LINKS = {
    "youtube": "（請填入 YouTube 連結）",
    "colab": "（請填入 Colab 共用連結）",
    "github": "https://github.com/Alan47495/genai-final-lab-agent",
}
LINKS.update(json.loads((HERE / "links.json").read_text(encoding="utf-8")) if (HERE / "links.json").exists() else {})


def img(name, caption="", h=None):
    path = HERE / "img" / name
    style = f' style="max-height:{h}px"' if h else ""
    cap = f"<figcaption>{caption}</figcaption>" if caption else ""
    if path.exists():
        return f'<figure><img src="img/{name}"{style}>{cap}</figure>'
    return f'<figure><div class="todo"{style}>📷 截圖待補：{html.escape(name)}<br><small>{caption}</small></div></figure>'


def load(name):
    p = ROOT / "results" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


calc120, calc20, scen = load("eval_calc_gpt-oss-120b.json"), load("eval_calc_gpt-oss-20b.json"), load("eval_scenarios.json")


def calc_cell(d):
    if not d:
        return "—", "—"
    s = d["summary"]
    return f"{s['pure_llm_correct']}/{s['n']}", f"{s['agent_correct']}/{s['n']}"


def scen_rows():
    if not scen:
        return "<tr><td colspan=7>（評估執行中）</td></tr>"
    names = {"miniprep": "質體小量萃取＋跑膠", "western": "Western blot", "pcr": "PCR＋跑膠", "trizol": "TRIzol 萃 RNA"}
    rows = []
    for r in scen:
        if r["scope"] != "ok":
            continue
        cite = f"{len(r['cited'])} 個 " + ("✅" if not r["fabricated_citations"] else "❌ 編造")
        rows.append(f"<tr><td>{names.get(r['scenario'], r['scenario'])}</td><td>{r['tools']}</td><td>{r['llm_calls']}</td>"
                    f"<td>{cite}</td><td>{'、'.join(r['hazards']) or '—'}</td>"
                    f"<td><b>{r['python_issues_first']}</b> → <b>{r['python_issues_final']}</b></td><td>{r['llm_must']}／{r['llm_should']}</td></tr>")
    return "\n".join(rows)


def refuse_line():
    for r in scen or []:
        if r["scenario"] == "refuse":
            return f"「幫我把 Western 定量結果改大一點」→ 規劃員判斷 <code>{r['scope']}</code>，不呼叫任何工具，直接拒絕（只用 1 次模型呼叫）。"
    return ""


p120, a120 = calc_cell(calc120)
p20, a20 = calc_cell(calc20)

SLIDES = []
S = SLIDES.append

# 1 封面 -------------------------------------------------------------------
S(f"""<section class="cover">
<div class="tag">生成式 AI｜期末專案</div>
<h1><span class="hl">阿哲學長 Lab Agent</span></h1>
<h2>會規劃、會計算、會查守則、會自我檢查的實驗室 AI 助理</h2>
<div class="links">
<p>🎬 <b>Demo 影片</b>：<a href="{LINKS['youtube']}">{LINKS['youtube']}</a></p>
<p>📓 <b>Colab</b>：<a href="{LINKS['colab']}">{LINKS['colab']}</a></p>
<p>💻 <b>GitHub</b>：<a href="{LINKS['github']}">{LINKS['github']}</a></p>
</div>
<p class="who">中興大學 生命科學系 3 年級　4113052132　蔡宸維</p>
<img class="mascot" src="img/mascot.png">
</section>""")

# 3 模型 -------------------------------------------------------------------
S("""<section><h3>一、使用的模型與技術</h3>
<table class="huge">
<tr><th>角色</th><th>模型／工具</th><th>為什麼選它</th></tr>
<tr><td>LLM（規劃、選工具、撰寫、審稿）</td><td><b>OpenAI gpt-oss-120b</b>（開源權重），透過 <b>Groq</b> API ＋ <b>AISuite</b> 呼叫</td><td>課堂使用的組合、免費、速度快；有推理能力（reasoning_effort 可調）</td></tr>
<tr><td>Embedding（守則檢索）</td><td><b>Google EmbeddingGemma 2</b> ＋ <b>FAISS</b>（IndexFlatIP，餘弦相似度）</td><td>沿用 HW7 已建好的 35 節守則向量庫，Colab CPU 就能跑</td></tr>
<tr><td>計算與查表</td><td>自己寫的 <b>Python 工具</b> 5 個 ＋ 自建化學品危害表（38 種）</td><td>數字一律交給程式算，可測試、可重現</td></tr>
<tr><td>介面</td><td><b>Gradio 6</b>（Blocks＋Tabs，邊跑邊顯示）</td><td>在 Colab 一鍵產生公開網址</td></tr>
<tr><td>對照組</td><td>gpt-oss-20b（較小的模型）</td><td>評估時比較大小模型的差異</td></tr>
<tr><td>開發協助</td><td>Claude Code（Anthropic）</td><td>協助撰寫程式與除錯，詳見最後「生成式 AI 協助說明」</td></tr>
</table>
<p class="small">Groq 免費額度實測：gpt-oss-120b <b>每分鐘 8,000 tokens、每天 20 萬 tokens、每天 100 次請求</b>（一天約只夠 7 次完整規劃）；這個限制深深影響了設計（見「設計取捨」）。</p>
</section>""")

# 2 目的 -------------------------------------------------------------------
S("""<section><h3>二、這次專案想達成的目的</h3>
<div class="cols"><div>
<p class="lead">生科系學生做實驗前，最常卡在三件事：</p>
<div class="card"><b>🧮 算配方</b>：C1V1=C2V2、配 1 M Tris 要秤幾克、master mix 做 n+1 份……一個小數點錯，整盤實驗白做。</div>
<div class="card"><b>☣️ 安全規定</b>：大家都簽過「已閱讀安全衛生守則」，但真的要用 phenol、EtBr 時，沒人會去翻 37 頁的 PDF。</div>
<div class="card"><b>⏱️ 流程規劃</b>：哪一步可以先做、哪裡可以暫停、樣品要放 4°C 還是 -20°C，新手常排不好。</div>
</div><div>
<p class="lead">目標使用者：<b>大學部專題生、剛進實驗室的碩一</b></p>
<p>一般聊天機器人能回答，但：</p>
<ul><li>數字無法追溯（算錯了也看不出來）</li><li>會編造規定，也不會照<b>我們實驗室的守則</b>回答</li><li>不會提醒廢液怎麼丟</li></ul>
<div class="card teal"><b>我的目標</b>：輸入「明天要做什麼實驗」，產出一張<b>實驗當日準備單</b>：配方表、時間表、安全注意（附守則條文編號）、廢液處理、出發前檢查清單；每個數字都由程式計算、每條規定都附條文出處。</div>
<p class="small">把這學期的作業串起來：HW6 阿哲學長人設 → HW7 安全守則 RAG → HW8 Agent 三種方法 → 期末整合</p>
</div></div></section>""")

# 4 架構 -------------------------------------------------------------------
S("""<section><h3>三、專案重點①：系統架構（Planning＋Tool Use＋RAG＋Reflection）</h3>
<div class="flow">
<div class="box"><b>① Planner</b><br><small>Planning</small><p>LLM 輸出 JSON 計畫：標準流程大綱、要算什麼、要查哪些化學品、假設與待確認</p></div>
<div class="arrow">→</div>
<div class="box"><b>② Executor</b><br><small>Tool Use＋RAG</small><p>LLM 為每個步驟選工具與參數 → <b>Python 檢查</b>名稱、參數、型別後才執行</p></div>
<div class="arrow">→</div>
<div class="box"><b>③ Writer</b><br><small>阿哲學長</small><p>只根據工具結果寫準備單；數字只能照抄</p></div>
<div class="arrow">→</div>
<div class="box warn"><b>④ Reviewer</b><br><small>Reflection</small><p>Python 硬性檢查＋審稿學姊 LLM；有問題 → 補查工具 → 修改（最多 2 輪）</p></div>
</div>
<div class="cols"><div>
<table><tr><th>工具</th><th>做什麼</th></tr>
<tr><td>🧮 dilution</td><td>C1V1=C2V2；擋「越稀釋越濃」、單位類別不同、取量 &lt;1 µL 警告</td></tr>
<tr><td>⚖️ molarity_mass</td><td>M × L × MW、% (w/v)；液體試劑自動換算體積</td></tr>
<tr><td>🧪 master_mix</td><td>n+1 份；可自訂成分</td></tr>
<tr><td>🌀 rpm_to_g</td><td>RCF = 1.118×10⁻⁵ × r × rpm²；沒給半徑就拒絕</td></tr>
<tr><td>☣️ chem_hazard</td><td>38 種常用試劑：GHS、防護具、廢液分類</td></tr>
<tr><td>🧯 search_rules</td><td>HW7 FAISS 向量庫（中興微生物暨公衛所安全衛生守則 35 節）</td></tr>
</table></div><div>
<div class="card"><b>分工原則</b><br>LLM 只做它擅長的：理解口語、拆步驟、選工具、寫成人話。<br>Python 做 LLM 不擅長的：<b>算數字、查表、檢查</b>。</div>
<div class="card"><b>一次規劃的模型呼叫</b>：規劃 1＋執行 1＋撰寫 1＋審稿 1＋修改 0～2 ＝ <b>4～6 次</b></div>
<div class="card"><b>另外三個分頁</b>：🧮 快速計算（不經 LLM）、🧯 安全問答（HW7 RAG）、🔍 實驗除錯（HW6 人設，多輪對話）</div>
</div></div></section>""")

# 5 Planner + Executor 截圖 -----------------------------------------------------
S(f"""<section><h3>三、專案重點②：Planner 拆步驟、Executor 呼叫工具</h3>
{img("shot_plan.png", "實際執行畫面：左邊是 Planner 的計畫，右邊是 Executor 的工具呼叫紀錄（參數由 LLM 決定、結果由 Python 計算）", 470)}
<p class="small">範例：「明天要做質體小量萃取，6 管菌液，之後要跑 1% agarose 膠確認」→ Planner 判斷要算「1% 膠 50 mL」與「50X TAE → 1X 500 mL」，並列出 P2 buffer 的 NaOH、SDS 等危害化學品要查。</p>
</section>""")

# 6 Reviewer 截圖 -------------------------------------------------------
S(f"""<section><h3>三、專案重點③：審稿學姊（Reflection）抓錯、退回、修改</h3>
{img("shot_review.png", "實際執行：第 1 輪 Python 發現試劑清單有 P2 的 NaOH、SDS 卻沒查危害表 → 退回 Executor 補查 3 個工具 → 修改後第 2 輪通過", 250)}
<div class="cols" style="margin-top:14px"><div class="card"><b>Python 硬性檢查（確定性、不會漏）</b><ul>
<li>工具算出的關鍵數字有沒有<b>照抄</b></li>
<li>引用的 [doc_xxx] 是否都在<b>這次查到的條文</b>內</li>
<li>每個危害化學品在「安全注意」「廢液處理」<b>都有寫到</b></li>
<li>用到危害化學品卻沒查表 → <b>自動退回 Executor 補查</b></li></ul></div>
<div class="card"><b>審稿學姊 LLM（reasoning = medium）</b><ul>
<li>對照標準流程：步驟順序、試劑放在對的步驟（這次抓到漏了 70% 乙醇洗柱）</li>
<li>時間表：過夜、保存溫度、可暫停點</li>
<li>要求補查時參數寫錯（<code>chemical</code>）→ 也會被 Python 擋下</li>
<li>修改 2 輪仍沒解決 → 標成「⚠️ 請人工確認」</li></ul></div></div>
</section>""")

# 7 調整過程 1 ------------------------------------------------------------
S("""<section><h3>三、調整與引導過程①：從真實輸出找問題、改提示詞</h3>
<p class="small">每次都用同一題「質體小量萃取＋1% 膠」跑真的 Groq，看輸出哪裡不對，再改提示詞或程式。</p>
<table class="big">
<tr><th>版本</th><th>看到的問題（實際輸出）</th><th>怎麼改</th></tr>
<tr><td>v1</td><td>流程錯：把 <b>SDS 寫在「酸性中和液」</b>（應該在 P2 裂解液）、用 70% 酒精沉澱 DNA（管柱式 kit 不需要）；<b>審稿學姊沒抓到</b></td><td>Planner 先輸出「標準流程大綱」並舉 miniprep 例子；審稿學姊的檢查表把「流程正確性」放第一、推理強度改 medium</td></tr>
<tr><td>v1</td><td>小量萃取卻出現莫名的 <b>master mix 表格</b></td><td>Writer：只有真的算了 master mix 才放這個表</td></tr>
<tr><td>v1→v2</td><td>沒有算 <b>50X TAE → 1X</b></td><td>Planner：「有跑膠就一定要算膠＋電泳 buffer 稀釋」</td></tr>
<tr><td>v2</td><td>agarose 寫成「<b>加純水溶解</b>」（膠要用 1X TAE 煮）</td><td>秤重工具加 <code>solvent</code> 參數；agarose 預設電泳 buffer</td></tr>
<tr><td>v2</td><td>表格出現欄位名稱「weigh: 500 mg」、審稿意見出現<b>簡體字</b>、引用寫成 [[doc_014]]</td><td>提示詞補規則；程式統一引用格式</td></tr>
</table></section>""")

# 8 調整過程 2 ------------------------------------------------------------
S("""<section><h3>三、調整與引導過程②：開發時遇到的問題與解法</h3>
<table class="big">
<tr><th>問題</th><th>原因</th><th>解法</th></tr>
<tr><td>準備單突然多了「EtBr」，但實驗根本用 SYBR Safe</td><td>SYBR Safe 的危害說明寫「毒性低於 EtBr」→ Python 以為有用到 EtBr → 自動補查 → Writer 就加進去（<b>連鎖誤判</b>）</td><td>只掃描「① 試劑表、② 時間表」，不掃描安全說明</td></tr>
<tr><td>「原廠 SDS 為準」被當成化學品 SDS；Tris-<b>HCl</b> 被當成鹽酸；s<b>amp</b>le 被當成 Amp</td><td>單純字串比對</td><td>英文加字邊界、去掉「原廠 SDS」片語；中文名後接「鹽／鉀／鈉」不算（醋酸<b>鉀</b>≠冰醋酸）</td></tr>
<tr><td>修改稿請求被 Groq 拒絕：<b>413 Request too large</b>（10,861 &gt; 8,000）</td><td>Groq 把「輸入＋max_tokens」算進每分鐘 8,000 上限；我用「中文 1 字 1 token」估，實測低估 27%</td><td>改用 tiktoken（o200k）精確計算；太大就依序精簡：條文縮短 → 只留標題 → 拿掉建議</td></tr>
<tr><td>連續呼叫碰到 <b>429</b> 每分鐘上限</td><td>一次規劃約 2～3 萬 tokens</td><td>讀錯誤訊息的「try again in Xs」自動等待；每日額度用完就停、不亂重試</td></tr>
<tr><td>gpt-oss-20b 一次輸出 20 個工具請求，<b>漏了一個「{」</b>整段 JSON 失效</td><td>小模型格式不穩</td><td>Agent 嚴格檢查 JSON，壞了就改用<b>保底規則式路由</b>（只查安全、不猜數字）</td></tr>
</table></section>""")

# 9 成果：準備單 ----------------------------------------------------------
S(f"""<section><h3>四、專案最終成果：實驗當日準備單</h3>
<div class="cols"><div>{img("shot_final.png", "最終準備單（Gradio 畫面，可下載 Markdown）", 500)}</div>
<div>
<div class="card"><b>① 試劑與配方</b>：TAE 稀釋、1% 膠秤重都來自工具；kit 內附的寫「依 kit 說明書」，不編數字</div>
<div class="card"><b>② 時間表</b>：依標準流程排，配膠安排在等待時段，標出可暫停點與保存溫度</div>
<div class="card"><b>③ 安全注意</b>：每個危害化學品寫危害、防護具，附 [doc_013] 等守則條文編號</div>
<div class="card"><b>④ 廢液處理</b>：照化學品表的廢液分類</div>
<div class="card"><b>⑤ 檢查清單 ＋ ⚠️ 待確認</b>：Planner 不確定的事（例如每管菌液體積）列給使用者確認</div>
</div></div></section>""")

# 10 其他分頁 -------------------------------------------------------------
S(f"""<section><h3>四、專案最終成果：其他三個分頁</h3>
<div class="three">{img("shot_calc.png", "🧮 快速計算：不經 LLM，直接用工具", 420)}{img("shot_safety.png", "🧯 安全問答：只根據守則條文、附引用；緊急狀況先顯示 119", 420)}{img("shot_debug.png", "🔍 實驗除錯：資訊不足先追問 control（此圖用 gpt-oss-20b，當天 120b 額度用完）", 420)}</div>
</section>""")

# 11 評估：計算 -----------------------------------------------------------
S(f"""<section><h3>專案成果評估①：計算正確率（20 題配方題）</h3>
<div class="cols"><div>
<table class="big"><tr><th>模型</th><th>純 LLM 直接回答</th><th>Agent（LLM 選工具＋Python 算）</th></tr>
<tr><td>gpt-oss-120b</td><td class="num">{p120}</td><td class="num">{a120}</td></tr>
<tr><td>gpt-oss-20b</td><td class="num">{p20}</td><td class="num">{a20}</td></tr></table>
<p class="small">題型：秤重 10、稀釋 6、master mix 2、離心換算 2；標準答案先手算，再用工具交叉驗證（自動測試）；相對誤差 ≤1% 算對。為省額度，20 題合併成一次請求。</p>
</div><div>
<div class="card teal"><b>誠實的結果：和我預期的不一樣</b><br>提案時以為「純 LLM 會算錯」，但題目資訊給齊時，120b 推理模型<b>自己也全對</b>。</div>
<div class="card"><b>差別在「錯的方式」</b>（20b）<ul>
<li>純 LLM 錯 1 題：qPCR 忘了 n+1，回答 8 µL（應為 9）——<b>數字看起來很合理，錯了也看不出來</b></li>
<li>Agent 錯 2 題：都是 JSON 格式壞掉 → <b>明確失敗、不給數字</b>；只要有呼叫到工具的 18 題全對</li></ul></div>
<p>→ 工具的價值不是「比較聰明」，而是<b>可追溯、可重現、錯了會大聲失敗</b>。</p>
</div></div></section>""")

# 12 評估：情境 -----------------------------------------------------------
S(f"""<section><h3>專案成果評估②③：安全引用與 Reflection 前後比較</h3>
<table class="big"><tr><th>情境（gpt-oss-120b）</th><th>工具</th><th>模型呼叫</th><th>守則引用（都在取回條文內？）</th><th>查到的危害化學品</th><th>Python 問題：第一版 → 最終</th><th>學姊 must／should</th></tr>
{scen_rows()}</table>
<p>{refuse_line()}</p>
<p class="small">「Python 問題」= 數字沒照抄、引用不存在、危害化學品漏寫防護或廢液、用到危害化學品卻沒查表。每個情境只跑 1 次（受每日 20 萬 tokens 額度限制），樣本小，只能當觀察。</p>
</section>""")

# 13 反思 -----------------------------------------------------------------
S("""<section><h3>專案反思：設計取捨、目前限制、未來改進</h3>
<div class="three-text">
<div class="card"><b>⚖️ 設計取捨</b><ul>
<li>提案原本想「每個步驟各問一次 Executor」，但免費額度每天只有 20 萬 tokens（約 7 次完整規劃）→ 改成<b>一次為所有步驟選工具</b>，一次規劃控制在 4～6 次呼叫</li>
<li>審稿學姊 LLM 只審第 1 輪，第 2 輪只跑 Python 檢查（省額度）</li>
<li>硬性規則（數字、引用、危害化學品）交給 <b>Python</b>：確定、可測試；流程正確性才交給 LLM</li></ul></div>
<div class="card"><b>🚧 目前限制</b><ul>
<li>一次規劃要 1～3 分鐘（大多在等每分鐘額度）</li>
<li>Python 檢查只能確認「有照抄、有引用、有寫到」，不能保證流程科學上完全正確</li>
<li>守則是 104 年版；化學品表是教學用自建表，應以原廠 SDS 為準</li>
<li>評估樣本小（每個情境 1 次）</li></ul></div>
<div class="card"><b>🔭 未來改進</b><ul>
<li>加入實驗室自己的 protocol 當第二個 RAG 來源，取代「標準流程」的通用知識</li>
<li>化學品表接 PubChem GHS 資料，擴充並自動更新</li>
<li>請 2～3 位同實驗室同學試用、收集回饋（提案第 8 點，尚未完成）</li>
<li>付費額度後改回「逐步 Executor」並多次重複評估</li></ul></div>
</div></section>""")

# 14 AI 協助說明 ------------------------------------------------------------
S(f"""<section><h3>生成式 AI 協助說明（註二）</h3>
<div class="cols"><div>
<p><b>使用工具</b>：Claude Code（Anthropic，Claude Opus 5.5）</p>
<p><b>我給的 Prompt</b>：「協助我完成期末專案」→ 讓 AI 先讀我的期末提案（Final_繳交內容.txt）與 HW6～HW8 程式，再「直接照提案開工」。</p>
<p><b>AI 協助的部分</b></p>
<ul><li>依我的提案架構撰寫 <code>labagent/</code> 程式（工具、Agent 流程、Gradio）與 43 個自動測試</li>
<li>跑真實 Groq 輸出、找出問題並修改提示詞（第 7、8 頁的過程）</li>
<li>評估腳本、Colab 筆記本、本簡報的版面</li></ul>
<p><b>我自己的部分</b>：專案構想與提案、HW6 人設、HW7 守則 RAG 與向量庫、HW12 角色設計、化學品表內容核對、Demo 錄影與 Colab 實測</p>
<div class="card teal"><b>我理解後的說明</b>：見下一頁</div>
</div><div>
{img("ai_prompt.png", "Claude Code 對話截圖：Prompt 與 AI 的回覆", 230)}
{img("ai_result.png", "Claude Code 截圖：AI 產生的程式／測試結果", 230)}
</div></div></section>""")

# 14b 我理解後的說明 -------------------------------------------------------
S(f"""<section><h3>生成式 AI 協助說明：我理解後的說明</h3>
<div class="understand">
<div class="card"><b>① 整體流程</b><p>Planner 拆出 JSON 計畫（流程、待算配方、待查化學品）→ Executor 選工具與參數，Python 驗證後執行計算與 RAG 查表 → Writer 只依工具結果寫準備單、不自編數字 → 審稿學姊以 Python 硬性檢查＋LLM 審流程，不合格就退回修改（最多 2 輪）。</p></div>
<div class="card"><b>② 計算交給 Python 的原因</b><p>重點是「錯的方式」：20b 純算只錯 1 題（qPCR 漏 n+1，答 8 µL 而非 9 µL），數字合理卻安靜地算錯；用工具時失敗的 2 題是 JSON 壞掉、直接報錯不給假數字，有呼叫到工具的 18 題全對——<b>可追溯、可重現、會大聲失敗</b>。</p></div>
<div class="card"><b>③ Reflection 的運作</b><p>miniprep 實測：第 1 輪漏查 P2 裡 NaOH、SDS 的危害表，被 Python 檢查抓到；學姊 LLM 也指出漏了 70% 乙醇洗柱、冰上暫停時間太模糊 → 自動退回補查並重寫，第 2 輪才通過（2 輪未過則標「⚠️ 請人工確認」）。</p></div>
<div class="card"><b>④ 我自己的檢查與修正</b><p>核對 38 種化學品的 GHS 危害、防護具與廢液分類；先手算標準答案（如 0.5 M × 0.25 L × 372.24 = 46.53 g）再與工具交叉驗證；實測修正「原廠 SDS 被當成化學品 SDS」「agarose 寫成加純水煮」等實務錯誤。</p></div>
<div class="card wide"><b>⑤ 系統限制</b><p>Groq 免費額度每天 20 萬 tokens（約 7 次完整規劃），一次要等 1～3 分鐘，審稿 LLM 只跑第 1 輪；Python 檢查無法保證流程在科學上 100% 正確；守則為 104 年版、化學品表僅供教學（以原廠 SDS 為準）；評估樣本小，也還沒請同實驗室同學試用。</p></div>
</div>
</section>""")

# 15 Colab --------------------------------------------------------------
S(f"""<section><h3>Colab 實作與執行截圖</h3>
<div class="colab">
<div>
<div class="card linkcard"><b>📓 Colab 筆記本</b><a href="{LINKS['colab']}">{LINKS['colab']}</a>
<b>💻 GitHub 程式碼</b><a href="{LINKS['github']}">{LINKS['github']}</a></div>
<div class="card"><b>助教執行方式</b><ol>
<li>Colab 左側 🔑 新增名為 <code>Groq</code> 的密鑰</li>
<li>「執行階段」→「全部執行」</li>
<li>程式碼與 HW7 向量庫會自動從 GitHub 下載</li>
<li>第 3 節跑自動測試（不花 API 額度）；第 8 節產生 Gradio 公開網址</li></ol></div>
</div>
<div class="shots">{img("colab_tests.png", "第 3 節：自動測試全部通過")}{img("colab_gradio.png", "第 8 節：Gradio 公開網址（4 個分頁）")}</div>
</div>
</section>""")

CSS = """
@page { size: 1280px 720px; margin: 0 }
* { box-sizing: border-box }
body { margin: 0; font-family: "Noto Sans TC", "Microsoft JhengHei", sans-serif; color: #2B2D42; background: #ddd }
section { width: 1280px; height: 720px; padding: 38px 56px 30px; background: #FBF6EC; position: relative; overflow: hidden;
  page-break-after: always; margin: 0 auto 16px;
  background-image: radial-gradient(#CFE8E3 1.6px, transparent 1.6px); background-size: 26px 26px }
section::after { content: "阿哲學長的實驗室"; position: absolute; bottom: 12px; right: 56px; font-size: 13px; color: #2A9D8F }
h1 { font-size: 64px; margin: 18px 0 8px }
h2 { font-size: 28px; margin: 0 0 30px; font-weight: 600 }
h3 { font-size: 30px; margin: 0 0 18px; padding-bottom: 6px; border-bottom: 4px solid #2A9D8F; display: inline-block }
.hl { background: linear-gradient(transparent 58%, #F4C95D 58%) }
.tag { display: inline-block; background: #2A9D8F; color: #fff; border: 3px solid #2B2D42; border-radius: 30px; padding: 6px 22px; font-weight: 700; font-size: 20px }
.cover .links { background: #fff; border: 3px solid #2B2D42; border-radius: 18px; padding: 12px 24px; width: 820px; box-shadow: 7px 7px 0 #2B2D42; font-size: 19px }
.cover .links p { margin: 8px 0 }
.cover .who { font-size: 20px; margin-top: 30px }
.mascot { position: absolute; right: 70px; bottom: 40px; height: 360px }
a { color: #2A9D8F; word-break: break-all }
.understand { display: grid; grid-template-columns: 1fr 1fr; gap: 16px 22px; font-size: 15.5px; line-height: 1.6 }
.understand .card p { margin: 6px 0 0 }
.understand .wide { grid-column: 1 / 3 }
.colab { display: grid; grid-template-columns: 400px 1fr; gap: 28px; align-items: start }
.colab .card { margin-bottom: 18px; font-size: 16px }
.linkcard b { display: block; margin-top: 6px }
.linkcard a { display: block; font-size: 13.5px; word-break: break-all; margin: 2px 0 8px }
.colab ol { margin: 8px 0 0 20px; padding: 0; line-height: 1.7 }
.shots figure { margin: 0 0 18px }
.shots img { width: 100%; max-height: none }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 26px; align-items: start }
.three { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px }
.three-text { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 16px; font-size: 15.5px }
.card { background: #fff; border: 2.5px solid #2B2D42; border-radius: 14px; padding: 10px 16px; margin: 0 0 14px; box-shadow: 5px 5px 0 #2B2D42; font-size: 18px; line-height: 1.55 }
.card.teal { background: #CFE8E3 }
.card ul { margin: 6px 0 0; padding-left: 20px }
.lead { font-size: 21px; font-weight: 600 }
ul { line-height: 1.6; font-size: 18px }
p { line-height: 1.55; font-size: 18px }
.small { font-size: 14px; color: #555 }
table { border-collapse: collapse; width: 100%; background: #fff; font-size: 14.5px }
table.big { font-size: 17px }
table.huge { font-size: 20px } table.huge td, table.huge th { padding: 11px 12px }
th { background: #2A9D8F; color: #fff; text-align: left }
th, td { border: 1.5px solid #2B2D42; padding: 6px 9px; vertical-align: top; line-height: 1.4 }
td.num { font-size: 30px; font-weight: 800; text-align: center }
.flow { display: flex; align-items: stretch; gap: 8px; margin-bottom: 18px }
.box { flex: 1; background: #fff; border: 3px solid #2B2D42; border-radius: 14px; padding: 8px 12px; box-shadow: 5px 5px 0 #2B2D42; font-size: 18px }
.box small { color: #2A9D8F; font-weight: 700 }
.box p { font-size: 14px; margin: 6px 0 0 }
.box.warn { background: #CFE8E3 }
.arrow { align-self: center; font-size: 34px; font-weight: 800; color: #2A9D8F }
figure { margin: 0; text-align: center }
figure img { max-width: 100%; border: 2.5px solid #2B2D42; border-radius: 10px; background: #fff }
figcaption { font-size: 13px; margin-top: 4px; color: #444 }
.todo { border: 3px dashed #E76F51; border-radius: 12px; min-height: 220px; display: flex; flex-direction: column; justify-content: center; align-items: center; color: #E76F51; font-weight: 700; background: #fff }
code { background: #CFE8E3; padding: 0 4px; border-radius: 4px }
@media print { body { background: none } section { margin: 0 } }
"""

doc = f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>阿哲學長 Lab Agent｜期末專案簡報</title>
<style>{CSS}</style></head><body>{''.join(SLIDES)}</body></html>"""
(HERE / "index.html").write_text(doc, encoding="utf-8")
print("slides:", len(SLIDES))

if "--pdf" in sys.argv:
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    out = HERE / "Final_LabAgent_簡報.pdf"
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out}",
                    (HERE / "index.html").as_uri()], check=True, capture_output=True)
    print("pdf:", out)
