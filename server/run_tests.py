#!/usr/bin/env python3
"""Parallel test runner for server/tests using Python stdlib ProcessPoolExecutor."""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import io
import os
import sys
import time
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
DEFAULT_TESTS_DIR = SERVER_DIR / "tests"

# Slowest test modules/classes first (LPT scheduling) so long workers start at t=0.
PRIORITY_PREFIXES = (
    "test_next_bench.",
    "test_p2p_execution.",
    "test_send_ui_execution.",
    "test_sender_execution.",
    "test_control_execution.",
    "test_next_overlap.",
    "test_next_direct.",
    "test_classic_uart_reply.",
    "test_next_uartzx.",
    "test_next_multifile_batch.",
    "test_shrink_ui.",
    "test_speed_chart.",
    "test_compression_execution.",
    "test_next_send_dialog.",
)

SPLIT_CLASS_THRESHOLD = 4


def _priority_rank(label: str) -> int:
    for idx, prefix in enumerate(PRIORITY_PREFIXES):
        if label.startswith(prefix):
            return idx
    return len(PRIORITY_PREFIXES)


def _iter_test_cases(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_test_cases(item)
        else:
            yield item


def discover_units(
    start_dir: Path,
    pattern: str = "test_*.py",
    name_filter: str | None = None,
) -> tuple[list[tuple[str, list[str]]], list[unittest.TestCase]]:
    """Discover tests like `unittest discover`, returning runnable units + loader errors."""
    start_str = str(start_dir)
    if start_str not in sys.path:
        sys.path.insert(0, start_str)
    suite = unittest.TestLoader().discover(start_str, pattern=pattern)

    grouped: dict[tuple[str, str], list[unittest.TestCase]] = {}
    import_failures: list[unittest.TestCase] = []
    needle = name_filter.lower() if name_filter else None

    for item in _iter_test_cases(suite):
        if type(item).__name__ == "_FailedTest":
            import_failures.append(item)
            continue
        test_id = item.id()
        if needle and needle not in test_id.lower():
            continue
        key = (item.__class__.__module__, item.__class__.__qualname__)
        grouped.setdefault(key, []).append(item)

    units: list[tuple[str, list[str]]] = []
    for (mod, cls_name), cases in grouped.items():
        if len(cases) <= SPLIT_CLASS_THRESHOLD:
            units.append((f"{mod}.{cls_name}", [c.id() for c in cases]))
        else:
            for case in cases:
                units.append((case.id(), [case.id()]))

    units.sort(key=lambda unit: (_priority_rank(unit[0]), unit[0]))
    return units, import_failures


def _run_unit(start_dir_str: str, label: str, test_ids: list[str]) -> dict:
    """Execute one class- or method-level test unit in an isolated worker."""
    if start_dir_str not in sys.path:
        sys.path.insert(0, start_dir_str)
    buf = io.StringIO()
    start = time.perf_counter()
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromNames(test_ids)
    result = unittest.TestResult()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        suite.run(result)
    elapsed = time.perf_counter() - start
    has_problems = bool(result.failures or result.errors or result.unexpectedSuccesses)
    return {
        "label": label,
        "tests_run": result.testsRun,
        "elapsed": elapsed,
        "failures": [(str(test), tb) for test, tb in result.failures],
        "errors": [(str(test), tb) for test, tb in result.errors],
        "skipped": [(str(test), reason) for test, reason in result.skipped],
        "expected_failures": len(result.expectedFailures),
        "unexpected_successes": [str(test) for test in result.unexpectedSuccesses],
        "output": buf.getvalue() if has_problems else "",
    }


def _status_tag(res: dict) -> str:
    if res["errors"]:
        return "ERROR"
    if res["failures"]:
        return "FAIL"
    if res["unexpected_successes"]:
        return "UNEXPECTED_SUCCESS"
    if res["skipped"] and res["tests_run"] == 0:
        return f"skipped {res['skipped'][0][1]!r}"
    if res["skipped"]:
        return f"ok (skipped={len(res['skipped'])})"
    return "ok"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run BridgeZX server tests in parallel.")
    parser.add_argument(
        "-j", "--workers", type=int, default=os.cpu_count() or 1,
        help="Number of worker processes (default: CPU count)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Print each finished unit")
    parser.add_argument("-k", "--filter", default=None, help="Case-insensitive substring filter")
    parser.add_argument("--pattern", default="test_*.py", help="Test filename glob pattern")
    parser.add_argument(
        "--start-dir", type=Path, default=DEFAULT_TESTS_DIR,
        help="Directory to discover tests in",
    )
    args = parser.parse_args(argv)

    start_dir = args.start_dir.resolve()
    start_str = str(start_dir)
    wall_start = time.perf_counter()
    units, import_failures = discover_units(start_dir, pattern=args.pattern, name_filter=args.filter)

    failure_details: list[tuple[str, str, str]] = []
    error_details: list[tuple[str, str, str]] = []
    unexpected_details: list[str] = []
    total_run = 0
    total_skipped = 0
    total_expected_failures = 0
    timings: list[tuple[float, str]] = []

    if import_failures:
        imp_res = unittest.TestResult()
        unittest.TestSuite(import_failures).run(imp_res)
        total_run += imp_res.testsRun
        for test, tb in imp_res.errors:
            error_details.append((str(test), tb, ""))
        for test, tb in imp_res.failures:
            failure_details.append((str(test), tb, ""))

    workers = max(1, min(args.workers, max(1, len(units))))
    if not args.verbose:
        print(
            f"Running {len(units)} test units across {workers} workers...",
            flush=True,
        )

    def handle_result(res: dict, done_idx: int) -> None:
        nonlocal total_run, total_skipped, total_expected_failures
        total_run += res["tests_run"]
        total_skipped += len(res["skipped"])
        total_expected_failures += res["expected_failures"]
        timings.append((res["elapsed"], res["label"]))
        for test_name, tb in res["failures"]:
            failure_details.append((test_name, tb, res["output"]))
        for test_name, tb in res["errors"]:
            error_details.append((test_name, tb, res["output"]))
        unexpected_details.extend(res["unexpected_successes"])
        if args.verbose:
            print(
                f"[{done_idx}/{len(units)}] {res['label']} ... "
                f"{_status_tag(res)} ({res['elapsed']:.2f}s)",
                flush=True,
            )

    if workers <= 1 or len(units) <= 1:
        for idx, (label, test_ids) in enumerate(units, 1):
            handle_result(_run_unit(start_str, label, test_ids), idx)
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_run_unit, start_str, label, test_ids): label
                for label, test_ids in units
            }
            for idx, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                handle_result(fut.result(), idx)

    wall_elapsed = time.perf_counter() - wall_start

    for kind, items in (("ERROR", error_details), ("FAIL", failure_details)):
        for test_name, tb, captured in items:
            print("=" * 70)
            print(f"{kind}: {test_name}")
            print("-" * 70)
            print(tb.rstrip())
            if captured.strip():
                print("--- captured stdout/stderr ---")
                print(captured.rstrip())

    for test_name in unexpected_details:
        print("=" * 70)
        print(f"UNEXPECTED SUCCESS: {test_name}")

    if timings:
        print("\nSlowest units:")
        for secs, label in sorted(timings, reverse=True)[:10]:
            print(f"  {secs:6.2f}s  {label}")

    print("-" * 70)
    print(f"Ran {total_run} tests in {wall_elapsed:.3f}s")

    notes = []
    if total_skipped:
        notes.append(f"skipped={total_skipped}")
    if total_expected_failures:
        notes.append(f"expected failures={total_expected_failures}")

    problems = []
    if failure_details:
        problems.append(f"failures={len(failure_details)}")
    if error_details:
        problems.append(f"errors={len(error_details)}")
    if unexpected_details:
        problems.append(f"unexpected successes={len(unexpected_details)}")

    if problems or (args.filter is None and total_run == 0 and total_skipped == 0):
        summary = ", ".join(problems + notes) or "no tests executed"
        print(f"\nFAILED ({summary})")
        return 1

    suffix = f" ({', '.join(notes)})" if notes else ""
    print(f"\nOK{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
