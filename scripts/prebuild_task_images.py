#!/usr/bin/env python3
"""Prebuild Harbor task images, then optionally pin them.

Family tasks `FROM ccw/<family>:latest`. This script builds those family images
first (parents before children), then builds each task Dockerfile and tags
`ccw/<task>:latest`. With `--pin`, that tag is written to
`[environment].docker_image` so Harbor does not rebuild the task during a run.

Tasks that still `RUN uv python install` do not receive Harbor's build-time
env. For those, the host build injects `UV_PYTHON_INSTALL_MIRROR` when a local
mirror is present. Proxy is never assumed: `--proxy`, `CCW_BUILD_PROXY`, or
the process `https_proxy`/`http_proxy`; otherwise the build uses the direct network.

Examples:
  uv run prebuild --pin
  uv run prebuild --tasks 109,138,198 --pin
  uv run prebuild --unpin-only --tasks 109,138,198

A one-off subset passed with -s is a local file. Do not commit it to main.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

# Tasks known to rebuild CPython from GitHub or otherwise thrash under concurrency.
# Heavy / flaky under Harbor concurrent build: uv-managed CPython, big conda, known deadlines.
DEFAULT_TASK_NUMBERS = (
    42,
    60,
    91,
    109,
    111,
    112,
    113,
    121,
    122,
    138,
    140,
    141,
    142,
    143,
    194,
    195,
    196,
    197,
    198,
    199,
    200,
    201,
    202,
    203,
    204,
    205,
    206,
    207,
    208,
    209,
    210,
    211,
    212,
    213,
    214,
    215,
    240,
    241,
    242,
    243,
    244,
    245,
)

PREBUILD_PREFIX = "ccw/"
FAMILY_REF_RE = re.compile(r"\bccw/([a-z0-9-]+):")
ANY_DOCKER_IMAGE_RE = re.compile(r"(?m)^docker_image\s*=\s*.*$")
CCW_DOCKER_IMAGE_RE = re.compile(r'(?m)^docker_image\s*=\s*"ccw(?:-prebuild)?/[^"]*"\s*\n?')


def project_root() -> Path:
    for path in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (path / "pyproject.toml").is_file() and (path / "scripts").is_dir():
            return path
    raise SystemExit("Run from within the comp-chem-world repository.")


def task_dir_name(task_number: int) -> str:
    return f"{task_number:03d}-task{task_number:03d}"


def prebuild_tag(task_dirname: str) -> str:
    return f"{PREBUILD_PREFIX}{task_dirname}:latest"


def parse_task_dirs(raw: str) -> list[str]:
    """Accept comma-separated task numbers (109) and/or directory names (000-hello)."""
    out: list[str] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if re.fullmatch(r"\d+", part):
            out.append(task_dir_name(int(part, 10)))
        else:
            out.append(Path(part).name)
    if not out:
        raise SystemExit("--tasks produced an empty list")
    return out


def task_dirs_from_config(root: Path, config: Path) -> list[str]:
    scripts = root / "scripts"
    sys.path.insert(0, str(scripts))
    from task_config_paths import task_prefixes_from_config

    path = config if config.is_absolute() else root / config
    prefixes = task_prefixes_from_config(path)
    dirs: list[str] = []
    for prefix in prefixes:
        name = Path(prefix).name
        task_root = root / "tasks" / name
        if not (task_root / "environment" / "Dockerfile").is_file():
            print(f"SKIP {name} (no Dockerfile)", flush=True)
            continue
        dirs.append(name)
    return dirs


def families_for_tasks(root: Path, task_dirs: Sequence[str]) -> list[str]:
    names: list[str] = []
    for dirname in task_dirs:
        dockerfile = root / "tasks" / dirname / "environment" / "Dockerfile"
        if not dockerfile.is_file():
            continue
        for match in FAMILY_REF_RE.finditer(dockerfile.read_text(encoding="utf-8")):
            name = match.group(1)
            if name not in names:
                names.append(name)
    return names


def build_required_families(root: Path, task_dirs: Sequence[str], *, only_missing: bool) -> None:
    names = families_for_tasks(root, task_dirs)
    if not names:
        return
    command = [sys.executable, str(root / "images" / "families" / "build.py")]
    if only_missing:
        command.append("--only-missing")
    command.extend(names)
    print(f"family images: {', '.join(names)}", flush=True)
    subprocess.run(command, cwd=root, check=True)


def resolve_task_dirs(root: Path, args: argparse.Namespace) -> list[str]:
    if args.tasks and args.subset:
        raise SystemExit("Pass only one of --tasks / -s")
    if args.tasks:
        return parse_task_dirs(args.tasks)
    if args.subset:
        return task_dirs_from_config(root, args.subset)
    return [task_dir_name(n) for n in DEFAULT_TASK_NUMBERS]


def ensure_docker() -> None:
    if shutil.which("docker") is None:
        raise SystemExit("Docker is required.")
    subprocess.run(["docker", "info"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def mirror_has_archives(mirror_dir: Path) -> bool:
    if not mirror_dir.is_dir():
        return False
    return any(mirror_dir.glob("*/*.tar.gz")) or any(mirror_dir.glob("**/*.tar.gz"))


def start_mirror_server(mirror_dir: Path, port: int) -> subprocess.Popen[str] | None:
    if not mirror_has_archives(mirror_dir):
        return None
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "http.server",
            str(port),
            "--bind",
            "127.0.0.1",
            "--directory",
            str(mirror_dir),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )


def inject_mirror_dockerfile(src: Path, dest: Path) -> None:
    lines: list[str] = []
    inject = (
        "ARG UV_PYTHON_INSTALL_MIRROR\n"
        "ENV UV_PYTHON_INSTALL_MIRROR=${UV_PYTHON_INSTALL_MIRROR}\n"
    )
    for line in src.read_text(encoding="utf-8").splitlines(keepends=True):
        lines.append(line)
        if line.startswith("FROM "):
            lines.append(inject)
    dest.write_text("".join(lines), encoding="utf-8")


def pin_docker_image(task_toml: Path, image: str) -> None:
    text = task_toml.read_text(encoding="utf-8")
    line = f'docker_image = "{image}"'
    if ANY_DOCKER_IMAGE_RE.search(text):
        text = ANY_DOCKER_IMAGE_RE.sub(line, text)
    elif re.search(r"(?m)^\[environment\]\s*$", text):
        text = re.sub(
            r"(?m)^\[environment\]\s*$",
            f"[environment]\n{line}",
            text,
            count=1,
        )
    else:
        text = text.rstrip() + f"\n\n[environment]\n{line}\n"
    task_toml.write_text(text, encoding="utf-8")


def unpin_docker_image(task_toml: Path) -> bool:
    text = task_toml.read_text(encoding="utf-8")
    new, n = CCW_DOCKER_IMAGE_RE.subn("", text)
    if not n:
        return False
    new = re.sub(r"\n{3,}", "\n\n", new)
    task_toml.write_text(new, encoding="utf-8")
    return True


def image_exists(image: str) -> bool:
    proc = subprocess.run(
        ["docker", "image", "inspect", image],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return proc.returncode == 0


def resolve_build_proxy(explicit: str | None = None) -> str | None:
    """Proxy for docker build: --proxy, else CCW_BUILD_PROXY, else http(s)_proxy. No hardcoded port."""
    for value in (
        explicit,
        os.environ.get("CCW_BUILD_PROXY"),
        os.environ.get("https_proxy"),
        os.environ.get("HTTPS_PROXY"),
        os.environ.get("http_proxy"),
        os.environ.get("HTTP_PROXY"),
        os.environ.get("ALL_PROXY"),
    ):
        if value and value.strip():
            return value.strip()
    return None


def build_one(
    root: Path,
    dirname: str,
    *,
    proxy: str | None,
    mirror_url: str | None,
    log: Path,
    only_missing: bool = False,
) -> bool:
    context = root / "tasks" / dirname / "environment"
    dockerfile = context / "Dockerfile"
    if not dockerfile.is_file():
        print(f"SKIP {dirname} (no Dockerfile)", flush=True)
        return True

    image = prebuild_tag(dirname)
    if only_missing and image_exists(image):
        print(f"HAVE {image}", flush=True)
        return True
    print(f"==== BUILD {dirname} -> {image} ====", flush=True)
    cmd = [
        "docker",
        "build",
        "--network=host",
        "--progress=plain",
        "--tag",
        image,
    ]
    if proxy:
        cmd.extend(
            [
                "--build-arg",
                f"http_proxy={proxy}",
                "--build-arg",
                f"https_proxy={proxy}",
                "--build-arg",
                f"HTTP_PROXY={proxy}",
                "--build-arg",
                f"HTTPS_PROXY={proxy}",
            ]
        )
    tmp_df: Path | None = None
    try:
        if mirror_url:
            tmp = tempfile.NamedTemporaryFile(
                prefix=f"ccw-df-{dirname}-",
                suffix=".Dockerfile",
                delete=False,
            )
            tmp_df = Path(tmp.name)
            tmp.close()
            inject_mirror_dockerfile(dockerfile, tmp_df)
            cmd.extend(
                [
                    "--build-arg",
                    f"UV_PYTHON_INSTALL_MIRROR={mirror_url}",
                    "-f",
                    str(tmp_df),
                ]
            )
        cmd.append(str(context))
        env = os.environ.copy()
        if proxy:
            env.update(
                {
                    "http_proxy": proxy,
                    "https_proxy": proxy,
                    "HTTP_PROXY": proxy,
                    "HTTPS_PROXY": proxy,
                    "ALL_PROXY": proxy,
                }
            )
        if mirror_url:
            env["UV_PYTHON_INSTALL_MIRROR"] = mirror_url
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n==== BUILD {dirname} {time.strftime('%Y-%m-%dT%H:%M:%S')} ====\n")
            fh.flush()
            proc = subprocess.run(cmd, cwd=root, env=env, stdout=fh, stderr=subprocess.STDOUT)
        ok = proc.returncode == 0
        print(("OK " if ok else "FAIL ") + dirname, flush=True)
        return ok
    finally:
        if tmp_df is not None:
            tmp_df.unlink(missing_ok=True)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="prebuild",
        description=(
            "Build required ccw/<family> images, then prebuild task images "
            "and optionally pin [environment].docker_image for Harbor."
        ),
    )
    parser.add_argument(
        "-s",
        "--subset",
        type=Path,
        metavar="CONFIG",
        help="Harbor job config; prebuild its tasks.path entries",
    )
    parser.add_argument(
        "--tasks",
        metavar="LIST",
        help=(
            "Comma-separated task numbers and/or directory names "
            "(e.g. 109,138,000-hello). Default: known heavy set"
        ),
    )
    parser.add_argument(
        "--pin",
        action="store_true",
        help="After a successful build, set task.toml docker_image to the prebuild tag",
    )
    parser.add_argument(
        "--unpin-only",
        action="store_true",
        help="Only remove ccw/<task> docker_image pins; do not build",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Do not docker build; with --pin, pin existing ccw/<task> tags",
    )
    parser.add_argument(
        "--only-missing",
        action="store_true",
        help="Skip docker build when ccw/<task>:latest already exists",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        help=(
            "HTTP(S) proxy for docker build. Default: CCW_BUILD_PROXY, else "
            "https_proxy/http_proxy from the environment; omit for direct network."
        ),
    )
    parser.add_argument(
        "--mirror-dir",
        type=Path,
        default=Path(os.environ.get("CCW_PYTHON_MIRROR_DIR", "/tmp/ccw-py-mirror")),
        help="Directory of python-build-standalone tarballs served to UV_PYTHON_INSTALL_MIRROR",
    )
    parser.add_argument(
        "--mirror-port",
        type=int,
        default=int(os.environ.get("CCW_PYTHON_MIRROR_PORT", "8765")),
        help="Port for the local python mirror HTTP server",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=Path(os.environ.get("CCW_PREBUILD_LOG", "/tmp/ccw-eval-logs/prebuild-task-images.log")),
        help="Append docker build logs here",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    root = project_root()
    task_dirs = resolve_task_dirs(root, args)
    args.log.parent.mkdir(parents=True, exist_ok=True)

    if args.unpin_only:
        cleared = 0
        for dirname in task_dirs:
            tom = root / "tasks" / dirname / "task.toml"
            if tom.is_file() and unpin_docker_image(tom):
                print(f"UNPIN {tom.relative_to(root)}", flush=True)
                cleared += 1
        print(f"DONE unpin cleared={cleared}/{len(task_dirs)}", flush=True)
        return 0

    if not args.skip_build:
        ensure_docker()
        build_required_families(root, task_dirs, only_missing=args.only_missing)

    proxy = resolve_build_proxy(args.proxy)
    mirror_proc: subprocess.Popen[str] | None = None
    mirror_url: str | None = None
    try:
        if not args.skip_build:
            if proxy:
                print(f"build proxy: {proxy}", flush=True)
            else:
                print("build proxy: (none; direct network)", flush=True)
            mirror_proc = start_mirror_server(args.mirror_dir, args.mirror_port)
            if mirror_proc is not None:
                time.sleep(0.4)
                mirror_url = f"http://127.0.0.1:{args.mirror_port}"
                print(f"python mirror: {mirror_url} (dir={args.mirror_dir})", flush=True)
            else:
                print(
                    f"python mirror missing under {args.mirror_dir}; "
                    "uv python install may hit the network",
                    flush=True,
                )

        print(f"prebuild targets: {len(task_dirs)}", flush=True)
        ok = fail = 0
        for dirname in task_dirs:
            image = prebuild_tag(dirname)
            tom = root / "tasks" / dirname / "task.toml"
            if args.skip_build:
                built = image_exists(image) if args.pin else True
                if args.pin and not built:
                    print(f"MISS {image} (cannot pin)", flush=True)
            else:
                built = build_one(
                    root,
                    dirname,
                    proxy=proxy,
                    mirror_url=mirror_url,
                    log=args.log,
                    only_missing=args.only_missing,
                )
            if built:
                ok += 1
                if args.pin and tom.is_file():
                    pin_docker_image(tom, image)
                    print(f"PIN {tom.relative_to(root)} -> {image}", flush=True)
            else:
                fail += 1
        print(f"DONE ok={ok} fail={fail} pin={args.pin}", flush=True)
        return 0 if fail == 0 else 1
    finally:
        if mirror_proc is not None and mirror_proc.poll() is None:
            mirror_proc.terminate()
            try:
                mirror_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                mirror_proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
