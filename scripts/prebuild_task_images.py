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

import yaml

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
CCW_DOCKER_IMAGE_RE = re.compile(
    r'(?m)^docker_image\s*=\s*"[^"]*ccw/(?:[^"]*)"\s*\n?'
)


def project_root() -> Path:
    for path in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (path / "pyproject.toml").is_file() and (path / "scripts").is_dir():
            return path
    raise SystemExit("Run from within the comp-chem-world repository.")


def task_dir_name(task_number: int) -> str:
    return f"{task_number:03d}-task{task_number:03d}"


def prebuild_tag(task_dirname: str) -> str:
    return f"{PREBUILD_PREFIX}{task_dirname}:latest"


def verifier_tag(task_dirname: str) -> str:
    return f"{PREBUILD_PREFIX}{task_dirname}-verifier:latest"


def verifier_build_spec(task_dir: Path) -> tuple[Path, Path] | None:
    """Context and Dockerfile for a task's separate verifier image.

    Harbor builds a separate verifier from the task's tests directory, or from
    docker-compose.yaml when that file is present. This returns the same pair so
    a prebuilt image matches what Harbor would have built. ``None`` means the
    verifier reuses the candidate image and only needs the tests added.
    """
    tests = task_dir / "tests"
    compose = tests / "docker-compose.yaml"
    if compose.is_file():
        spec = yaml.safe_load(compose.read_text(encoding="utf-8")) or {}
        main = (spec.get("services") or {}).get("main") or {}
        build = main.get("build") or {}
        context = (tests / str(build.get("context", "."))).resolve()
        dockerfile = build.get("dockerfile")
        path = (context / dockerfile).resolve() if dockerfile else context / "Dockerfile"
        if path.is_file():
            return (context, path)
        # No Dockerfile: the compose file only mounts the tests in, so build the
        # verifier image from the runtime it names and bake the tests on top.
        image = main.get("image")
        if image:
            return None, Path(image)
        return None
    # Without a compose file, Harbor builds tests/Dockerfile with tests/ as the
    # context. Some task Dockerfiles were written against the task root instead
    # (they COPY environment/assets/...), so pick whichever context resolves the
    # COPY sources they actually use.
    dockerfile = tests / "Dockerfile"
    if dockerfile.is_file():
        return verifier_context(task_dir), dockerfile
    return None


def copy_sources(dockerfile: Path) -> list[str]:
    """Source paths of the Dockerfile's COPY/ADD instructions."""
    sources: list[str] = []
    for line in dockerfile.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*(?:COPY|ADD)\s+(.*)$", line)
        if match is None:
            continue
        parts = [
            part
            for part in match.group(1).split()
            if not part.startswith("--")
        ]
        sources.extend(parts[:-1] if len(parts) > 1 else parts)
    return sources


def verifier_context(task_dir: Path) -> Path:
    """Directory a tests/Dockerfile expects as its build context."""
    sources = copy_sources(task_dir / "tests" / "Dockerfile")
    tests_ok = all((task_dir / "tests" / src).exists() for src in sources)
    root_ok = all((task_dir / src).exists() for src in sources)
    if root_ok and not tests_ok:
        return task_dir
    return task_dir / "tests"


def image_has_tests(image: str) -> bool:
    """Whether ``image`` already carries the verifier entrypoint at /tests."""
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--entrypoint",
            "sh",
            image,
            "-c",
            "test -f /tests/test.sh",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def bake_tests(
    root: Path, dirname: str, image: str, log: Path, base: str | None = None
) -> bool:
    """Build the verifier image and copy the task's tests into /tests.

    A verifier that resolves an image marks its tests as bundled, so Harbor
    never uploads them. Several verifier Dockerfiles only prepare the grading
    runtime, so the scripts have to be in the image for test.sh to exist.

    ``base`` builds the verifier on top of an existing image; that is how a
    verifier that reuses the candidate runtime gets its image.
    """
    tests = root / "tasks" / dirname / "tests"
    if not tests.is_dir():
        return True
    stage: str | None = None
    if base is None:
        stage = f"{image}-stage"
        subprocess.run(["docker", "tag", image, stage], check=True)
        parent = stage
    else:
        parent = base
    with tempfile.NamedTemporaryFile(
        "w", prefix=f"ccw-tests-{dirname}-", suffix=".Dockerfile", delete=False
    ) as handle:
        # Verifier-side container markers, added only to grader images:
        # * 159/160 gate on /.dockerenv, which Docker creates at container
        #   start but k3s/containerd sandboxes do not. The marker keeps their
        #   "isolated container" prerequisite true off Docker.
        # * 007/159 assert an empty root-owned 0700 /root/.ssh. Candidate
        #   images may still carry a populated directory, so clear it first.
        handle.write(
            f"FROM {parent}\n"
            "RUN rm -rf /root/.ssh && install -d -m 0700 /root/.ssh && : > /.dockerenv\n"
            "COPY . /tests/\n"
        )
        dockerfile = Path(handle.name)
    try:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n==== TESTS {dirname} {time.strftime('%Y-%m-%dT%H:%M:%S')} ====\n")
            fh.flush()
            proc = subprocess.run(
                ["docker", "build", "-f", str(dockerfile), "-t", image, str(tests)],
                cwd=root,
                stdout=fh,
                stderr=subprocess.STDOUT,
            )
        return proc.returncode == 0
    finally:
        dockerfile.unlink(missing_ok=True)
        if stage is not None:
            subprocess.run(
                ["docker", "rmi", stage],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )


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


def base_images_for_tasks(root: Path, task_dirs: Sequence[str]) -> list[str]:
    """Images a task image is built FROM, besides ccw/<family> ones."""
    names: list[str] = []
    pattern = re.compile(r"(?m)^FROM\s+(?:--platform=\S+\s+)?(\S+)")
    for dirname in task_dirs:
        dockerfile = root / "tasks" / dirname / "environment" / "Dockerfile"
        if not dockerfile.is_file():
            continue
        for image in pattern.findall(dockerfile.read_text(encoding="utf-8")):
            if image in ("scratch",) or image.startswith("ccw/"):
                continue
            if image not in names:
                names.append(image)
    return names


def family_image_name(root: Path, name: str) -> str:
    config_path = root / "images" / "families" / name / "family.toml"
    for line in config_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("image"):
            return stripped.split("=", 1)[1].strip().strip('"')
    raise SystemExit(f"{config_path}: missing image")


def family_parent_images(root: Path, names: Sequence[str]) -> list[str]:
    """Family images plus every ccw/<family> they build FROM, parents first."""
    ordered: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        if name in seen:
            return
        seen.add(name)
        dockerfile = root / "images" / "families" / name / "Dockerfile"
        if not dockerfile.is_file():
            raise SystemExit(f"unknown family: {name}")
        for parent in FAMILY_REF_RE.findall(dockerfile.read_text(encoding="utf-8")):
            if parent != name and (root / "images" / "families" / parent).is_dir():
                visit(parent)
        ordered.append(family_image_name(root, name))

    for name in names:
        visit(name)
    return ordered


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


def inject_mirror_dockerfile(
    src: Path,
    dest: Path,
    *,
    pip_index: str | None = None,
    apt_mirror: str | None = None,
) -> None:
    lines: list[str] = []
    inject = (
        "ARG UV_PYTHON_INSTALL_MIRROR\n"
        "ENV UV_PYTHON_INSTALL_MIRROR=${UV_PYTHON_INSTALL_MIRROR}\n"
    )
    if pip_index:
        inject += (
            "ARG PIP_INDEX_URL\n"
            "ENV PIP_INDEX_URL=${PIP_INDEX_URL}\n"
            "ARG UV_INDEX_URL\n"
            "ENV UV_INDEX_URL=${UV_INDEX_URL}\n"
        )
    if apt_mirror:
        # Task Dockerfiles install from archive.ubuntu.com, which is slow from
        # this host; rewrite the Ubuntu sources right after FROM.
        inject += (
            "ARG APT_MIRROR\n"
            'RUN set -eu; if [ -n "${APT_MIRROR:-}" ] && [ -d /etc/apt ]; then'
            "   for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources"
            "           /etc/apt/sources.list.d/*.list; do"
            "     [ -f \"$f\" ] || continue;"
            "     sed -i -E"
            '       "s#https?://(archive|security)\\.ubuntu\\.com/ubuntu#${APT_MIRROR}#g"'
            '       "$f";'
            "   done;"
            " fi\n"
        )
    for line in src.read_text(encoding="utf-8").splitlines(keepends=True):
        lines.append(line)
        if line.startswith("FROM "):
            lines.append(inject)
    dest.write_text("".join(lines), encoding="utf-8")


def pin_docker_image(task_toml: Path, image: str, section: str = "environment") -> None:
    """Set docker_image in one TOML table, leaving the rest of the file alone."""
    text = task_toml.read_text(encoding="utf-8")
    line = f'docker_image = "{image}"'
    table = re.search(rf"(?ms)^\[{re.escape(section)}\][ \t]*\n(.*?)(?=^\[|\Z)", text)
    if table is not None:
        body = table.group(1)
        if re.search(r"(?m)^docker_image\s*=", body):
            body = re.sub(r"(?m)^docker_image\s*=.*$", line, body, count=1)
        else:
            body = f"{line}\n{body}"
        text = text[: table.start(1)] + body + text[table.end(1) :]
    elif re.search(r"(?m)^\[environment\]\s*$", text):
        text = re.sub(
            rf"(?m)^\[{re.escape(section)}\]\s*$",
            f"[{section}]\n{line}",
            text,
            count=1,
        )
    else:
        text = text.rstrip() + f"\n\n[{section}]\n{line}\n"
    task_toml.write_text(text, encoding="utf-8")


def pin_verifier_image(task_toml: Path, image: str) -> None:
    """Set [verifier.environment].docker_image, seeding the table if absent.

    A separate verifier with no [verifier.environment] table inherits the whole
    [environment] block. Adding a table with only docker_image would silently
    reset cpus/memory/network, so an absent table is seeded from [environment],
    with the [verifier] phase network mode carrying over because that is the
    policy the grading container is meant to run under.
    """
    text = task_toml.read_text(encoding="utf-8")
    if not re.search(r"(?m)^\[verifier\.environment\][ \t]*$", text):
        env = re.search(r"(?ms)^\[environment\][ \t]*\n(.*?)(?=^\[|\Z)", text)
        body = re.sub(r"(?m)^docker_image\s*=.*\n?", "", env.group(1) if env else "")
        phase = re.search(
            r"(?ms)^\[verifier\][ \t]*\n(.*?)(?=^\[|\Z)", text
        )
        network = re.search(
            r"(?m)^network_mode\s*=.*$", phase.group(1) if phase else ""
        )
        if network is not None:
            if re.search(r"(?m)^network_mode\s*=", body):
                body = re.sub(r"(?m)^network_mode\s*=.*$", network.group(0), body)
            else:
                body = f"{body.rstrip()}\n{network.group(0)}\n"
        text = text.rstrip() + f"\n\n[verifier.environment]\n{body}"
        task_toml.write_text(text, encoding="utf-8")
    pin_docker_image(task_toml, image, section="verifier.environment")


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


def refresh_mtimes(context: Path) -> None:
    """Give restored inputs a real mtime before the build reads them.

    ``uv run init`` restores files with an epoch mtime, so a file that changed
    but kept its size is indistinguishable from the stale one; buildkit's local
    source cache keys on (size, mtime) and keeps serving the old bytes.
    """
    for path in context.rglob("*"):
        if path.is_file() and path.stat().st_mtime < 86400:
            os.utime(path, None)


def build_one(
    root: Path,
    dirname: str,
    *,
    proxy: str | None,
    mirror_url: str | None,
    log: Path,
    only_missing: bool = False,
    spec: tuple[Path, Path] | None = None,
    image: str | None = None,
    pip_index: str | None = None,
    apt_mirror: str | None = None,
) -> bool:
    """Build one image. Defaults to the task environment; pass spec+image for a verifier."""
    if spec is None:
        context = root / "tasks" / dirname / "environment"
        dockerfile = context / "Dockerfile"
    else:
        context, dockerfile = spec
    if not dockerfile.is_file():
        print(f"SKIP {dirname} (no Dockerfile)", flush=True)
        return True

    image = image or prebuild_tag(dirname)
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
    if pip_index:
        # Container networking here cannot reach pypi.org, so verifier images
        # that install at build time need a reachable index.
        cmd.extend(
            [
                "--build-arg",
                f"PIP_INDEX_URL={pip_index}",
                "--build-arg",
                f"UV_INDEX_URL={pip_index}",
            ]
        )
    tmp_df: Path | None = None
    try:
        if mirror_url or pip_index or apt_mirror:
            tmp = tempfile.NamedTemporaryFile(
                prefix=f"ccw-df-{dirname}-",
                suffix=".Dockerfile",
                delete=False,
            )
            tmp_df = Path(tmp.name)
            tmp.close()
            inject_mirror_dockerfile(
                dockerfile, tmp_df, pip_index=pip_index, apt_mirror=apt_mirror
            )
            cmd.extend(["-f", str(tmp_df)])
            if mirror_url:
                cmd.extend(
                    [
                        "--build-arg",
                        f"UV_PYTHON_INSTALL_MIRROR={mirror_url}",
                    ]
                )
            if apt_mirror:
                cmd.extend(["--build-arg", f"APT_MIRROR={apt_mirror}"])
        cmd.append(str(context))
        refresh_mtimes(context)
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
    parser.add_argument(
        "--verifiers",
        action="store_true",
        help=(
            "Also build each task's separate-verifier image and, with --pin, set "
            "[verifier.environment].docker_image"
        ),
    )
    parser.add_argument(
        "--pin-prefix",
        default=None,
        metavar="PREFIX",
        help=(
            "Registry prefix for pinned images, e.g. 192.168.17.4:30080. Pins become "
            "<prefix>/ccw/<task>:latest so a remote sandbox backend pulls from that "
            "registry instead of the local Docker daemon."
        ),
    )
    parser.add_argument(
        "--push-prefix",
        default=None,
        metavar="PREFIX",
        help=(
            "Tag and push each built image to <prefix>, e.g. 192.168.17.4:30080. "
            "Include verifier images when --verifiers is set."
        ),
    )
    parser.add_argument(
        "--pip-index",
        default=os.environ.get("CCW_PIP_INDEX_URL"),
        metavar="URL",
        help=(
            "Index passed to builds as PIP_INDEX_URL/UV_INDEX_URL when a "
            "Dockerfile installs during build. Use when containers cannot reach "
            "pypi.org, e.g. https://mirrors.aliyun.com/pypi/simple/"
        ),
    )
    parser.add_argument(
        "--apt-mirror",
        default=os.environ.get("CCW_APT_MIRROR", "https://mirrors.aliyun.com/ubuntu"),
        metavar="URL",
        help=(
            "Ubuntu archive rewrites builds to, so apt-get does not crawl against "
            "archive.ubuntu.com. Set CCW_APT_MIRROR= to keep the image's own sources."
        ),
    )
    return parser.parse_args(argv)


def image_content_tag(image: str) -> str | None:
    """Short content digest of a locally built image, for an immutable tag."""
    proc = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    digest = proc.stdout.strip().split(":", 1)[-1]
    return digest[:12] or None


def push_image(image: str, prefix: str | None) -> bool:
    """Push ``image`` under ``:latest`` and an immutable content tag.

    containerd treats a repeated ``:latest`` reference as already-present, so a
    rebuilt image would keep serving stale layers on the nodes. The extra
    content tag lets a pin force a fresh pull.
    """
    if not prefix:
        return True
    base = prefix.rstrip("/")
    refs = [f"{base}/{image}"]
    content_tag = image_content_tag(image)
    if content_tag:
        refs.append(f"{base}/{image.rsplit(':', 1)[0]}:{content_tag}")
    for ref in refs:
        for command in (["docker", "tag", image, ref], ["docker", "push", ref]):
            proc = subprocess.run(command, check=False)
            if proc.returncode != 0:
                print(f"PUSH-FAIL {ref}", flush=True)
                return False
        print(f"PUSHED {ref}", flush=True)
    return True


def pinned_ref(image: str, prefix: str | None) -> str:
    """Pinned reference, preferring an immutable content tag when one exists."""
    if not prefix:
        return image
    base = prefix.rstrip("/")
    content_tag = image_content_tag(image)
    if content_tag:
        return f"{base}/{image.rsplit(':', 1)[0]}:{content_tag}"
    return f"{base}/{image}"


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
        if args.push_prefix:
            # A remote sandbox backend pulls every FROM image it needs, so the
            # base and family parents must exist in the registry too.
            parents = [
                *base_images_for_tasks(root, task_dirs),
                *family_parent_images(root, families_for_tasks(root, task_dirs)),
            ]
            for parent in dict.fromkeys(parents):
                if not push_image(parent, args.push_prefix):
                    fail += 1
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
                    pip_index=args.pip_index, apt_mirror=args.apt_mirror or None,
                )
            if built:
                if not args.skip_build and not push_image(image, args.push_prefix):
                    print(f"FAIL {dirname} (push)", flush=True)
                    fail += 1
                    continue
                ok += 1
                if args.pin and tom.is_file():
                    ref = pinned_ref(image, args.pin_prefix)
                    pin_docker_image(tom, ref)
                    print(f"PIN {tom.relative_to(root)} -> {ref}", flush=True)
            else:
                fail += 1

            if args.verifiers:
                spec = verifier_build_spec(root / "tasks" / dirname)
                image = verifier_tag(dirname)
                if spec is None:
                    # Verifier reuses the candidate image; only tests are missing.
                    if not (root / "tasks" / dirname / "tests").is_dir():
                        continue
                    if args.skip_build:
                        built = image_exists(image) if args.pin else True
                        if args.pin and not built:
                            print(f"MISS {image} (cannot pin)", flush=True)
                    else:
                        built = bake_tests(
                            root, dirname, image, args.log, base=prebuild_tag(dirname)
                        )
                    if not built:
                        print(f"FAIL {dirname} (verifier from candidate image)", flush=True)
                elif args.skip_build:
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
                        spec=spec,
                        image=image,
                        pip_index=args.pip_index, apt_mirror=args.apt_mirror or None,
                    )
                    if built:
                        # A tests/Dockerfile whose COPY paths are relative to
                        # tests/ already installed /tests; only images that
                        # merely prepare a runtime need the scripts added.
                        if not image_has_tests(image):
                            built = bake_tests(root, dirname, image, args.log)
                        if not built:
                            print(f"FAIL {dirname} (bake tests)", flush=True)
                if built:
                    if not args.skip_build and not push_image(image, args.push_prefix):
                        print(f"FAIL {dirname} (verifier push)", flush=True)
                        fail += 1
                        continue
                    ok += 1
                    if args.pin and tom.is_file():
                        ref = pinned_ref(image, args.pin_prefix)
                        pin_verifier_image(tom, ref)
                        print(
                            f"PIN {tom.relative_to(root)} [verifier.environment] -> {ref}",
                            flush=True,
                        )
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
