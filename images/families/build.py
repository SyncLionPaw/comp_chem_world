#!/usr/bin/env python3
import argparse
import hashlib
import os
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FAMILIES_DIR = ROOT / "images" / "families"


def available_families() -> list[str]:
    return sorted(path.parent.name for path in FAMILIES_DIR.glob("*/family.toml"))


def load_family(name: str) -> dict:
    path = FAMILIES_DIR / name / "family.toml"
    if not path.is_file():
        raise SystemExit(f"unknown family: {name}")
    with path.open("rb") as stream:
        return tomllib.load(stream)


def check_family(name: str) -> dict:
    config = load_family(name)
    context = ROOT / config["context"]
    dockerfile = FAMILIES_DIR / name / "Dockerfile"
    if not context.is_dir():
        raise SystemExit(f"{name}: missing build context {context}")
    if not dockerfile.is_file():
        raise SystemExit(f"{name}: missing {dockerfile}")
    for dependency in config.get("dependency_files", []):
        digests = {}
        for task in config["tasks"]:
            path = ROOT / "tasks" / task / dependency
            if not path.is_file():
                raise SystemExit(f"{name}: missing dependency file {path}; restore task inputs first")
            digests[task] = hashlib.sha256(path.read_bytes()).hexdigest()
        if len(set(digests.values())) != 1:
            raise SystemExit(f"{name}: dependency mismatch for {dependency}: {digests}")
    for dependency in config.get("dependency_superset_files", []):
        reference_path = context.parent / dependency
        if not reference_path.is_file():
            raise SystemExit(f"{name}: missing dependency file {reference_path}; restore task inputs first")
        reference = set(reference_path.read_text().splitlines())
        for task in config["tasks"]:
            path = ROOT / "tasks" / task / dependency
            if not path.is_file():
                raise SystemExit(f"{name}: missing dependency file {path}; restore task inputs first")
            missing = set(path.read_text().splitlines()) - reference
            if missing:
                raise SystemExit(f"{name}: {path} has {len(missing)} entries outside the reference superset")
    print(f"OK {name}: {len(config['tasks'])} tasks, context={config['context']}")
    return config


def build_family(name: str) -> None:
    config = check_family(name)
    command = [
        "docker",
        "build",
        "--network=host",
        "-f",
        str(FAMILIES_DIR / name / "Dockerfile"),
        "-t",
        config["image"],
    ]
    proxy = os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY")
    if proxy:
        https_proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or proxy
        command.extend(
            [
                "--build-arg",
                f"HTTP_PROXY={proxy}",
                "--build-arg",
                f"HTTPS_PROXY={https_proxy}",
                "--build-arg",
                f"http_proxy={proxy}",
                "--build-arg",
                f"https_proxy={https_proxy}",
            ]
        )
    command.append(str(ROOT / config["context"]))
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and build shared task-family images")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("families", nargs="*")
    args = parser.parse_args()
    available = available_families()
    if args.list:
        for name in available:
            config = load_family(name)
            print(f"{name}: {config['image']} ({len(config['tasks'])} tasks)")
        return
    selected = args.families or (available if args.check_only else [])
    if not selected:
        parser.error("specify at least one family, or use --check-only / --list")
    for name in selected:
        if args.check_only:
            check_family(name)
        else:
            build_family(name)


if __name__ == "__main__":
    main()
