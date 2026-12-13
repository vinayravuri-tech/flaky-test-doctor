"""Parse JUnit XML (Maven Surefire, Gradle, pytest, Jest, ...) and TestNG reports."""
from __future__ import annotations

import glob
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from .models import Outcome, TestResult


class ReportParseError(Exception):
    pass


JUNIT = "junit"
TESTNG = "testng"
_RERUN_TAGS = ("flakyFailure", "flakyError", "rerunFailure", "rerunError")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _float(value: str | None) -> float:
    try:
        return float((value or "0").replace(",", ""))
    except ValueError:
        return 0.0


def detect_format(root: ET.Element) -> str | None:
    tag = _local(root.tag)
    if tag == "testng-results":
        return TESTNG
    if tag in ("testsuites", "testsuite"):
        return JUNIT
    return None


def parse_file(path: str | os.PathLike, run_id: str) -> tuple[str, list[TestResult]] | None:
    """Return (format, results), or None if the file is XML but not a test report."""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ReportParseError(f"{path}: {exc}") from exc
    fmt = detect_format(root)
    if fmt == TESTNG:
        return fmt, _parse_testng(root, run_id, str(path))
    if fmt == JUNIT:
        return fmt, _parse_junit(root, run_id, str(path))
    return None


def _failure_message(el: ET.Element) -> str:
    msg = (el.get("message") or "").strip()
    typ = (el.get("type") or "").strip()
    if not msg:
        body = _text(el.find("stackTrace")) or _text(el)
        msg = body.splitlines()[0] if body else ""
    if typ and typ not in msg:
        msg = f"{typ}: {msg}" if msg else typ
    return msg


def _failure_details(el: ET.Element) -> str:
    return _text(el.find("stackTrace")) or _text(el)


def _parse_junit(root: ET.Element, run_id: str, source: str) -> list[TestResult]:
    results: list[TestResult] = []
    for suite in root.iter():
        if _local(suite.tag) != "testsuite":
            continue
        suite_name = suite.get("name", "")
        for case in suite:
            if _local(case.tag) != "testcase":
                continue
            cls = case.get("classname") or suite_name
            name = case.get("name", "")
            duration = _float(case.get("time"))
            children = {_local(c.tag): c for c in case}
            failure = children.get("failure")
            if failure is None:
                failure = children.get("error")

            def make(outcome: Outcome, rid: str, el: ET.Element | None = None,
                     cls: str = cls, name: str = name, duration: float = duration) -> TestResult:
                return TestResult(
                    suite=cls, name=name, outcome=outcome, run_id=rid, duration=duration,
                    message=_failure_message(el) if el is not None else "",
                    details=_failure_details(el) if el is not None else "",
                    source=source,
                )

            if "skipped" in children:
                results.append(make(Outcome.SKIPPED, run_id))
            elif failure is not None:
                kind = Outcome.FAILED if _local(failure.tag) == "failure" else Outcome.ERROR
                results.append(make(kind, run_id, failure))
            else:
                results.append(make(Outcome.PASSED, run_id))

            # Surefire / Gradle rerun data: each extra attempt counts as its own run.
            attempt = 0
            for child in case:
                tag = _local(child.tag)
                if tag in _RERUN_TAGS:
                    attempt += 1
                    kind = Outcome.ERROR if tag.endswith("Error") else Outcome.FAILED
                    results.append(make(kind, f"{run_id}#rerun{attempt}", child))
    return results


def _parse_testng(root: ET.Element, run_id: str, source: str) -> list[TestResult]:
    results: list[TestResult] = []
    for cls in root.iter("class"):
        cname = cls.get("name", "")
        for method in cls.findall("test-method"):
            if method.get("is-config") == "true":
                continue
            status = (method.get("status") or "").upper()
            retried = method.get("retried") == "true"
            if status == "PASS":
                outcome = Outcome.PASSED
            elif status == "FAIL" or (status == "SKIP" and retried):
                outcome = Outcome.FAILED
            elif status == "SKIP":
                outcome = Outcome.SKIPPED
            else:
                outcome = Outcome.ERROR

            name = method.get("name", "")
            params = [_text(p.find("value")) for p in method.iter("param")]
            if params:
                name = f"{name}[{', '.join(params)}]"

            message = details = ""
            exc = method.find("exception")
            if exc is not None:
                ecls = exc.get("class", "")
                emsg = _text(exc.find("message"))
                message = f"{ecls}: {emsg}" if emsg else ecls
                details = _text(exc.find("full-stacktrace"))

            results.append(TestResult(
                suite=cname, name=name, outcome=outcome, run_id=run_id,
                duration=_float(method.get("duration-ms")) / 1000.0,
                message=message, details=details, source=source,
            ))
    return results


def expand(arg: str) -> tuple[list[str], bool]:
    """Expand a CLI argument into XML files. Returns (files, is_explicit_file)."""
    if any(ch in arg for ch in "*?["):
        return sorted(p for p in glob.glob(arg, recursive=True) if os.path.isfile(p)), False
    if os.path.isdir(arg):
        return sorted(str(p) for p in Path(arg).rglob("*.xml")), False
    return ([arg] if os.path.isfile(arg) else []), True


def load_runs(args: list[str]) -> tuple[list[TestResult], list[str], int]:
    """Treat each argument as one CI run. Returns (results, warnings, runs_loaded)."""
    results: list[TestResult] = []
    warnings: list[str] = []
    runs = 0
    for arg in args:
        files, explicit = expand(arg)
        if not files:
            warnings.append(f"no reports found for: {arg}")
            continue
        per_format: dict[str, list[TestResult]] = {JUNIT: [], TESTNG: []}
        for path in files:
            try:
                parsed = parse_file(path, run_id=arg)
            except ReportParseError as exc:
                warnings.append(str(exc))
                continue
            if parsed is None:
                if explicit:
                    warnings.append(f"{path}: not a JUnit or TestNG report")
                continue
            fmt, rows = parsed
            per_format[fmt].extend(rows)
        # TestNG writes testng-results.xml *and* JUnit copies of the same run.
        if per_format[TESTNG] and per_format[JUNIT]:
            run_rows = per_format[TESTNG]
            warnings.append(f"{arg}: found TestNG and JUnit reports; using testng-results.xml only")
        else:
            run_rows = per_format[TESTNG] or per_format[JUNIT]
        if run_rows:
            runs += 1
            results.extend(run_rows)
    return results, warnings, runs
