"""
Tiny dual-mode test runner.

These tests run two ways with no extra setup:

* ``python -m pytest tests/`` — if pytest is installed, the ``test_*``
  functions are collected and run normally.
* ``python tests/test_smoke.py`` — with no pytest available, each file's
  ``__main__`` block calls ``run_module(globals())`` to execute its
  ``test_*`` functions directly, printing PASS / FAIL / SKIP.

Skips work in both modes: call ``skip(reason)`` — under pytest it raises
``pytest.skip``; as a plain script it raises ``Skip`` which the runner
reports as SKIP rather than a failure.
"""
from __future__ import annotations

import importlib.util
import sys
import traceback


class Skip(Exception):
    """Raised to skip a test when run as a plain script (no pytest)."""


def skip(reason: str):
    """Skip the current test in either run mode."""
    if importlib.util.find_spec("pytest") is not None:
        import pytest
        pytest.skip(reason)
    raise Skip(reason)


def have(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def run_module(namespace: dict) -> int:
    """Run every ``test_*`` callable in ``namespace`` in definition order.

    Returns a process exit code (0 = all passed/skipped, 1 = a failure).
    """
    tests = [
        v for k, v in namespace.items()
        if k.startswith("test_") and callable(v)
    ]
    failed = 0
    skipped = 0
    for fn in tests:
        try:
            fn()
        except Skip as exc:
            skipped += 1
            print(f"SKIP {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001 - report and continue
            failed += 1
            print(f"FAIL {fn.__name__}: {exc}")
            traceback.print_exc()
        else:
            print(f"PASS {fn.__name__}")
    passed = len(tests) - failed - skipped
    print(f"\n{passed} passed, {skipped} skipped, {failed} failed")
    return 1 if failed else 0


def main(namespace: dict) -> None:
    sys.exit(run_module(namespace))
