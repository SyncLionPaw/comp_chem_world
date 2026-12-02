#!/usr/bin/env python3
import argparse
import hashlib
import os
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FAMILIES_DIR = ROOT / "images" / "families"
FAMILY_IMAGE_RE = re.compile(r"\bccw/([a-z0-9-]+):")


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


def family_dependencies(name: str) -> list[str]:
    text = (FAMILIES_DIR / name / "Dockerfile").read_text(encoding="utf-8")
    deps: list[str] = []
    for match in FAMILY_IMAGE_RE.finditer(text):
        dep = match.group(1)
        if dep == name or dep in deps:
            continue
        if not (FAMILIES_DIR / dep / "family.toml").is_file():
            raise SystemExit(f"{name}: Dockerfile references unknown family image ccw/{dep}")
        deps.append(dep)
    return deps


def build_order(names: list[str]) -> list[str]:
    ordered: list[str] = []
    visiting: set[str] = set()

    def visit(name: str) -> None:
        if name in ordered:
            return
        if name in visiting:
            raise SystemExit(f"family image cycle at {name}")
        visiting.add(name)
        load_family(name)
        for dep in family_dependencies(name):
            visit(dep)
        visiting.remove(name)
        ordered.append(name)

    for name in names:
        visit(name)
    return ordered


def image_exists(image: str) -> bool:
    proc = subprocess.run(
        ["docker", "image", "inspect", image],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return proc.returncode == 0


def build_family(name: str, *, only_missing: bool = False) -> None:
    config = check_family(name)
    if only_missing and image_exists(config["image"]):
        print(f"HAVE {config['image']}")
        return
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
    parser.add_argument(
        "--only-missing",
        action="store_true",
        help="Skip docker build when the family tag already exists",
    )
    parser.add_argument("families", nargs="*")
    args = parser.parse_args()
    available = available_families()
    if args.list:
        for name in build_order(available):
            config = load_family(name)
            print(f"{name}: {config['image']} ({len(config['tasks'])} tasks)")
        return
    selected = list(args.families) or available
    if args.check_only:
        for name in selected:
            check_family(name)
        return
    for name in build_order(selected):
        build_family(name, only_missing=args.only_missing)


if __name__ == "__main__":
    main()
