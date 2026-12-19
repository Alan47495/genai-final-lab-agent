"""本機跑一次完整 Agent，把 trace 存成 JSON（開發除錯用）。用法：python scripts/run_once.py "需求" out.json"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labagent.agent import run_agent  # noqa: E402
from labagent.llm import USAGE  # noqa: E402
from labagent.rag import load_rule_base  # noqa: E402

request, out = sys.argv[1], Path(sys.argv[2])
rules = load_rule_base()
t0 = time.time()
trace = None
for stage, trace in run_agent(request, rules=rules):
    print(f"[{time.time() - t0:5.1f}s] {stage}", flush=True)
trace["usage"] = dict(USAGE)
trace["seconds"] = round(time.time() - t0, 1)
for c in trace["calls"]:
    c["result"].pop("_texts", None)
out.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
print(trace["status"], USAGE)
