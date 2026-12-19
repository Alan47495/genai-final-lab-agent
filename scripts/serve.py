"""本機啟動 Gradio。用法：python scripts/serve.py [--fake] [--port 7860]
--fake 用假模型（不花 API 額度），只用來檢查介面。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labagent.app import CSS, build_app  # noqa: E402
from labagent.rag import load_rule_base  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--fake", action="store_true")
ap.add_argument("--port", type=int, default=7860)
args = ap.parse_args()

llm = None
if args.fake:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    import test_agent as T  # noqa: E402
    from labagent import prompts  # noqa: E402

    def llm(system, user, temperature=0.2, max_tokens=4096, **kw):
        if system == prompts.WRITER_PROMPT:
            return T.GOOD
        if system in (prompts.SAFETY_QA_PROMPT, prompts.DEBUG_PROMPT):
            return "（假模型回答）[doc_013]"
        return T.scripted([T.GOOD])(system, user)

rules = load_rule_base()
build_app(rules, llm).launch(server_port=args.port, css=CSS)
