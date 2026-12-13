<div align="center">

# 🩺 flaky-test-doctor

**Is that red build a real bug, a flaky test, or a broken CI box?**
Point it at the JUnit/TestNG XML you already produce and get a verdict for every failing test.

[![CI](https://github.com/vinayravuri-tech/flaky-test-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/vinayravuri-tech/flaky-test-doctor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<img src="docs/demo.svg" alt="flaky-test-doctor output classifying five failing tests" width="100%">

</div>

## Why

Every team with CI knows the routine: the build goes red, someone hits *re-run*, it goes green, and nobody knows whether a real bug just slipped through. Retries hide flakiness; ignoring failures hides bugs.

`flaky-test-doctor` reads the test reports your build already writes and sorts each failing test into one of four buckets:

| Verdict | Meaning | What to do |
|---|---|---|
| 🐞 `real-bug` | Fails deterministically with a bug-shaped error (assertion mismatch, NPE, ...) | Block the merge, fix the code |
| 🏗️ `environment` | CI/infrastructure problem (connection refused, browser didn't start, OOM, ...) | Fix the pipeline, not the code |
| 🎲 `flaky` | Passed and failed on the same code, or timing-shaped error | Quarantine and stabilise the test |
| ❔ `unknown` | Not enough evidence | Rerun to gather history |

## Quick start

```bash
pip install git+https://github.com/vinayravuri-tech/flaky-test-doctor
flaky-doctor target/surefire-reports
```

Zero runtime dependencies, Python 3.9+.

Try it on the bundled examples (three CI runs of the same commit):

```bash
git clone https://github.com/vinayravuri-tech/flaky-test-doctor && cd flaky-test-doctor
pip install . && cd examples
flaky-doctor run1 run2 run3
```

## How it decides

Two kinds of evidence, strongest first:

1. **History.** A test that both passed and failed on the same code is nondeterministic by definition. History comes from passing several runs (each argument is one run) *or* from rerun data inside a single run: Maven Surefire `<flakyFailure>`/`<rerunFailure>` and TestNG retried invocations.
2. **Signatures.** 16 built-in rules recognise common failure shapes: Selenium stale/intercepted/not-interactable elements, timeouts, connection refused, DNS, 5xx, OOM/disk/file handles, driver/browser session errors, port collisions, assertions, null dereferences and more. Rules look at the failure message and `Caused by:` lines, not every stack frame.

A failure message that changes between runs is itself a flaky signal; one that is identical in every run leans towards a real bug, even if it is a timeout. Every verdict comes with a confidence score and the reasons behind it, so you can see *why*. The rules live in [`rules.py`](src/flaky_doctor/rules.py) and are easy to extend.

## Usage

```text
flaky-doctor RUN [RUN ...] [options]

RUN                    a report file, a directory, or a quoted glob ('build/**/TEST-*.xml')
-f, --format           text | markdown | json | github        (default: text)
-o, --output FILE      write the report to a file
--fail-on VERDICTS     comma list that sets exit code 1, or 'none' (default: real-bug)
--min-confidence N     hide diagnoses below N (0-1)
--llm                  add Claude explanations and fixes (needs ANTHROPIC_API_KEY)
--llm-max N            max failures sent to the LLM (default: 10)
--model ID             Anthropic model id (or set FLAKY_DOCTOR_MODEL)
```

Exit codes: `0` nothing in `--fail-on`, `1` at least one matching verdict, `2` usage error or no reports found.

**Supported reports:** JUnit XML from Maven Surefire/Failsafe, Gradle, pytest (`--junitxml`), Jest (`jest-junit`) and anything else that writes `<testsuite>`/`<testcase>`, plus TestNG `testng-results.xml`. If a directory contains both TestNG and its JUnit copies, the TestNG file is used so tests aren't double-counted.

## GitHub Action

Annotates the run and writes a summary table to the job page.

```yaml
- name: Run tests
  run: mvn -B test -Dsurefire.rerunFailingTestsCount=2
  continue-on-error: true

- uses: vinayravuri-tech/flaky-test-doctor@v0.1.0
  with:
    reports: target/surefire-reports
    fail-on: real-bug          # flaky tests warn, real bugs fail the build
```

Inputs: `reports`, `fail-on`, `min-confidence`, `llm`, `anthropic-api-key`, `python-version`.
Tip: with Surefire's `rerunFailingTestsCount` (or a TestNG retry analyzer) a single run is enough to catch flakiness.

## Optional: LLM explanations

```bash
export ANTHROPIC_API_KEY=...
flaky-doctor run1 run2 run3 --llm
```

Each failing test's message and a truncated stack trace (≤ 40 lines) are sent to the Anthropic API to get a plain-English explanation and a suggested fix. The heuristic verdict is never overwritten; if the model disagrees, that is shown as a note. **Don't use `--llm` on reports that contain secrets or data you can't send to a third-party API.**

## Output formats

- `text`: coloured terminal table (respects `NO_COLOR`)
- `markdown`: table plus collapsible details, ready for a PR comment
- `json`: machine-readable, for dashboards or your own tooling
- `github`: workflow annotations + `$GITHUB_STEP_SUMMARY`

## Roadmap

- [ ] Persist history across CI runs (flakiness rate per test over time)
- [ ] More frameworks: NUnit/xUnit, Go `go test -json`, Playwright
- [ ] Quarantine list output for test runners
- [ ] Publish to PyPI

Ideas and misclassified examples are very welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © Vinay Ravuri
