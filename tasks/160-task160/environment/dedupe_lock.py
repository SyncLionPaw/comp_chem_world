#!/usr/bin/env python3
"""Drop duplicate requirement pins that have no installable wheel.

Some task locks were merged from an x86_64 and an arm64 resolution, so a few
packages appear twice with a single hash each. pip rejects that as a duplicate
requirement, and only one version has a wheel matching the current platform.
"""

import pathlib
import re
import sys

ENTRY = re.compile(r"(?m)^(?=[A-Za-z0-9_.-]+==)")
PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)")


def matches_arch(wheel: str, arch: str) -> bool:
    if "aarch64" in wheel and arch != "aarch64":
        return False
    if "x86_64" in wheel and arch != "x86_64":
        return False
    return True


def main(lock_path: str, wheels_dir: str, arch: str) -> int:
    lock = pathlib.Path(lock_path)
    wheels = [path.name.lower() for path in pathlib.Path(wheels_dir).iterdir()]
    groups: dict[str, list[tuple[str, str]]] = {}
    for entry in ENTRY.split(lock.read_text(encoding="utf-8")):
        if not entry.strip():
            continue
        match = PIN.match(entry)
        name, version = match.group(1).lower().replace("_", "-"), match.group(2)
        groups.setdefault(name, []).append((version, entry))

    kept: list[str] = []
    dropped = 0
    for name, entries in groups.items():
        if len(entries) > 1:
            available = [
                entry
                for version, entry in entries
                if any(
                    wheel.startswith(f"{name.replace('-', '_')}-{version}")
                    and matches_arch(wheel, arch)
                    for wheel in wheels
                )
            ]
            kept.append(available[0] if available else entries[0][1])
            dropped += len(entries) - 1
        else:
            kept.append(entries[0][1])

    lock.write_text("".join(kept), encoding="utf-8")
    print(f"deduped {lock}: dropped {dropped} duplicate pin(s) for {arch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2], sys.argv[3]))
