"""執行評估 1（計算正確率），結果存到 results/eval_calc.json 與 .md。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from labagent import eval_calc as E  # noqa: E402
from labagent.llm import MODEL, call_llm  # noqa: E402

if "--rescore" in sys.argv:  # 用已存的原始輸出重新計分，不呼叫 API
    old = json.loads((ROOT / "results" / f"eval_calc_{MODEL.split('/')[-1]}.json").read_text(encoding="utf-8"))
    raw = old["raw"]
    rows, summary = E.score_raw(raw["pure_raw"], raw["route_raw"])
else:
    rows, summary, raw = E.run(call_llm)
out = ROOT / "results"; out.mkdir(exist_ok=True)
(out / f"eval_calc_{MODEL.split('/')[-1]}.json").write_text(json.dumps({"model": MODEL, "summary": summary, "rows": rows, "raw": raw},
                                               ensure_ascii=False, indent=2), encoding="utf-8")
lines = [f"# 評估 1：計算正確率（{MODEL}）", "",
         f"純 LLM：**{summary['pure_llm_correct']}/{summary['n']}**　Agent（LLM 選工具＋Python 計算）：**{summary['agent_correct']}/{summary['n']}**　（相對誤差 ≤ 1% 算對）", "",
         (f"> 備註：{summary['agent_parse_note'] or ''} {summary['pure_parse_note'] or ''}" if (summary['agent_parse_note'] or summary['pure_parse_note']) else ""), "",
         "| # | 題目 | 標準答案 | 純 LLM | Agent | Agent 用的工具 |", "|---|---|---|---|---|---|"]
for r in rows:
    mark = lambda ok: "✅" if ok else "❌"
    lines.append(f"| {r['id']} | {r['question']} | {r['answer']} {r['unit']} | {mark(r['pure_ok'])} {r['pure_llm']} | "
                 f"{mark(r['agent_ok'])} {r['agent'] if r['agent'] is not None else r['tool_error']} | {r['tool']} |")
(out / f"eval_calc_{MODEL.split('/')[-1]}.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
