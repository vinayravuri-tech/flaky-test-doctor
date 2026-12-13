from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Outcome(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"

    @property
    def is_failure(self) -> bool:
        return self in (Outcome.FAILED, Outcome.ERROR)


class Verdict(str, Enum):
    REAL_BUG = "real-bug"
    ENVIRONMENT = "environment"
    FLAKY = "flaky"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TestResult:
    __test__ = False  # keep pytest from collecting this class

    suite: str
    name: str
    outcome: Outcome
    run_id: str
    duration: float = 0.0
    message: str = ""
    details: str = ""
    source: str = ""

    @property
    def test_id(self) -> str:
        return f"{self.suite}::{self.name}" if self.suite else self.name


@dataclass
class Diagnosis:
    test_id: str
    verdict: Verdict
    confidence: float
    runs: int
    failures: int
    reasons: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    sample_message: str = ""
    sample_details: str = ""
    explanation: str | None = None
    suggested_fix: str | None = None
    llm_verdict: str | None = None

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["verdict"] = self.verdict.value
        return d


@dataclass
class Summary:
    runs: int
    tests: int
    failing_tests: int
    by_verdict: dict[str, int]
