# Contributing

Thanks for helping! The highest-value contributions are **new failure signatures** and **real-world reports that get misclassified**.

## Setup

```bash
git clone https://github.com/vinayravuri-tech/flaky-test-doctor && cd flaky-test-doctor
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q && ruff check .
```

## Adding a failure signature

1. Add a `Rule` to `src/flaky_doctor/rules.py` with a name, regex, verdict, weight and a one-line hint.
2. Add a test in `tests/test_analyze.py` using a real (anonymised) failure message.
3. Keep weights relative: strong, unambiguous signatures ≈ 2.5–3.0; ambiguous ones ≈ 1.0.

## Reporting a misclassification

Open an issue with the anonymised failure message, the verdict you got, and the verdict you expected.
Please strip hostnames, tokens and customer data from stack traces first.
