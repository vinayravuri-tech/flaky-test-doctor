from __future__ import annotations

import argparse
import os
import sys

from . import __version__, analyze, llm, parsers, report
from .models import Verdict

EXIT_OK, EXIT_FAILING, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="flaky-doctor",
        description="Diagnose failing tests from JUnit/TestNG XML: flaky, environment, or real bug.",
        epilog="Each RUN is one CI run: a report file, a directory, or a quoted glob like 'target/**/*.xml'. "
               "Pass several runs of the same commit to detect flakiness from history.",
    )
    p.add_argument("runs", nargs="+", metavar="RUN")
    p.add_argument("-f", "--format", choices=["text", "markdown", "json", "github"], default="text")
    p.add_argument("-o", "--output", help="write the report to a file instead of stdout")
    p.add_argument("--fail-on", default="real-bug",
                   help="comma-separated verdicts that make the exit code 1, or 'none' (default: real-bug)")
    p.add_argument("--min-confidence", type=float, default=0.0, help="hide diagnoses below this confidence")
    p.add_argument("--llm", action="store_true", help="explain failures with Claude (needs ANTHROPIC_API_KEY)")
    p.add_argument("--llm-max", type=int, default=10, help="max failures to send to the LLM (default 10)")
    p.add_argument("--model", default=llm.DEFAULT_MODEL, help="Anthropic model id for --llm")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("-q", "--quiet", action="store_true", help="suppress warnings")
    p.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _fail_on(value: str) -> set[Verdict]:
    if value.strip().lower() == "none":
        return set()
    out = set()
    for part in value.split(","):
        part = part.strip().lower()
        if part:
            out.add(Verdict(part))
    return out


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        fail_on = _fail_on(args.fail_on)
    except ValueError:
        print(f"flaky-doctor: invalid --fail-on value: {args.fail_on}", file=sys.stderr)
        return EXIT_USAGE

    results, warnings, runs = parsers.load_runs(args.runs)
    if not results:
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        print("flaky-doctor: no test results found", file=sys.stderr)
        return EXIT_USAGE

    diags = [d for d in analyze.diagnose(results) if d.confidence >= args.min_confidence]
    if args.llm and diags:
        warnings += llm.enrich(diags, max_items=args.llm_max, model=args.model)
    summary = analyze.summarize(results, diags, runs)

    use_color = (args.format == "text" and not args.output and not args.no_color
                 and sys.stdout.isatty() and "NO_COLOR" not in os.environ)
    rendered = {
        "text": lambda: report.text(diags, summary, color=use_color),
        "markdown": lambda: report.markdown(diags, summary),
        "json": lambda: report.as_json(diags, summary),
        "github": lambda: report.github(diags, summary),
    }[args.format]()

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(rendered.rstrip("\n") + "\n")
    else:
        try:
            print(rendered)
            sys.stdout.flush()
        except BrokenPipeError:  # e.g. piped into `head`
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())

    if not args.quiet:
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)

    return EXIT_FAILING if any(d.verdict in fail_on for d in diags) else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
