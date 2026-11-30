"""RewardKit dual scoring: structure (0/1) + science (0..1) -> reward.json."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def resolve_judge_file(app: Path, path_str: str) -> Path:
    raw = Path(path_str)
    if raw.is_absolute():
        try:
            return app / raw.relative_to("/app")
        except ValueError:
            return raw
    return app / raw


def materialize_judge_dir(tests: Path, app: Path, dest: Path) -> Path:
    src_toml = tests / "llm_judge" / "judge.toml"
    text = src_toml.read_text(encoding="utf-8")
    match = re.search(r"^files = (\[.*\])$", text, flags=re.M)
    if not match:
        raise RuntimeError("llm_judge/judge.toml is missing a files = [...] entry")
    files = json.loads(match.group(1))
    if not isinstance(files, list) or not all(isinstance(x, str) for x in files):
        raise RuntimeError("llm_judge/judge.toml files entry must be a string array")
    resolved = [str(resolve_judge_file(app, item).resolve()) for item in files]
    rewritten = text[: match.start(1)] + json.dumps(resolved) + text[match.end(1) :]
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "judge.toml").write_text(rewritten, encoding="utf-8")
    return dest


def rewardkit_bin() -> list[str]:
    local = shutil.which("rewardkit")
    if local:
        return [local]
    uvx = shutil.which("uvx")
    if not uvx:
        raise RuntimeError("neither rewardkit nor uvx is available in the verifier environment")
    return [
        uvx,
        "--python",
        ">=3.12,<3.14",
        "--from",
        "harbor-rewardkit==0.2.*",
        "rewardkit",
    ]


def judge_credentials() -> tuple[str, str, str]:
    key = (
        os.environ.get("REWARDKIT_API_KEY", "").strip()
        or os.environ.get("ANTHROPIC_API_KEY", "").strip()
        or os.environ.get("BENCH07_REVIEW_API_KEY", "").strip()
        or os.environ.get("API_KEY", "").strip()
    )
    base = (
        os.environ.get("REWARDKIT_BASE_URL", "").strip()
        or os.environ.get("ANTHROPIC_BASE_URL", "").strip()
        or os.environ.get("BENCH07_REVIEW_BASE_URL", "").strip()
        or os.environ.get("BASE_URL", "").strip()
    )
    model = (
        os.environ.get("REWARDKIT_JUDGE", "").strip()
        or os.environ.get("BENCH07_REVIEW_MODEL", "").strip()
    )
    return key, base, model


def run_llm_judge(app: Path, tests: Path, logs: Path) -> dict:
    key, base, model = judge_credentials()
    if not key:
        raise RuntimeError(
            "REWARDKIT_API_KEY (or ANTHROPIC_API_KEY / BENCH07_REVIEW_API_KEY / API_KEY fallback) "
            "is required for LLM scientific review; no review request was made"
        )
    logs.mkdir(parents=True, exist_ok=True)
    out = logs / "llm-judge-reward.json"
    timeout = int(os.environ.get("LLM_JUDGE_TIMEOUT_SEC", "900"))
    env = os.environ.copy()
    env["ANTHROPIC_API_KEY"] = key
    if base:
        env["ANTHROPIC_BASE_URL"] = base
        env["ANTHROPIC_API_BASE"] = base
    else:
        env.pop("ANTHROPIC_BASE_URL", None)
        env.pop("ANTHROPIC_API_BASE", None)
    with tempfile.TemporaryDirectory(prefix="llm-judge-") as tmp:
        judge_dir = materialize_judge_dir(tests, app, Path(tmp))
        cmd = [
            *rewardkit_bin(),
            str(judge_dir),
            "--workspace",
            str(app),
            "--output",
            str(out),
        ]
        if model:
            cmd.extend(["--judge", model])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-4000:]
        raise RuntimeError(f"rewardkit failed (exit {proc.returncode}): {detail or 'no output'}")
    if not out.is_file():
        raise RuntimeError("rewardkit exited 0 but did not write llm-judge-reward.json")
    scores = json.loads(out.read_text(encoding="utf-8"))
    if not isinstance(scores, dict) or not scores:
        raise RuntimeError(f"rewardkit returned unexpected scores: {scores!r}")
    details = None
    for candidate in (
        out.with_name("reward-details.json"),
        out.with_name("llm-judge-reward-details.json"),
        logs / "reward-details.json",
    ):
        if candidate.is_file():
            try:
                details = json.loads(candidate.read_text(encoding="utf-8"))
            except Exception:
                details = {"raw_path": candidate.as_posix()}
            break
    return {
        "scores": scores,
        "details": details,
        "stdout_tail": (proc.stdout or "")[-2000:],
        "stderr_tail": (proc.stderr or "")[-2000:],
    }


def judge_score(scores: dict) -> float:
    if "judge" in scores:
        value = scores["judge"]
    elif "reward" in scores:
        value = scores["reward"]
    elif len(scores) == 1:
        value = next(iter(scores.values()))
    else:
        raise RuntimeError(f"rewardkit returned ambiguous scores: {scores!r}")
    if not isinstance(value, (int, float)):
        raise RuntimeError(f"rewardkit score is not numeric: {value!r}")
    score = float(value)
    if score < -1e-9 or score > 1.0 + 1e-9:
        raise RuntimeError(f"rewardkit score out of range: {score}")
    return min(1.0, max(0.0, score))


def write_dual_rewards(logs: Path, rewards: dict) -> None:
    payload = {}
    for key, value in rewards.items():
        if not isinstance(key, str) or not isinstance(value, (int, float)):
            raise RuntimeError(f"invalid multi-reward entry: {key!r}={value!r}")
        score = float(value)
        if score < -1e-9 or score > 1.0 + 1e-9:
            raise RuntimeError(f"multi-reward {key!r} out of range: {score}")
        payload[key] = min(1.0, max(0.0, score))
    (logs / "reward.txt").unlink(missing_ok=True)
    (logs / "reward.json").write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )


def apply_dual_score(
    app: Path,
    tests: Path,
    logs: Path,
    *,
    structure: float,
    diagnostic: dict | None = None,
) -> dict:
    """Always run science judge; write rewards={structure, science}."""
    structure_score = 1.0 if float(structure) >= 0.999 else 0.0
    try:
        judge = run_llm_judge(app, tests, logs)
        science = judge_score(judge["scores"])
        scientific_review = {
            "reviewer": "harbor-rewardkit-llm-judge",
            "mode": "rubric-weighted-mean",
            "partial_credit": True,
            "scores": judge["scores"],
            "details": judge["details"],
        }
    except RuntimeError as exc:
        message = str(exc)
        if "API_KEY" in message or "required for LLM" in message:
            raise
        science = 0.0
        scientific_review = {
            "reviewer": "harbor-rewardkit-llm-judge",
            "mode": "rubric-weighted-mean",
            "partial_credit": True,
            "error": message,
            "scores": None,
            "details": None,
        }
    rewards = {"structure": structure_score, "science": science}
    report = dict(diagnostic or {})
    report.update(
        {
            "status": "PASS",
            "rewards": rewards,
            "reward_status": "AWARDED",
            "grading_route": "dual-structure-science-rewardkit",
            "scientific_review": scientific_review,
            "diagnostic_status": (diagnostic or {}).get("status"),
        }
    )
    report.pop("reward", None)
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    write_dual_rewards(logs, rewards)
    return report
