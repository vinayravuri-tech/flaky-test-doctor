from __future__ import annotations

import json
import os

from .models import Diagnosis, Summary, Verdict

_COLORS = {
    Verdict.REAL_BUG: "\033[1;31m",
    Verdict.ENVIRONMENT: "\033[1;33m",
    Verdict.FLAKY: "\033[1;35m",
    Verdict.UNKNOWN: "\033[1;37m",
}
_DIM, _BOLD, _RESET = "\033[2m", "\033[1m", "\033[0m"
_EMOJI = {Verdict.REAL_BUG: "🐞", Verdict.ENVIRONMENT: "🏗️", Verdict.FLAKY: "🎲", Verdict.UNKNOWN: "❔"}


def _clip(t: str, n: int = 100) -> str:
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _headline(s: Summary) -> str:
    parts = [f"{n} {v}" for v, n in s.by_verdict.items() if n]
    tail = f" → {', '.join(parts)}" if parts else ""
    return (f"{s.runs} run(s), {s.tests} tests, {s.failing_tests} failing{tail}")


def text(diags: list[Diagnosis], s: Summary, color: bool = False) -> str:
    c = (lambda code, t: f"{code}{t}{_RESET}") if color else (lambda code, t: t)
    out = [c(_BOLD, "flaky-test-doctor") + "  " + _headline(s), ""]
    if not diags:
        out.append("No failing tests. ✨")
        return "\n".join(out)
    out.append(c(_DIM, f"{'VERDICT':<12} {'CONF':>4}  {'FAILS':>5}  TEST"))
    for d in diags:
        fails = f"{d.failures}/{d.runs}"
        out.append(f"{c(_COLORS[d.verdict], f'{d.verdict.value:<12}')} {d.confidence:>4.2f}  {fails:>5}  {d.test_id}")
        out.append(c(_DIM, f"{'':24}↳ {d.reasons[0]}"))
        if d.sample_message:
            out.append(c(_DIM, f"{'':24}↳ {_clip(d.sample_message)}"))
        if d.explanation:
            out.append(f"{'':24}↳ why: {d.explanation}")
        if d.suggested_fix:
            out.append(f"{'':24}↳ fix: {d.suggested_fix}")
        elif d.hints:
            out.append(f"{'':24}↳ hint: {d.hints[0]}")
        if d.llm_verdict and d.llm_verdict != d.verdict.value:
            out.append(c(_DIM, f"{'':24}↳ note: LLM leans '{d.llm_verdict}'"))
    return "\n".join(out)


def _md_cell(t: str) -> str:
    return t.replace("|", "\\|").replace("\n", " ")


def markdown(diags: list[Diagnosis], s: Summary) -> str:
    out = ["## 🩺 flaky-test-doctor", "", f"**{_headline(s)}**", ""]
    if not diags:
        out.append("No failing tests. ✨")
        return "\n".join(out) + "\n"
    out += ["| Verdict | Confidence | Fails | Test | Why |", "|---|---:|---:|---|---|"]
    for d in diags:
        out.append(
            f"| {_EMOJI[d.verdict]} `{d.verdict.value}` | {d.confidence:.2f} | {d.failures}/{d.runs} "
            f"| `{_md_cell(d.test_id)}` | {_md_cell(d.reasons[0])} |"
        )
    out.append("")
    for d in diags:
        out += [f"<details><summary><code>{d.test_id}</code> — {d.verdict.value}</summary>", ""]
        if d.sample_message:
            out += ["```", d.sample_message, "```"]
        if d.explanation:
            out.append(f"**Why:** {d.explanation}  ")
        if d.suggested_fix:
            out.append(f"**Fix:** {d.suggested_fix}  ")
        elif d.hints:
            out.append(f"**Hint:** {d.hints[0]}  ")
        if d.signals:
            out.append(f"**Signals:** {', '.join(d.signals)}")
        out += ["", "</details>"]
    return "\n".join(out) + "\n"


def as_json(diags: list[Diagnosis], s: Summary) -> str:
    return json.dumps({"summary": s.__dict__, "diagnoses": [d.to_dict() for d in diags]}, indent=2)


def _gh_escape(t: str) -> str:
    return t.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def github(diags: list[Diagnosis], s: Summary) -> str:
    """Workflow-command annotations + a job summary, plus readable text for the log."""
    lines = []
    for d in diags:
        level = "error" if d.verdict is Verdict.REAL_BUG else "warning"
        title = _gh_escape(f"{d.verdict.value}: {d.test_id}").replace(":", "%3A").replace(",", "%2C")
        lines.append(f"::{level} title={title}::{_gh_escape(d.reasons[0] + ' — ' + d.sample_message)}")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(markdown(diags, s))
    return "\n".join(lines + ["", text(diags, s)])
