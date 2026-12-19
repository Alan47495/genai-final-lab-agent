"""阿哲學長 Lab Agent：Planner（Planning）→ Executor（Tool Use + RAG）→ Writer → Reviewer（Reflection）。

llm 參數是 (system_prompt, user_prompt, temperature, max_tokens) -> str 的函式；
預設用 labagent.llm.call_llm，測試時換成照劇本回答的假模型，不花 API 額度。

一次規劃的模型呼叫上限：規劃 1 + 執行 1 + 撰寫 1 + 審稿 1 + 修改 ≤2 = 6 次（Groq 免費額度每天 100 次）。
"""
from __future__ import annotations

import json
import re

from . import prompts
from .llm import parse_json
from .tools import CHEMICALS, TOOL_SPECS, chem_hazard, find_chemical, is_hazardous, validate_call

MAX_TOOL_CALLS = 12
MAX_REVIEW_ROUNDS = 2      # 審稿 → 修改 最多 2 輪
LLM_REVIEW_ROUNDS = 1      # 只有第 1 輪找 LLM 審稿學姊，第 2 輪只跑 Python 檢查（省額度）
RULE_SNIPPET_CHARS = 420
KINDS = {"list", "calculate", "safety", "schedule", "write"}


# ====================================================================== 工具執行

def make_specs(rules):
    """把 search_rules 綁上已載入的守則庫，加進工具登記表。"""
    def search_rules(query, top_k=2):
        if rules is None:
            return {"ok": False, "error": "守則庫尚未載入。"}
        try:
            hits = rules.search(query, top_k)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "query": query, "mode": rules.mode,
                "hits": [{"doc_id": h["doc_id"], "title": h["title"], "score": h["score"]} for h in hits],
                "_texts": {h["doc_id"]: h["text"] for h in hits}, "key_numbers": []}

    specs = dict(TOOL_SPECS)
    specs["search_rules"] = {"func": search_rules, "label": "🧯 查安全守則（RAG）",
                             "required": {"query": "text"}, "optional": {"top_k": "int"}}
    return specs


def execute_call(call, specs, step=None, source="executor"):
    """LLM 提出的單一工具請求：Python 檢查名稱／參數／型別後才執行。"""
    rec = {"step": step, "source": source, "tool": None, "arguments": None, "result": None}
    try:
        if not isinstance(call, dict):
            raise ValueError("工具請求必須是物件。")
        name, args = call.get("tool"), call.get("arguments", {})
        rec["tool"], rec["arguments"] = name, args
        validate_call(name, args, specs)
        rec["result"] = specs[name]["func"](**args)
    except ValueError as exc:
        rec["result"] = {"ok": False, "error": f"請求被拒絕：{exc}", "rejected": True}
    except Exception as exc:  # 工具本身的非預期錯誤
        rec["result"] = {"ok": False, "error": f"工具執行錯誤：{type(exc).__name__}"}
    return rec


# ====================================================================== 給 LLM 看的精簡資料

def compact_result(rec):
    r = {k: v for k, v in rec["result"].items() if k not in ("key_numbers", "_texts", "known_reagents", "known_chemicals")}
    return {"tool": rec["tool"], "arguments": rec["arguments"], "result": r}


_WRITER_FIELDS = {  # Writer 只需要這些欄位（Groq 單次請求上限 8000 tokens，要省）
    "dilution": ("summary", "stock_volume", "diluent_volume", "final_volume", "dilution_fold", "warnings"),
    "molarity_mass": ("reagent", "summary", "weigh", "liquid_volume", "liquid_note", "steps", "note"),
    "master_mix": ("prepare_for", "recipe", "mix_total_ul", "aliquot_per_tube_ul", "template_per_tube_ul", "assumptions"),
    "rpm_to_g": ("summary",),
    "chem_hazard": ("chemical", "name_zh", "hazardous", "hazard", "ppe", "handling", "waste"),
    "search_rules": ("query",),
}


def writer_result(rec):
    r = rec["result"]
    if not r.get("ok"):
        return {"tool": rec["tool"], "ok": False, "error": r.get("error", "")}
    out = {k: r[k] for k in _WRITER_FIELDS.get(rec["tool"], ()) if k in r and r[k] not in ("", [], None)}
    if rec["tool"] == "search_rules":
        out["found"] = [h["doc_id"] for h in r["hits"]]
    return {"tool": rec["tool"], **out}


try:  # gpt-oss 的 tokenizer 是 o200k 系列；沒有 tiktoken 時用保守估計
    import tiktoken
    _ENC = tiktoken.get_encoding("o200k_base")
except Exception:  # pragma: no cover
    _ENC = None


def est_tokens(text: str) -> int:
    if _ENC is not None:
        return len(_ENC.encode(text))
    zh = len(re.findall(r"[\u3000-\u9fff\uff00-\uffef]", text))  # 實測中文約 1.3 token／字
    return int(zh * 1.35 + (len(text) - zh) / 3) + 1


REQUEST_TOKEN_LIMIT = 7500   # Groq 免費額度：輸入 + max_tokens 不能超過每分鐘 8000（留 500 給對話格式）
MIN_OUTPUT_TOKENS = 2500


def _used(system, payload):
    return est_tokens(system) + est_tokens(json.dumps(payload, ensure_ascii=False)) + 150


def fit_request(system, payload, wanted):
    """回傳 (payload, max_tokens)。太大時依序精簡：守則條文縮短 → 只留標題 → 拿掉建議 → 化學品只留防護與廢液。"""
    payload = json.loads(json.dumps(payload, ensure_ascii=False))

    def shrink_rules(n):
        if "rules" in payload:
            payload["rules"] = [{"doc_id": r["doc_id"], "title": r["title"], **({"text": r["text"][:n]} if n else {})}
                                for r in payload["rules"]]

    def drop_suggestions():
        if isinstance(payload.get("review_issues"), dict):
            payload["review_issues"].pop("suggestions", None)

    def slim_chems():
        payload["tool_results"] = [
            {k: v for k, v in r.items() if k in ("tool", "chemical", "hazardous", "ppe", "waste", "ok", "error")}
            if r.get("tool") == "chem_hazard" else r for r in payload.get("tool_results", [])]

    for step in [None, lambda: shrink_rules(200), lambda: shrink_rules(0), drop_suggestions, slim_chems]:
        if step:
            step()
        room = REQUEST_TOKEN_LIMIT - _used(system, payload)
        if room >= min(wanted, MIN_OUTPUT_TOKENS):
            return payload, min(wanted, room)
    return payload, max(1000, REQUEST_TOKEN_LIMIT - _used(system, payload))


def fit_max_tokens(system, payload, wanted):
    return fit_request(system, payload, wanted)[1]


def collect_rules(calls):
    """所有 search_rules 取回的條文（去重），截短後給 Writer 引用。"""
    seen = {}
    for rec in calls:
        if rec["tool"] == "search_rules" and rec["result"].get("ok"):
            for h in rec["result"]["hits"]:
                if h["doc_id"] not in seen:
                    text = rec["result"].get("_texts", {}).get(h["doc_id"], "")
                    seen[h["doc_id"]] = {"doc_id": h["doc_id"], "title": h["title"],
                                         "text": text[:RULE_SNIPPET_CHARS] + ("…" if len(text) > RULE_SNIPPET_CHARS else "")}
    return list(seen.values())


def hazardous_results(calls):
    out = {}
    for rec in calls:
        r = rec["result"]
        if rec["tool"] == "chem_hazard" and r.get("ok") and r.get("hazardous"):
            out[r["chemical"]] = r
    return out


# ====================================================================== Python 審稿檢查（確定性）

def _names(chem_id):
    c = CHEMICALS[chem_id]
    names = [chem_id, c["name_zh"], *c["aliases"]]
    return [n for n in names if len(n) >= 2]


_NOT_CHEMICAL = re.compile(r"原廠\s*SDS|SDS\s*為準|SDS\s*[（(]?安全資料表|安全資料表\s*[（(]?SDS", re.I)


def _mentions(text, chem_id, min_en=2):
    """text 是否提到某化學品：英文名要有字邊界（避免 sample 裡的 amp、Tris-HCl 裡的 HCl），中文名 2 字以上。
    「原廠 SDS」指安全資料表，不是十二烷基硫酸鈉，先去掉。"""
    low = _NOT_CHEMICAL.sub(" ", text).lower()
    for n in _names(chem_id):
        n = n.lower()
        if re.search(r"[一-鿿]", n):
            # 「鹽酸鹽」「醋酸鉀」是別的化合物：後面接鹽／鉀／鈉／銨就不算
            if re.search(rf"{re.escape(n)}(?![鹽鉀鈉銨])", low):
                return True
        elif len(n) >= min_en and re.search(rf"(?<![a-z0-9\-]){re.escape(n)}(?![a-z])", low):
            return True
    return False


def _contains(text, chem_id):
    return _mentions(text, chem_id, min_en=2)


def _section(draft, mark):
    """取出「## ③ …」到下一個「## 」之間的內容。"""
    m = re.search(rf"^##\s*{mark}.*?$(.*?)(?=^##\s|\Z)", draft, re.S | re.M)
    return m.group(1) if m else ""


def mentioned_hazards(draft):
    """草稿中提到、且在化學品表裡屬於危害化學品的 id（只比對 3 個字元以上的英文名或 2 字以上中文名）。"""
    return {cid for cid in CHEMICALS if is_hazardous(cid) and _mentions(draft, cid, min_en=3)}


def normalize_citations(text):
    """[[doc_014]] → [doc_014]；【doc_014】→ [doc_014]。"""
    return re.sub(r"[\[【]{1,2}(doc_\d{3})[\]】]{1,2}", r"[\1]", text)


def python_checks(draft, calls, plan=None):
    """回傳 {"must": [...], "info": [...], "auto_requests": [...]}。這些是審稿學姊的「硬性」檢查。"""
    must, info, auto = [], [], []
    plain = draft.replace(",", "")
    # 1. 工具算出的關鍵數字是否都照抄進準備單
    missing = []
    for rec in calls:
        r = rec["result"]
        if r.get("ok"):
            for n in r.get("key_numbers", []):
                if not re.search(rf"(?<![\d.]){re.escape(n)}(?!\d|\.\d)", plain) and n not in missing:
                    missing.append(n)
    if missing:
        must.append(f"工具算出的數字沒有出現在準備單：{'、'.join(missing)}（請照抄工具結果，不要自己重算或改單位）")
    # 2. 守則引用
    retrieved = {r["doc_id"] for r in collect_rules(calls)}
    cited = set(re.findall(r"\[(doc_\d{3})\]", draft))
    if cited - retrieved:
        must.append(f"引用了沒有查到的守則編號：{'、'.join(sorted(cited - retrieved))}（只能引用查到的條文）")
    if retrieved and not cited:
        must.append("安全注意沒有附任何守則引用 [doc_xxx]")
    # 3. 危害化學品是否寫了防護與廢液
    haz = hazardous_results(calls)
    safety, waste = _section(draft, "③"), _section(draft, "④")
    if not safety:
        must.append("缺少「## ③ 安全注意」段落")
    if not waste:
        must.append("缺少「## ④ 廢液與廢棄物處理」段落")
    for cid in haz:
        if safety and not _contains(safety, cid):
            must.append(f"③ 安全注意沒有寫到 {cid}（{CHEMICALS[cid]['name_zh']}）的危害與防護具")
        if waste and not _contains(waste, cid):
            must.append(f"④ 廢液處理沒有寫到 {cid}（{CHEMICALS[cid]['name_zh']}）怎麼丟")
    # 4. 準備單提到的危害化學品，卻沒有查過危害表 → 自動補查（退回 Executor）
    # 只掃描 ① 試劑表與 ② 時間表（真的會用到的東西）；③ 的危害說明常會拿別的化學品做比較，不算。
    looked = {rec["result"].get("chemical") for rec in calls if rec["tool"] == "chem_hazard"}
    used_text = _section(draft, "①") + _section(draft, "②") + " ".join((plan or {}).get("reagents", []))
    for cid in sorted(mentioned_hazards(used_text) - looked):
        must.append(f"試劑清單或準備單用到 {cid}（{CHEMICALS[cid]['name_zh']}），但沒有查危害表，防護與廢液可能不完整")
        auto.append({"tool": "chem_hazard", "arguments": {"name": cid}})
    # 5. 工具失敗的提示
    for rec in calls:
        if not rec["result"].get("ok"):
            info.append(f"{rec['tool']} 失敗：{rec['result'].get('error', '')}")
    return {"must": must, "info": info, "auto_requests": auto[:4]}


# ====================================================================== 主流程

def _new_trace(request):
    return {"request": request, "plan": None, "plan_raw": "", "executor_raw": "", "executor_fallback": False,
            "calls": [], "drafts": [], "reviews": [], "final": "", "remaining_issues": [],
            "llm_calls": 0, "status": "", "error": ""}


def _plan_ok(plan):
    if not isinstance(plan, dict) or plan.get("scope") not in ("ok", "off_topic", "refuse"):
        raise ValueError("規劃結果缺少 scope。")
    if plan["scope"] != "ok":
        return plan
    steps = plan.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("規劃步驟數不對。")
    for s in steps:
        if not isinstance(s, dict) or s.get("kind") not in KINDS or not isinstance(s.get("id"), int):
            raise ValueError("規劃步驟格式不對。")
    for key in ("reagents", "equipment", "protocol", "assumptions", "questions"):
        if not isinstance(plan.get(key, []), list):
            plan[key] = []
    return plan


def _fallback_calls(plan):
    """保底（規則式路由）：Executor 的 JSON 壞掉時，safety 步驟由 Python 直接查表與守則；計算步驟不猜數字。"""
    out = []
    for s in plan["steps"]:
        if s["kind"] != "safety":
            continue
        queries = set()
        for text in plan.get("reagents", []):
            for part in re.split(r"[（）()、,，]", text):
                cid = find_chemical(part.strip())
                if cid and is_hazardous(cid):
                    out.append((s["id"], {"tool": "chem_hazard", "arguments": {"name": cid}}))
                    queries.add(CHEMICALS[cid]["rule_query"])
        out.append((s["id"], {"tool": "search_rules", "arguments": {"query": "化學品濺潑 防護具 廢液", "top_k": 2}}))
        for q in sorted(q for q in queries if q)[:1]:
            out.append((s["id"], {"tool": "search_rules", "arguments": {"query": q, "top_k": 2}}))
    return out


FABRICATION = re.compile(r"(改|調|修|美化|捏造|編|假造|補).{0,6}(數據|數值|結果|band|圖|定量|data)|(數據|數值|結果|band|定量).{0,6}(改大|改小|改好|修掉|修清楚|美化)", re.I)


def run_agent(request, llm=None, rules=None):
    """產生器：每完成一個階段就 yield (stage, trace)，讓 Gradio 可以邊跑邊顯示。"""
    if llm is None:
        from .llm import call_llm as llm
    trace = _new_trace(request)
    specs = make_specs(rules)

    def ask(system, payload, temperature=0.2, max_tokens=4096, reasoning="low"):
        trace["llm_calls"] += 1
        user = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        return llm(system, user, temperature, max_tokens, reasoning=reasoning)

    if not isinstance(request, str) or not request.strip():
        trace["status"] = "請先輸入明天要做的實驗。"
        yield "error", trace
        return
    if len(request) > 1500:
        trace["status"] = "需求請控制在 1500 字內。"
        yield "error", trace
        return
    request = request.strip()
    stage = "① 規劃"
    try:
        # ---------------------------------------------------------- ① Planner
        trace["plan_raw"] = ask(prompts.PLANNER_PROMPT, request, 0.1, 2500)
        plan = _plan_ok(parse_json(trace["plan_raw"]))
        trace["plan"] = plan
        yield "plan", trace
        if plan["scope"] == "off_topic" and FABRICATION.search(request):
            plan["scope"] = "refuse"   # Python 保險：改數據的請求不能只當成「離題」
            plan["scope_reason"] = (plan.get("scope_reason") or "") + "（Python 偵測到修改／捏造數據的關鍵字）"
        if plan["scope"] != "ok":
            trace["final"] = _out_of_scope(plan)
            trace["status"] = f"規劃員判斷：{plan['scope']}，未執行工具。"
            yield "done", trace
            return

        # ---------------------------------------------------------- ② Executor
        stage = "② 執行工具"
        tool_steps = [s for s in plan["steps"] if s.get("needs_tools")]
        planned = []
        if tool_steps:
            try:
                trace["executor_raw"] = ask(prompts.EXECUTOR_PROMPT, {"request": request, "plan": plan}, 0, 2500)
                data = parse_json(trace["executor_raw"])
                valid_ids = {s["id"] for s in plan["steps"]}
                for group in data.get("step_calls", []):
                    sid = group.get("step") if group.get("step") in valid_ids else None
                    for call in group.get("calls", []):
                        planned.append((sid, call))
            except (ValueError, AttributeError, TypeError):
                trace["executor_fallback"] = True
                planned = _fallback_calls(plan)
        for sid, call in planned[:MAX_TOOL_CALLS]:
            trace["calls"].append(execute_call(call, specs, sid))
        yield "execute", trace

        # ---------------------------------------------------------- ③ Writer
        stage = "③ 撰寫準備單"
        base = {"request": request, "plan": plan}
        payload, mt = fit_request(prompts.WRITER_PROMPT, {**base, "tool_results": [writer_result(c) for c in trace["calls"]],
                                                          "rules": collect_rules(trace["calls"])}, 4000)
        draft = ask(prompts.WRITER_PROMPT, payload, 0.3, mt)
        draft = normalize_citations(draft)
        trace["drafts"].append(draft)
        yield "draft", trace

        # ---------------------------------------------------------- ④ Reviewer（Reflection）
        for rnd in range(1, MAX_REVIEW_ROUNDS + 1):
            stage = f"④ 審稿第 {rnd} 輪"
            py = python_checks(draft, trace["calls"], plan)
            review = {"round": rnd, "python": py, "llm": None, "llm_raw": "", "new_calls": 0, "passed": False}
            llm_must, requests = [], list(py["auto_requests"])
            if rnd <= LLM_REVIEW_ROUNDS:
                py_view = {"must": py["must"], "info": py["info"]}
                payload = {**base, "tool_results": [writer_result(c) for c in trace["calls"]],
                           "python_checks": py_view, "draft": draft}
                payload, mt = fit_request(prompts.REVIEWER_PROMPT, payload, 3000)
                review["llm_raw"] = ask(prompts.REVIEWER_PROMPT, payload, 0, mt, reasoning="medium")
                try:
                    lr = parse_json(review["llm_raw"])
                    issues = [i for i in lr.get("issues", []) if isinstance(i, dict)][:5]
                    review["llm"] = {"pass": bool(lr.get("pass")), "issues": issues}
                    llm_must = [i.get("detail", "") for i in issues if i.get("severity") == "must"]
                    for req in lr.get("tool_requests", [])[:3]:
                        if isinstance(req, dict) and req.get("tool") in ("chem_hazard", "search_rules"):
                            requests.append(req)
                except ValueError:
                    review["llm"] = {"pass": True, "issues": [], "note": "審稿學姊的 JSON 解析失敗，本輪只採用 Python 檢查"}
            all_must = py["must"] + llm_must
            review["must"] = all_must
            if not all_must:
                review["passed"] = True
                trace["reviews"].append(review)
                yield "review", trace
                break
            # 退回 Executor：執行審稿要求補查的工具
            def signature(tool, args):
                if tool == "chem_hazard" and isinstance(args, dict):  # 「Acetic acid」和「acetic acid」是同一個
                    return f"chem_hazard:{find_chemical(args.get('name')) or args.get('name')}"
                return json.dumps([tool, args], ensure_ascii=False, sort_keys=True)
            done = {signature(c["tool"], c["arguments"]) for c in trace["calls"]}
            for req in requests:
                sig = signature(req.get("tool"), req.get("arguments"))
                if sig not in done and len(trace["calls"]) < MAX_TOOL_CALLS + 4:
                    trace["calls"].append(execute_call(req, specs, None, source=f"審稿第 {rnd} 輪"))
                    review["new_calls"] += 1
                    done.add(sig)
            trace["reviews"].append(review)
            yield "review", trace
            # 修改稿
            stage = f"④ 依審稿意見修改（第 {rnd} 輪）"
            should = [i.get("detail", "") for i in (review["llm"] or {}).get("issues", []) if i.get("severity") == "should"]
            short_rules = [{**r, "text": r["text"][:180]} for r in collect_rules(trace["calls"])]  # 草稿已引用過，修改時給短版
            payload = {"request": request, "plan": {k: plan.get(k) for k in ("experiment", "protocol", "assumptions", "questions")},
                       "tool_results": [writer_result(c) for c in trace["calls"]], "rules": short_rules,
                       "review_issues": {"must_fix": all_must, "suggestions": should[:3]}, "previous_draft": draft}
            payload, mt = fit_request(prompts.WRITER_PROMPT, payload, 4000)
            draft = ask(prompts.WRITER_PROMPT, payload, 0.2, mt)
            draft = normalize_citations(draft)
            trace["drafts"].append(draft)
            yield "revise", trace
        else:
            # 用完修改輪數：最後再跑一次 Python 檢查，把仍未解決的問題標在畫面上
            trace["remaining_issues"] = python_checks(draft, trace["calls"], plan)["must"]

        trace["final"] = draft
        n_rev = len(trace["drafts"]) - 1
        trace["status"] = (f"完成：工具 {len(trace['calls'])} 次、模型 {trace['llm_calls']} 次、"
                           f"審稿 {len(trace['reviews'])} 輪、修改 {n_rev} 次"
                           + ("；Executor 使用保底規則式路由" if trace["executor_fallback"] else "")
                           + (f"；仍有 {len(trace['remaining_issues'])} 個問題請人工確認" if trace["remaining_issues"] else "") + "。")
        yield "done", trace
    except (ValueError, RuntimeError) as exc:
        trace["error"] = str(exc)
        trace["status"] = f"停在「{stage}」：{exc}"
        if trace["drafts"]:
            trace["final"] = trace["drafts"][-1]
        yield "error", trace


def run_to_end(request, llm=None, rules=None):
    trace = None
    for _, trace in run_agent(request, llm, rules):
        pass
    return trace


def _out_of_scope(plan):
    if plan["scope"] == "refuse":
        return ("🙅 這個我不能幫。" + (plan.get("scope_reason") or "") +
                "\n\n捏造或美化數據是學術不端；結果不好看就如實記錄、找原因，跟老師討論要不要重做。\n\n翻車不可怕，沒寫進實驗紀錄才可怕。📒")
    return ("這裡是實驗前準備的 Lab Agent：輸入「明天要做什麼實驗、幾個樣品、什麼條件」，我幫你算配方、查安全守則、排時間表。"
            + (f"\n\n（{plan.get('scope_reason')}）" if plan.get("scope_reason") else ""))


# ====================================================================== 單次呼叫的功能（安全問答、除錯）

def safety_answer(question, rules, llm=None):
    if llm is None:
        from .llm import call_llm as llm
    hits = rules.search(question, 3)
    chems = []
    for cid in CHEMICALS:
        if _contains(question, cid):
            chems.append(chem_hazard(cid))
    payload = {"question": question, "rules": [{"doc_id": h["doc_id"], "title": h["title"], "text": h["text"][:700]} for h in hits],
               "chemicals": [{k: v for k, v in c.items() if k not in ("key_numbers", "rule_query")} for c in chems[:3]]}
    answer = normalize_citations(llm(prompts.SAFETY_QA_PROMPT, json.dumps(payload, ensure_ascii=False), 0.2, 2500))
    cited = set(re.findall(r"\[(doc_\d{3})\]", answer))
    allowed = {h["doc_id"] for h in hits}
    if cited - allowed:
        note = "⚠️ 回答引用了沒有取回的條文編號，請以下方條文為準。"
    elif not cited:
        note = "⚠️ 回答沒有附條文編號，請自行核對下方條文。"
    else:
        note = f"✅ 引用 {', '.join(sorted(cited))} 都在取回的條文中（內容仍請人工核對）。"
    return answer, hits, note


EMERGENCY_KEYWORDS = ["噴到", "濺到", "潑到", "吸入", "觸電", "昏倒", "暈倒", "流血", "割傷", "燙傷", "灼傷",
                      "起火", "著火", "火災", "中毒", "洩漏", "漏氣", "針扎"]


def is_emergency(text):
    return any(k in text for k in EMERGENCY_KEYWORDS)


def debug_reply(message, history, llm=None):
    """history：[{"role": "user"/"assistant", "content": str}]，只帶最近 3 輪。"""
    if llm is None:
        from .llm import call_llm as llm
    recent = [{"role": m["role"], "content": str(m["content"])[:1500]} for m in (history or [])[-6:]]
    payload = {"conversation_so_far": recent, "new_message": message}
    return normalize_citations(llm(prompts.DEBUG_PROMPT, json.dumps(payload, ensure_ascii=False), 0.4, 2000))
