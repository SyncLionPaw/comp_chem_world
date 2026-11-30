#!/usr/bin/env python3
"""After numeric grading, always emit structure+science dual rewards."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dual_score import apply_dual_score


def main() -> int:
    logs = Path(os.environ.get("LOGS", "/logs/verifier"))
    app = Path(os.environ.get("APP", "/app"))
    tests = Path(os.environ.get("TESTS", "/tests"))
    report_path = logs / "verification.json"
    if not report_path.is_file():
        return 2
    diagnostic = json.loads(report_path.read_text(encoding="utf-8"))
    status = diagnostic.get("status")
    if status not in {"PASS", "FAIL"}:
        return 2 if status not in {None, "REVIEW_REQUIRED"} else 0
    structure = 1.0 if status == "PASS" else 0.0
    report = apply_dual_score(app, tests, logs, structure=structure, diagnostic=diagnostic)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        message = str(exc)
        if "API_KEY" in message or "required for LLM" in message:
            logs = Path(os.environ.get("LOGS", "/logs/verifier"))
            logs.mkdir(parents=True, exist_ok=True)
            payload = {"status": "INFRA_ERROR", "error": message, "reward": None}
            (logs / "verification.json").write_text(
                json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            (logs / "reward.txt").unlink(missing_ok=True)
            (logs / "reward.json").write_text(
                json.dumps({"infra_error": 1, "reward": None}) + "\n", encoding="utf-8"
            )
            print(json.dumps(payload, ensure_ascii=False))
            raise SystemExit(2)
        raise
