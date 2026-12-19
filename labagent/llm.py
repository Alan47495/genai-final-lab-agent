"""AISuite + Groq 呼叫（沿用 HW8 的 call_llm，加上依 Groq 提示秒數等待的速率限制處理）。

Groq 免費額度（2026-12 實測 header）：gpt-oss-120b 每分鐘 8000 tokens、每天 20 萬 tokens（約 7 次完整規劃）與 100 次請求。
所以 Agent 每次規劃最多 6 次模型呼叫，並在碰到每分鐘上限（HTTP 429）時等待後重試。
"""
from __future__ import annotations

import json
import os
import re
import time

MODEL = os.environ.get("LAB_AGENT_MODEL", "groq:openai/gpt-oss-120b")
MAX_RETRIES = 3

_client = None
USAGE = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "wait_seconds": 0.0}


def get_client():
    global _client
    if _client is None:
        import aisuite as ai
        if not os.environ.get("GROQ_API_KEY", "").strip():
            raise RuntimeError("尚未設定 GROQ_API_KEY（Colab 請在左側 🔑 新增名為 Groq 的密鑰）。")
        _client = ai.Client(provider_configs={"groq": {"timeout": 90.0, "max_retries": 0}})
    return _client


def safe_error(exc) -> str:
    text = str(exc)
    key = os.environ.get("GROQ_API_KEY", "")
    if key:
        text = text.replace(key, "[API key 已遮蔽]")
    text = re.sub(r"gsk_[A-Za-z0-9_-]+", "[API key 已遮蔽]", text)
    return f"{type(exc).__name__}: {text[:500]}"


def _retry_after(exc) -> float | None:
    """429 時從錯誤訊息找「try again in 7.5s／1m2.3s」；每日額度用完就不重試。"""
    text = str(exc)
    if "429" not in text and "rate limit" not in text.lower():
        return None
    if re.search(r"(?i)requests per day|\(RPD\)|tokens per day|\(TPD\)", text):
        return None
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", text)
    if m:
        return (int(m.group(1) or 0) * 60 + float(m.group(2))) + 1.0
    return 20.0


def call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.2,
             max_tokens: int = 4096, reasoning: str = "low", on_wait=None) -> str:
    client = get_client()
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "system", "content": system_prompt},
                          {"role": "user", "content": user_prompt}],
                temperature=temperature, reasoning_effort=reasoning, max_completion_tokens=max_tokens)
            break
        except Exception as exc:
            wait = _retry_after(exc)
            if wait is None or attempt == MAX_RETRIES or wait > 120:
                if "413" in str(exc) or "Request too large" in str(exc):
                    raise RuntimeError("單次請求超過 Groq 每分鐘 8000 tokens 上限（輸入太長）。\n" + safe_error(exc)) from None
                if "429" in str(exc):
                    raise RuntimeError("Groq 額度用完（每日請求或 token 上限），請明天再試或換一把金鑰。\n" + safe_error(exc)) from None
                raise RuntimeError("Groq 呼叫失敗：" + safe_error(exc)) from None
            if on_wait:
                on_wait(wait)
            USAGE["wait_seconds"] += wait
            time.sleep(wait)
    USAGE["calls"] += 1
    usage = getattr(resp, "usage", None)
    if usage is not None:
        USAGE["prompt_tokens"] += getattr(usage, "prompt_tokens", 0) or 0
        USAGE["completion_tokens"] += getattr(usage, "completion_tokens", 0) or 0
    text = resp.choices[0].message.content
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("模型沒有回傳文字（content 為空）。")
    return text.strip()


def parse_json(text: str):
    """模型輸出 → JSON。允許外面包 ```json 程式碼框；解析失敗就 raise，不猜。"""
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*\n(.*)\n```\s*$", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)  # 前後多了說明文字時，取最外層的 {...}
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    raise ValueError("模型沒有回傳合法 JSON。")
