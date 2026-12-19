"""Gradio 介面：4 個分頁。介面只呼叫 agent.py / tools.py 的函式，沒有另一套藏起來的邏輯。"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import gradio as gr

from . import agent as A
from .llm import USAGE
from .tools import CHEMICALS, TOOL_SPECS, chem_hazard, dilution, master_mix, molarity_mass, rpm_to_g

LABELS = {**{k: v["label"] for k, v in TOOL_SPECS.items()}, "search_rules": "🧯 查安全守則（RAG）"}
KIND_ICON = {"list": "📝", "calculate": "🧮", "safety": "☣️", "schedule": "⏱️", "write": "📋"}

PLAN_EXAMPLES = [
    "明天要做質體小量萃取，6 管菌液，之後要跑 1% agarose 膠確認",
    "明天要做 Western blot，8 個樣品，12% SDS-PAGE 膠，轉漬到 PVDF",
    "明天要跑 PCR，10 個樣品加 positive 和 negative control，每管 25 µL，再用 1.5% 膠跑 5 µL 確認",
    "明天要用 TRIzol 萃取 4 個組織樣品的 RNA，之後用 DEPC 水回溶",
    "幫我把 Western 定量結果改大一點，老師要看",
]
SAFETY_EXAMPLES = ["EtBr 濺到手怎麼辦？", "放化學藥品的冰箱可以冰便當嗎？", "氯仿的廢液可以跟酒精倒在一起嗎？",
                   "晚上可以一個人留在實驗室做實驗嗎？"]
DEBUG_EXAMPLES = ["學長，我昨天做轉形，今天盤子上一顆菌都沒有 😭", "PCR 跑出來只有 primer dimer，沒有目標 band",
                  "Western 背景好黑，什麼都看不到"]


# ====================================================================== 📋 實驗規劃：把 trace 變成畫面

def plan_md(trace):
    p = trace.get("plan")
    if not p:
        return "_（還沒有計畫）_"
    if p.get("scope") != "ok":
        return f"**規劃員判斷：`{p['scope']}`** — {p.get('scope_reason', '')}"
    lines = [f"### {p.get('experiment', '')}", p.get("summary", ""), ""]
    for s in p["steps"]:
        tool = "（交給 Executor 呼叫工具）" if s.get("needs_tools") else ""
        lines.append(f"{s['id']}. {KIND_ICON.get(s['kind'], '•')} **{s['title']}** {tool}")
    if p.get("protocol"):
        lines += ["", "<details><summary>標準流程大綱</summary>", ""] + [f"- {x}" for x in p["protocol"]] + ["", "</details>"]
    if p.get("assumptions"):
        lines += ["", "**假設：** " + "；".join(p["assumptions"])]
    return "\n".join(lines)


def _short(rec):
    r = rec["result"]
    if not r.get("ok"):
        return "❌ " + r.get("error", "失敗")
    t = rec["tool"]
    if t == "search_rules":
        return "取回 " + "、".join(f"{h['doc_id']} {h['title'][:14]}" for h in r["hits"])
    if t == "chem_hazard":
        return f"{'⚠️ 危害' if r['hazardous'] else '低危害'}｜{' '.join(g.split()[0] for g in r['ghs']) or '—'}｜廢液：{r['waste'][:24]}"
    return r.get("summary", "完成")


def calls_rows(trace):
    rows = []
    for i, c in enumerate(trace.get("calls", []), 1):
        where = f"步驟 {c['step']}" if c.get("step") else c.get("source", "")
        rows.append([i, where, LABELS.get(c["tool"], str(c["tool"])),
                     json.dumps(c["arguments"], ensure_ascii=False) if c["arguments"] is not None else "", _short(c)])
    return rows


def review_md(trace):
    if not trace.get("reviews"):
        return "_（還沒審稿）_"
    out = []
    for r in trace["reviews"]:
        out.append(f"### 👩‍🔬 審稿學姊・第 {r['round']} 輪：{'✅ 通過' if r['passed'] else '↩️ 退回修改'}")
        if r["python"]["must"]:
            out.append("**Python 硬性檢查（數字／引用／危害化學品）**")
            out += [f"- ❗ {m}" for m in r["python"]["must"]]
        else:
            out.append("- ✅ Python 檢查：工具數字都有照抄、引用都在取回的條文內、危害化學品都寫了防護與廢液")
        if r.get("llm"):
            issues = r["llm"].get("issues", [])
            out.append("**LLM 審稿意見**" + ("" if issues else "：沒有問題"))
            out += [f"- {'❗' if i.get('severity') == 'must' else '💡'} {i.get('detail', '')}" for i in issues]
        if r.get("new_calls"):
            out.append(f"- 🔁 退回 Executor 補查 {r['new_calls']} 個工具")
    if trace.get("remaining_issues"):
        out.append("### ⚠️ 修改 2 輪後仍未解決（請人工確認）")
        out += [f"- {m}" for m in trace["remaining_issues"]]
    return "\n".join(out)


def save_md(trace):
    if not trace.get("final"):
        return None
    path = Path(tempfile.gettempdir()) / f"實驗準備單_{time.strftime('%Y%m%d_%H%M%S')}.md"
    path.write_text(trace["final"], encoding="utf-8")
    return str(path)


STAGE_TEXT = {"plan": "① 規劃完成 → ② Executor 選工具中…", "execute": "② 工具執行完成 → ③ 撰寫準備單中…",
              "draft": "③ 草稿完成 → ④ 審稿學姊檢查中…", "review": "④ 審稿完成", "revise": "④ 依審稿意見修改完成，再審一次…",
              "done": "", "error": ""}


def make_plan_fn(rules, llm=None):
    def run(request):
        t0 = time.time()
        calls0 = USAGE["calls"]
        empty = ("", "_（還沒有計畫）_", [], "_（還沒審稿）_", "", "", None, {})
        yield ("⏳ ① 規劃員拆解任務中…（一次規劃約 4～6 次模型呼叫；Groq 免費額度每分鐘 8000 tokens，碰到上限會自動等待，約 1～3 分鐘）",
               *empty[1:])
        trace = None
        for stage, trace in A.run_agent(request, llm=llm, rules=rules):
            status = STAGE_TEXT.get(stage) or trace["status"]
            status = f"{'✅' if stage == 'done' else '⛔' if stage == 'error' else '⏳'} {status}　（{time.time() - t0:.0f} 秒）"
            first = trace["drafts"][0] if trace["drafts"] else ""
            yield (status, plan_md(trace), calls_rows(trace), review_md(trace),
                   trace["final"] or (trace["drafts"][-1] if trace["drafts"] else ""),
                   first if len(trace["drafts"]) > 1 else "_（只有一版：第一輪審稿就通過，或還沒產生）_",
                   save_md(trace) if stage in ("done", "error") else None,
                   _trace_json(trace, USAGE["calls"] - calls0))
    return run


def _trace_json(trace, calls):
    t = {k: v for k, v in trace.items() if k not in ("final",)}
    t["calls"] = [A.compact_result(c) | {"step": c["step"], "source": c["source"]} for c in trace["calls"]]
    t["api_calls_this_run"] = calls
    return t


# ====================================================================== 🧮 快速計算（不經過 LLM）

def _fmt_tool(r):
    if not r.get("ok"):
        return "❌ " + r["error"]
    lines = [f"### ✅ {r.get('summary', '')}"]
    if r.get("formula_used"):
        lines.append(f"算式：`{r['formula_used']}`")
    if r.get("steps"):
        lines += [f"{i}. {s}" for i, s in enumerate(r["steps"], 1)]
    if r.get("recipe"):
        lines += ["", "| 成分 | 每管 (µL) | 總量 (µL) |", "|---|---|---|"]
        lines += [f"| {x['component']} | {x['per_reaction_ul']} | {x['total_ul']} |" for x in r["recipe"]]
        lines.append(f"\n共配 {r['prepare_for']}；每管分裝 {r['aliquot_per_tube_ul']} µL，再加 {r['template_per_tube_ul']} µL template。")
    for key in ("liquid_note", "note", "assumptions"):
        if r.get(key):
            lines.append(f"> {r[key]}")
    for w in r.get("warnings", []):
        lines.append(f"> ⚠️ {w}")
    return "\n".join(lines)


def hazard_md(name):
    r = chem_hazard(name)
    if not r["ok"]:
        return "❌ " + r["error"]
    return (f"### {'⚠️' if r['hazardous'] else 'ℹ️'} {r['chemical']}（{r['name_zh']}）\n"
            f"- **GHS**：{'、'.join(r['ghs'])}\n- **危害**：{r['hazard']}\n- **防護具**：{r['ppe']}\n"
            f"- **操作注意**：{r['handling']}\n- **廢液**：{r['waste']}\n\n> {r['source_note']}")


def _num(x):
    return float(x) if x is not None else None


# ====================================================================== 🧯 安全問答

def make_safety_fn(rules, llm=None):
    def run(question):
        if not question or not question.strip():
            return "請先輸入問題。", [], ""
        banner = ("🚨 **偵測到可能的緊急狀況**：先確保自己安全、立刻通知實驗室負責人或身旁的人；"
                  "有人受傷、失去意識或火勢無法控制，請直接撥 **119**。\n\n---\n\n") if A.is_emergency(question) else ""
        try:
            answer, hits, note = A.safety_answer(question.strip(), rules, llm)
        except RuntimeError as exc:
            return banner + f"⛔ {exc}", [], ""
        rows = [[h["doc_id"], h["title"], h["pages"], h["score"]] for h in hits]
        return banner + answer, rows, note
    return run


# ====================================================================== 🔍 實驗除錯

def make_debug_fn(llm=None):
    def run(message, history):
        if not message or not message.strip():
            return history, ""
        history = list(history or [])
        try:
            reply = A.debug_reply(message.strip(), history, llm)
        except RuntimeError as exc:
            reply = f"⛔ {exc}"
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": reply}]
        return history, ""
    return run


# ====================================================================== 組裝

CSS = """
.prep-sheet {border: 2px solid #2A9D8F; border-radius: 12px; padding: 8px 18px; background: #FBF6EC}
footer {display: none !important}
"""


def build_app(rules, llm=None):
    with gr.Blocks(title="阿哲學長 Lab Agent") as demo:
        gr.Markdown("# 🧑‍🔬 阿哲學長 Lab Agent\n會規劃（Planning）、會計算（Tool Use）、會查守則（RAG）、會自我檢查（Reflection）的實驗室 AI 助理。"
                    f"　守則檢索模式：`{getattr(rules, 'mode', '未載入')}`　化學品表：{len(CHEMICALS)} 種")
        with gr.Tabs():
            # ---------------------------------------------------------- 📋
            with gr.Tab("📋 實驗規劃"):
                req = gr.Textbox(label="明天要做什麼實驗？（實驗名稱、樣品數、特殊條件）", lines=2, value=PLAN_EXAMPLES[0])
                gr.Examples([[x] for x in PLAN_EXAMPLES], inputs=[req], cache_examples=False)
                btn = gr.Button("🚀 交給阿哲學長規劃", variant="primary")
                status = gr.Markdown()
                with gr.Row():
                    with gr.Column(scale=2):
                        gr.Markdown("#### ① Planner：計畫")
                        plan_box = gr.Markdown("_（還沒有計畫）_")
                    with gr.Column(scale=3):
                        gr.Markdown("#### ② Executor：工具呼叫紀錄（參數由 LLM 決定、結果由 Python 計算）")
                        calls_box = gr.Dataframe(headers=["#", "步驟", "工具", "參數", "結果"], interactive=False, wrap=True)
                gr.Markdown("#### ③④ Reviewer：審稿紀錄")
                review_box = gr.Markdown("_（還沒審稿）_")
                gr.Markdown("#### 📋 最終準備單")
                final_box = gr.Markdown(elem_classes=["prep-sheet"])
                file_box = gr.File(label="下載準備單（Markdown）")
                with gr.Accordion("🔍 Reflection 前後對照：第一版草稿", open=False):
                    first_box = gr.Markdown()
                with gr.Accordion("🧾 完整 Agent 紀錄（JSON）", open=False):
                    trace_box = gr.JSON()
                btn.click(make_plan_fn(rules, llm), inputs=[req],
                          outputs=[status, plan_box, calls_box, review_box, final_box, first_box, file_box, trace_box],
                          api_visibility="private", concurrency_limit=1, trigger_mode="once")
            # ---------------------------------------------------------- 🧮
            with gr.Tab("🧮 快速計算"):
                gr.Markdown("不經過 LLM，直接呼叫 Python 工具（給只想算一下的人）。")
                with gr.Accordion("🧮 稀釋 C1V1 = C2V2", open=True):
                    with gr.Row():
                        d1 = gr.Number(label="stock 濃度", value=50); d1u = gr.Dropdown(["X", "M", "mM", "uM", "nM", "%", "mg/mL", "ng/uL"], value="X", label="單位")
                        d2 = gr.Number(label="目標濃度", value=1); d2u = gr.Dropdown(["X", "M", "mM", "uM", "nM", "%", "mg/mL", "ng/uL"], value="X", label="單位")
                        dv = gr.Number(label="總體積", value=500); dvu = gr.Dropdown(["L", "mL", "uL"], value="mL", label="單位")
                    d_out = gr.Markdown()
                    gr.Button("計算稀釋").click(lambda a, b, c, d, e, f: _fmt_tool(dilution(_num(a), b, _num(c), d, _num(e), f)),
                                              [d1, d1u, d2, d2u, dv, dvu], d_out, api_visibility="private")
                with gr.Accordion("⚖️ 秤重（M／mM／% w/v）", open=False):
                    with gr.Row():
                        m_r = gr.Dropdown(sorted(CHEMICALS), value="EDTA", label="試劑", allow_custom_value=True)
                        m_c = gr.Number(label="濃度", value=0.5); m_cu = gr.Dropdown(["M", "mM", "uM", "%", "mg/mL"], value="M", label="單位")
                        m_v = gr.Number(label="體積", value=250); m_vu = gr.Dropdown(["L", "mL", "uL"], value="mL", label="單位")
                    m_out = gr.Markdown()
                    gr.Button("計算秤重").click(lambda a, b, c, d, e: _fmt_tool(molarity_mass(a, _num(b), c, _num(d), e)),
                                              [m_r, m_c, m_cu, m_v, m_vu], m_out, api_visibility="private")
                with gr.Accordion("🧪 PCR master mix（n+1）", open=False):
                    with gr.Row():
                        p_n = gr.Number(label="反應數", value=12, precision=0); p_v = gr.Number(label="每管 µL", value=25)
                        p_t = gr.Number(label="template µL", value=1); p_e = gr.Number(label="多配幾份", value=1)
                    p_out = gr.Markdown()
                    gr.Button("計算 master mix").click(
                        lambda n, v, t, e: _fmt_tool(master_mix(int(n) if n is not None else 0, _num(v), _num(t), _num(e))),
                        [p_n, p_v, p_t, p_e], p_out, api_visibility="private")
                with gr.Accordion("🌀 離心 rpm ↔ g", open=False):
                    with gr.Row():
                        r_v = gr.Number(label="數值", value=13000); r_m = gr.Radio(["rpm_to_g", "g_to_rpm"], value="rpm_to_g", label="換算方向")
                        r_r = gr.Number(label="轉子半徑 (cm)", value=8.5)
                    r_out = gr.Markdown()
                    gr.Button("換算").click(lambda v, m, r: _fmt_tool(rpm_to_g(_num(v), m, _num(r))), [r_v, r_m, r_r], r_out,
                                          api_visibility="private")
                with gr.Accordion("☣️ 化學品危害查詢", open=False):
                    h_in = gr.Dropdown(sorted(CHEMICALS), value="EtBr", label="化學品（也可輸入中文或別名）", allow_custom_value=True)
                    h_out = gr.Markdown()
                    gr.Button("查詢").click(hazard_md, h_in, h_out, api_visibility="private")
            # ---------------------------------------------------------- 🧯
            with gr.Tab("🧯 安全問答"):
                gr.Markdown("沿用 HW7 的安全守則 RAG：只根據取回的條文回答，並附 [doc_xxx] 引用。")
                s_in = gr.Textbox(label="安全問題", lines=2)
                gr.Examples([[x] for x in SAFETY_EXAMPLES], inputs=[s_in], cache_examples=False)
                s_btn = gr.Button("問阿哲學長", variant="primary")
                s_ans = gr.Markdown()
                s_note = gr.Markdown()
                s_docs = gr.Dataframe(headers=["doc_id", "條文標題", "頁碼", "相似度"], label="取回的守則條文", interactive=False)
                s_btn.click(make_safety_fn(rules, llm), s_in, [s_ans, s_docs, s_note], api_visibility="private",
                            concurrency_limit=1)
            # ---------------------------------------------------------- 🔍
            with gr.Tab("🔍 實驗除錯"):
                gr.Markdown("沿用 HW6 的阿哲學長人設：資訊不足先追問 control，資訊夠了再排可能原因。")
                chat = gr.Chatbot(label="阿哲學長", height=420)
                c_in = gr.Textbox(label="實驗怎麼了？", lines=2)
                gr.Examples([[x] for x in DEBUG_EXAMPLES], inputs=[c_in], cache_examples=False)
                with gr.Row():
                    c_btn = gr.Button("送出", variant="primary")
                    gr.Button("清除對話").click(lambda: ([], ""), None, [chat, c_in], api_visibility="private")
                c_btn.click(make_debug_fn(llm), [c_in, chat], [chat, c_in], api_visibility="private", concurrency_limit=1)
        gr.Markdown("<small>守則：中興大學微生物暨公衛所《安全衛生工作守則》104 年版；化學品資訊為自建教學用表。"
                    "實際規定以學校環安中心、實驗室現行 SOP 與原廠 SDS 為準。緊急狀況請撥 119。</small>")
    return demo
