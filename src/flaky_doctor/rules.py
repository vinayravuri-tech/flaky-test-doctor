"""Failure signatures. Each rule nudges a failure toward one verdict.

Rules only see the failure message and the `Caused by:` lines of a stack trace,
not every stack frame, so line numbers like `Foo.java:502` don't trigger HTTP rules.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import TestResult, Verdict

F, E, B = Verdict.FLAKY, Verdict.ENVIRONMENT, Verdict.REAL_BUG


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern[str]
    verdict: Verdict
    weight: float
    hint: str


def _r(name: str, pattern: str, verdict: Verdict, weight: float, hint: str) -> Rule:
    return Rule(name, re.compile(pattern, re.IGNORECASE), verdict, weight, hint)


RULES: list[Rule] = [
    # --- timing / nondeterminism -------------------------------------------------
    _r("stale-element", r"StaleElementReferenceException|stale element reference", F, 2.0,
       "The DOM re-rendered between locating and using the element; re-locate it inside the wait."),
    _r("click-intercepted", r"ElementClickInterceptedException|is not clickable at point", F, 2.0,
       "An overlay or spinner covered the element; wait for it to disappear before clicking."),
    _r("not-interactable", r"ElementNotInteractableException|element not interactable", F, 1.5,
       "Element existed but wasn't ready; wait for visibility/enabled state, not just presence."),
    _r("timeout", r"TimeoutException|timed out|\bTimeout(Error)?\b|deadline exceeded", F, 1.5,
       "Timing-dependent: replace fixed sleeps with condition-based waits; check if CI needs a longer budget."),
    _r("no-such-element", r"NoSuchElementException|Unable to locate element", F, 1.0,
       "Either a race (add an explicit wait) or a real locator/UI change (check if it fails every run)."),
    _r("concurrency", r"ConcurrentModificationException|race condition|deadlock", F, 1.5,
       "Shared mutable state between tests or threads; isolate fixtures or make access thread-safe."),
    # --- environment / infrastructure -------------------------------------------
    _r("connection-refused", r"Connection refused|ConnectException|ECONNREFUSED|ECONNRESET|Connection reset", E, 2.5,
       "A dependency was unreachable; check service health checks and startup ordering in CI."),
    _r("dns", r"UnknownHostException|Name or service not known|getaddrinfo|ENOTFOUND", E, 2.5,
       "Hostname didn't resolve; check network/DNS config of the CI runner."),
    _r("http-5xx", r"\b50[234]\b|Service Unavailable|Bad Gateway|Gateway Time-?out", E, 1.5,
       "An upstream service returned 5xx; stub it or add readiness checks before the suite starts."),
    _r("resource-exhaustion", r"OutOfMemoryError|No space left on device|Too many open files|\bMemoryError\b", E, 3.0,
       "The runner ran out of memory/disk/file handles; raise limits or clean up between tests."),
    _r("browser-session", r"SessionNotCreatedException|session not created|chrome not reachable|DevToolsActivePort|cannot find \w+ binary", E, 3.0,
       "Browser/driver failed to start, usually a driver-browser version mismatch or missing CI dependency."),
    _r("port-in-use", r"Address already in use|EADDRINUSE|BindException", E, 2.5,
       "Port collision; use random ports or make sure the previous process was stopped."),
    _r("permission", r"Permission denied|AccessDeniedException|EACCES", E, 1.5,
       "File/permission problem on the runner; check workspace ownership and paths."),
    # --- likely real bugs -------------------------------------------------------
    _r("assertion", r"AssertionError|AssertionFailedError|ComparisonFailure|expected.{0,200}?but (was|found)", B, 2.5,
       "Assertion mismatch: the code (or the test's expectation) changed behaviour."),
    _r("null-reference", r"NullPointerException|Cannot read propert|'NoneType' object", B, 2.0,
       "Null/None dereference in the code under test or the test itself."),
    _r("runtime-error", r"ClassCastException|IndexOutOfBoundsException|NumberFormatException|IllegalArgumentException|IllegalStateException|\bKeyError\b|\bIndexError\b|\bTypeError\b", B, 1.5,
       "Deterministic runtime error; reproduce locally with the same input."),
]


def matching_text(result: TestResult) -> str:
    lines = [result.message]
    detail_lines = result.details.splitlines()
    if detail_lines:
        lines.append(detail_lines[0])
    lines.extend(l.strip() for l in detail_lines if l.strip().startswith("Caused by"))
    return "\n".join(lines)


def match(texts: list[str]) -> list[Rule]:
    """Rules matched by any of the texts, each rule at most once, in RULES order."""
    joined = "\n".join(texts)
    return [rule for rule in RULES if rule.pattern.search(joined)]
