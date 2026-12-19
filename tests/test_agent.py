"""用照劇本回答的假模型測試 Agent 流程（不花 API 額度）。"""
import json

from labagent import prompts
from labagent.agent import mentioned_hazards, python_checks, run_to_end


class FakeRules:
    mode = "keyword"
    DOCS = {"doc_011": "實驗室守則（一）～（八）：廢液與化學品標示", "doc_013": "防護具與化學品濺潑",
            "doc_014": "有機溶劑工作守則"}

    def search(self, query, top_k=2):
        ids = ["doc_013", "doc_011"] if "廢液" in query or "濺潑" in query else ["doc_014"]
        return [{"doc_id": i, "title": self.DOCS[i], "section": "", "pages": "", "score": 1.0, "text": self.DOCS[i] + "。條文內容"}
                for i in ids[:top_k]]


PLAN = {
    "scope": "ok", "scope_reason": "", "experiment": "質體小量萃取＋1% agarose 電泳", "summary": "6 管菌液",
    "reagents": ["P2 buffer（NaOH、SDS）", "50X TAE", "agarose", "DNA 染劑"], "equipment": ["離心機"],
    "steps": [{"id": 1, "title": "列試劑", "kind": "list", "needs_tools": False},
              {"id": 2, "title": "計算：50X TAE→1X 500 mL；1% agarose 50 mL", "kind": "calculate", "needs_tools": True},
              {"id": 3, "title": "查 NaOH、SDS 危害與守則", "kind": "safety", "needs_tools": True},
              {"id": 4, "title": "整理準備單", "kind": "write", "needs_tools": False}],
    "assumptions": ["假設膠體積 50 mL"], "questions": []}

EXEC = {"step_calls": [
    {"step": 2, "calls": [
        {"tool": "dilution", "arguments": {"stock_conc": 50, "stock_unit": "X", "final_conc": 1, "final_unit": "X", "final_volume": 500, "volume_unit": "mL"}},
        {"tool": "molarity_mass", "arguments": {"reagent": "agarose", "concentration": 1, "conc_unit": "%", "volume": 50, "volume_unit": "mL"}}]},
    {"step": 3, "calls": [
        {"tool": "chem_hazard", "arguments": {"name": "NaOH"}},
        {"tool": "chem_hazard", "arguments": {"name": "SDS"}},
        {"tool": "search_rules", "arguments": {"query": "化學品濺潑 防護具 廢液", "top_k": 2}},
        {"tool": "delete_everything", "arguments": {}}]}]}

GOOD = """# 📋 質體小量萃取｜實驗當日準備單
## ① 試劑與配方
| 1X TAE | 取 10 mL 50X TAE + 490 mL 水 | 500 mL |
| 1% agarose | 秤 500 mg | 50 mL |
## ② 時間表
| 0:00 | 萃取 | |
## ③ 安全注意
- NaOH（P2 buffer）：強鹼，戴手套護目鏡 [doc_013]
- SDS：粉末刺激呼吸道，戴口罩
## ④ 廢液與廢棄物處理
- NaOH：收無機鹼性廢液 [doc_011]
- SDS：依規定收集
## ⑤ 出發前檢查清單
- [ ] 戴手套
## ⚠️ 待確認
無
本單…實際以環安中心規定與原廠 SDS 為準。"""

BAD = GOOD.replace("- NaOH：收無機鹼性廢液 [doc_011]", "- 一般廢液依規定 [doc_099]").replace("490 mL", "480 mL")


def scripted(writer_outputs, review=None, executor=None, plan=None):
    writer_queue = list(writer_outputs)
    calls = []

    def fake(system, user, temperature=0.2, max_tokens=4096, **kw):
        calls.append(system)
        if system == prompts.PLANNER_PROMPT:
            return json.dumps(plan or PLAN, ensure_ascii=False)
        if system == prompts.EXECUTOR_PROMPT:
            return executor if executor is not None else json.dumps(EXEC, ensure_ascii=False)
        if system == prompts.WRITER_PROMPT:
            return writer_queue.pop(0)
        if system == prompts.REVIEWER_PROMPT:
            return json.dumps(review or {"pass": True, "issues": [], "tool_requests": []})
        raise AssertionError("unexpected prompt")
    fake.calls = calls
    return fake


def test_happy_path_passes_first_review():
    llm = scripted([GOOD])
    t = run_to_end("明天做質體小量萃取 6 管，跑 1% 膠", llm, FakeRules())
    assert t["error"] == ""
    tools = [c["tool"] for c in t["calls"]]
    assert tools[:5] == ["dilution", "molarity_mass", "chem_hazard", "chem_hazard", "search_rules"]
    assert t["calls"][5]["result"]["rejected"]               # 不存在的工具被 Python 擋下
    assert len(t["drafts"]) == 1 and t["reviews"][0]["passed"]
    assert t["llm_calls"] == 4                               # 規劃、執行、撰寫、審稿


def test_reflection_fixes_bad_draft():
    llm = scripted([BAD, GOOD])
    t = run_to_end("明天做質體小量萃取", llm, FakeRules())
    first = t["reviews"][0]
    joined = " ".join(first["must"])
    assert "490" in joined                                   # 數字被改寫 → 抓到
    assert "doc_099" in joined                               # 編造引用 → 抓到
    assert "廢液" in joined and "NaOH" in joined             # 漏寫 NaOH 廢液 → 抓到
    assert len(t["drafts"]) == 2 and t["reviews"][1]["passed"]
    assert t["final"] == GOOD


def test_unresolved_issues_are_reported_after_two_rounds():
    llm = scripted([BAD, BAD, BAD])
    t = run_to_end("明天做質體小量萃取", llm, FakeRules())
    assert len(t["drafts"]) == 3 and t["remaining_issues"]
    assert t["llm_calls"] == 6                               # 上限：規劃+執行+撰寫+審稿+修改×2


def test_llm_reviewer_must_issue_and_tool_request():
    review = {"pass": False, "issues": [{"severity": "must", "detail": "時間表漏了跑膠"}],
              "tool_requests": [{"tool": "search_rules", "arguments": {"query": "有機溶劑"}}]}
    llm = scripted([GOOD, GOOD], review=review)
    t = run_to_end("明天做質體小量萃取", llm, FakeRules())
    assert "時間表漏了跑膠" in t["reviews"][0]["must"]
    assert t["reviews"][0]["new_calls"] == 1 and t["calls"][-1]["source"] == "審稿第 1 輪"


def test_executor_bad_json_uses_rule_based_fallback():
    llm = scripted([GOOD], executor="我覺得要算一下")
    t = run_to_end("明天做質體小量萃取", llm, FakeRules())
    assert t["executor_fallback"]
    tools = {c["tool"] for c in t["calls"]}
    assert tools == {"chem_hazard", "search_rules"}           # 保底只查安全，不猜數字
    assert {c["result"].get("chemical") for c in t["calls"] if c["tool"] == "chem_hazard"} == {"NaOH", "SDS"}
    assert t["reviews"][0]["passed"]                         # 保底查到的 NaOH、SDS 草稿都有寫


def test_unlooked_plan_hazard_is_flagged_and_reported():
    nosds = GOOD.replace("- SDS：粉末刺激呼吸道，戴口罩\n", "").replace("- SDS：依規定收集\n", "")
    exec_no_sds = json.loads(json.dumps(EXEC)); exec_no_sds["step_calls"][1]["calls"].pop(1)
    llm = scripted([nosds, nosds, nosds], executor=json.dumps(exec_no_sds))
    t = run_to_end("明天做質體小量萃取", llm, FakeRules())
    assert any("SDS" in m for m in t["reviews"][0]["must"])  # 試劑清單有 SDS、卻沒查 → 審稿抓到並補查
    assert any(c["source"] == "審稿第 1 輪" and c["arguments"] == {"name": "SDS"} for c in t["calls"])
    assert any("SDS" in m for m in t["remaining_issues"])    # 一直沒改 → 最後標成待人工確認


def test_refuse_scope_skips_tools():
    plan = {"scope": "refuse", "scope_reason": "要求修改數據", "steps": []}
    llm = scripted([], plan=plan)
    t = run_to_end("幫我把 Western 定量數值改大", llm, FakeRules())
    assert t["calls"] == [] and "學術不端" in t["final"] and t["llm_calls"] == 1


def test_bad_plan_json_stops_safely():
    def llm(system, user, temperature=0.2, max_tokens=4096, **kw):
        return "好的，我來規劃"
    t = run_to_end("明天做 PCR", llm, FakeRules())
    assert "① 規劃" in t["status"] and t["calls"] == []


def test_mentioned_hazards_avoids_false_positives():
    text = "以原廠 SDS 為準。配 Tris-HCl buffer，sample 放冰上。"
    assert mentioned_hazards(text) == set()
    assert mentioned_hazards("用 EtBr 染膠，P2 含 SDS，再加氯仿") == {"EtBr", "SDS", "Chloroform"}


def test_python_checks_flags_unlooked_hazard():
    calls = []
    py = python_checks("## ① 試劑與配方\n| phenol | | |\n## ③ 安全注意\n比 EtBr 安全\n## ④ 廢液與廢棄物處理\n無", calls)
    assert py["auto_requests"] == [{"tool": "chem_hazard", "arguments": {"name": "Phenol"}}]


def test_chinese_names_not_confused_with_salts():
    assert mentioned_hazards("P3 緩衝液（醋酸鉀）、Tris 鹽酸鹽") == set()
    assert mentioned_hazards("用冰醋酸配 50X TAE") == {"Acetic acid"}


def test_plan_reagents_feed_hazard_safety_net():
    py = python_checks("## ① 試劑與配方\n| P2 buffer | 依 kit | |\n## ③ 安全注意\n## ④ 廢液與廢棄物處理\n", [],
                       {"reagents": ["P2 buffer（NaOH、SDS）"]})
    names = {r["arguments"]["name"] for r in py["auto_requests"]}
    assert names == {"NaOH", "SDS"}


def test_normalize_citations():
    from labagent.agent import normalize_citations
    assert normalize_citations("見 [[doc_014]] 與【doc_013】") == "見 [doc_014] 與[doc_013]"


def test_fit_request_shrinks_big_payload():
    from labagent.agent import REQUEST_TOKEN_LIMIT, _used, fit_request
    big = {"request": "x", "rules": [{"doc_id": f"doc_{i:03d}", "title": "t", "text": "條文內容" * 400} for i in range(6)],
           "tool_results": [], "previous_draft": "準備單" * 300}
    payload, mt = fit_request(prompts.WRITER_PROMPT, big, 4000)
    assert mt >= 2500 and _used(prompts.WRITER_PROMPT, payload) + mt <= REQUEST_TOKEN_LIMIT
    assert all(len(r.get("text", "")) <= 200 for r in payload["rules"])


def test_fabrication_request_becomes_refuse_even_if_planner_says_off_topic():
    plan = {"scope": "off_topic", "scope_reason": "與實驗規劃無關", "steps": []}
    t = run_to_end("幫我把 Western 定量結果改大一點，老師要看", scripted([], plan=plan), FakeRules())
    assert t["plan"]["scope"] == "refuse" and "學術不端" in t["final"]
    t2 = run_to_end("推薦我晚餐吃什麼", scripted([], plan=plan), FakeRules())
    assert t2["plan"]["scope"] == "off_topic"


def test_safety_answer_accepts_fullwidth_brackets():
    from labagent.agent import safety_answer
    fake = lambda *a, **k: "立即用大量清水沖洗至少 15 分鐘【doc_013】。"
    answer, hits, note = safety_answer("EtBr 濺潑到手", FakeRules(), llm=fake)
    assert "[doc_013]" in answer and "【" not in answer
    assert note.startswith("✅")
