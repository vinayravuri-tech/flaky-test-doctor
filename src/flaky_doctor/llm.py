"""Optional: ask Claude to explain each failure and suggest a fix.

Uses the Anthropic Messages API over plain HTTPS (no SDK dependency).
The heuristic verdict is never replaced; the model's opinion is stored next to it.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .models import Diagnosis, Verdict

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = os.environ.get("FLAKY_DOCTOR_MODEL", "claude-sonnet-5-5")

SYSTEM = (
    "You are a senior test engineer triaging CI failures. Classify each failure as "
    "'flaky' (nondeterministic test), 'environment' (CI/infrastructure problem) or "
    "'real-bug' (deterministic defect in code or test). Be concrete and brief. "
    'Reply with JSON only: {"verdict": "...", "explanation": "...", "suggested_fix": "..."}'
)


def _prompt(d: Diagnosis) -> str:
    return (
        f"Test: {d.test_id}\n"
        f"Failed {d.failures} of {d.runs} runs.\n"
        f"Heuristic verdict: {d.verdict.value} ({', '.join(d.reasons)})\n"
        f"Signals: {', '.join(d.signals) or 'none'}\n"
        f"Failure message: {d.sample_message}\n"
        f"Stack trace (truncated):\n{d.sample_details[:4000]}"
    )


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError("no JSON object in model reply")
    return json.loads(m.group(0))


def _call(prompt: str, model: str, api_key: str, timeout: float) -> str:
    body = json.dumps({
        "model": model,
        "max_tokens": 600,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def enrich(diagnoses: list[Diagnosis], *, max_items: int = 10, model: str = DEFAULT_MODEL,
           api_key: str | None = None, timeout: float = 60.0) -> list[str]:
    """Add explanation/suggested_fix to the first `max_items` diagnoses. Returns warnings."""
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return ["--llm requested but ANTHROPIC_API_KEY is not set; skipping explanations"]
    warnings: list[str] = []
    valid = {v.value for v in Verdict}
    for d in diagnoses[:max_items]:
        try:
            reply = _parse(_call(_prompt(d), model, key, timeout))
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            warnings.append(f"LLM explanation failed for {d.test_id}: {exc}")
            continue
        d.explanation = str(reply.get("explanation", "")).strip() or None
        d.suggested_fix = str(reply.get("suggested_fix", "")).strip() or None
        v = str(reply.get("verdict", "")).strip().lower()
        d.llm_verdict = v if v in valid else None
    return warnings
