"""OpenSandbox environment that runs task images built ahead of time.

Harbor's built-in ``OpenSandboxEnvironment`` cannot run this task set as-is:

* it rejects any task directory holding ``docker-compose.yaml``, even when
  ``docker_image`` is set, and it rejects a Dockerfile unless the image is
  prebuilt;
* it advertises no dynamic network policy, so ``BaseEnvironment.__init__``
  raises whenever the ``[environment]`` baseline differs from the agent or
  verifier phase policy, and ``set_network_policy`` raises at run time.

This subclass keeps the runtime behaviour and relaxes those checks:

* a prebuilt ``docker_image`` is required. ``docker-compose.yaml`` is treated
  as the build recipe only (``uv run prebuild --verifiers --pin`` reads it to
  build the image); compose-only settings such as extra mounts are not applied.
* a kube sandbox keeps the policy it starts with. Every environment here is
  created with exactly one phase policy -- the agent phase for an agent
  environment, the verifier phase for a separate verifier -- so that phase
  policy becomes the sandbox policy. The task's declared phase therefore still
  wins, and a verifier that asks for ``no-network`` stays offline.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from collections.abc import Sequence
from typing import Any

from harbor.environments.base import resolve_env_vars
from harbor.environments.capabilities import EnvironmentCapabilities
from harbor.environments.opensandbox import OpenSandboxEnvironment
from harbor.models.task.config import NetworkMode, NetworkPolicy

MODE_BREADTH = (NetworkMode.NO_NETWORK, NetworkMode.ALLOWLIST, NetworkMode.PUBLIC)


def sandbox_policy(
    baseline: NetworkPolicy, phases: Sequence[NetworkPolicy]
) -> NetworkPolicy:
    """Policy a sandbox should start with, given its baseline and phase policies."""
    if len(phases) == 1:
        return phases[0]
    if phases:
        return max(phases, key=lambda policy: MODE_BREADTH.index(policy.network_mode))
    return baseline


def image_entrypoint(image: str) -> list[str] | None:
    """ENTRYPOINT a sandbox should run, if the image declares a long-lived one.

    A pinned ``docker_image`` carries the registry prefix, but the same build is
    usually also tagged without it. Try the exact ref first, then the last path
    component group, so a pin written for a remote backend still resolves here.

    Some task images declare a one-shot ENTRYPOINT (a snapshot writer that
    returns immediately). Handing that to OpenSandbox fails the sandbox before
    it is ready, so only keep an ENTRYPOINT that actually stays up.
    """
    entrypoint = declared_entrypoint(image)
    if entrypoint is None:
        return None
    return entrypoint if entrypoint_keeps_running(image, entrypoint) else None


def declared_entrypoint(image: str) -> list[str] | None:
    """ENTRYPOINT declared by a locally available image, if any."""
    candidates = [image]
    if "/" in image:
        candidates.append("/".join(image.split("/")[1:]))
    for candidate in candidates:
        proc = subprocess.run(
            [
                "docker",
                "image",
                "inspect",
                candidate,
                "--format",
                "{{json .Config.Entrypoint}}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            continue
        try:
            value = json.loads(proc.stdout.strip() or "null")
        except json.JSONDecodeError:
            continue
        if value:
            return list(value)
    return None


def entrypoint_keeps_running(
    image: str, entrypoint: list[str], probe_seconds: float = 8.0
) -> bool:
    """Whether ``entrypoint`` stays up instead of returning right away.

    Some images declare a role-dispatching broker that exits when the role
    variable Harbor injects is absent. Run the probe with a placeholder role so
    a real broker is not mistaken for a one-shot step.
    """
    candidates = [image]
    if "/" in image:
        candidates.append("/".join(image.split("/")[1:]))
    for candidate in candidates:
        try:
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network=none",
                    "-e",
                    "CCB_BENCH25_ROLE=agent",
                    "--entrypoint",
                    entrypoint[0],
                    candidate,
                    *entrypoint[1:],
                ],
                capture_output=True,
                text=True,
                timeout=probe_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return True
        return False
    return False


def image_uid(image: str, user: str) -> int | None:
    """Uid of ``user`` according to the image's own /etc/passwd, if present."""
    candidates = [image]
    if "/" in image:
        candidates.append("/".join(image.split("/")[1:]))
    for candidate in candidates:
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--entrypoint",
                "sh",
                candidate,
                "-c",
                f"id -u {shlex.quote(user)} 2>/dev/null || true",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            continue
        value = proc.stdout.strip()
        if value.isdigit():
            return int(value)
    return None


def image_uid(image: str, user: str) -> int | None:
    """uid of ``user`` inside ``image``, read from its own passwd file."""
    candidates = [image]
    if "/" in image:
        candidates.append("/".join(image.split("/")[1:]))
    for candidate in candidates:
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--entrypoint",
                "sh",
                candidate,
                "-c",
                f"id -u {shlex.quote(user)} 2>/dev/null || getent passwd {shlex.quote(user)} | cut -d: -f3",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            continue
        value = proc.stdout.strip()
        if value.isdigit():
            return int(value)
    return None


def exited_before_ready(exc: Exception) -> bool:
    """Whether a sandbox died on its own before ever becoming ready."""
    text = str(exc)
    return "reached a terminal state before it was ready" in text or (
        "SANDBOX_COMPLETED" in text and "exited with code" in text
    )


class PrebuiltOpenSandboxEnvironment(OpenSandboxEnvironment):
    @property
    def capabilities(self) -> EnvironmentCapabilities:
        """Tell Harbor phase switches are fine; the pod keeps its start policy."""
        base = super().capabilities
        return base.model_copy(update={"dynamic_network_policy": True})

    def _validate_definition(self) -> None:
        if self.task_env_config.docker_image:
            return
        compose_paths = (
            self.environment_dir / "docker-compose.yaml",
            self.environment_dir / "docker-compose.yml",
        )
        if any(path.exists() for path in compose_paths):
            raise ValueError(
                "docker-compose tasks need a prebuilt image: set docker_image and "
                "build it with `uv run prebuild --verifiers --pin`."
            )
        if (self.environment_dir / "Dockerfile").exists():
            raise ValueError(
                "PrebuiltOpenSandboxEnvironment needs task.environment.docker_image; "
                "build it with `uv run prebuild --pin`."
            )
        raise FileNotFoundError(
            "PrebuiltOpenSandboxEnvironment requires a prebuilt image. Set "
            "task.environment.docker_image."
        )

    def __init__(self, *args, **kwargs) -> None:
        baseline = kwargs.get("network_policy") or NetworkPolicy()
        phases = list(kwargs.get("phase_network_policies") or [])
        kwargs["network_policy"] = sandbox_policy(baseline, phases)
        kwargs["phase_network_policies"] = []
        if not kwargs.get("entrypoint"):
            # The SDK falls back to `tail -f /dev/null`, which replaces the
            # image's own ENTRYPOINT. Several tasks start their capture broker
            # as PID 1 that way, so keep the image entrypoint when it exists.
            image = kwargs.get("task_env_config")
            docker_image = image.docker_image if image is not None else None
            needs_broker = image is not None and image.healthcheck is not None
            entrypoint = (
                declared_entrypoint(docker_image) if needs_broker and docker_image
                else image_entrypoint(docker_image) if docker_image
                else None
            )
            if entrypoint:
                # The backend prepends its own bootstrap shim and splices this
                # list into that shim's argv, which mangles a multi-element
                # exec-form entrypoint. Re-exec through a single `sh -c` string
                # so the image's own command (and its role env) is what runs.
                command = "exec " + " ".join(shlex.quote(part) for part in entrypoint)
                if needs_broker:
                    # A broker entrypoint that returns after setting up its
                    # socket/ready file would end the container and fail the
                    # task's healthcheck. Run it to completion, then keep the
                    # pod alive so Harbor can exec into it.
                    command = (
                        f"({command}) ; status=$? ; "
                        f"if [ $status -ne 0 ]; then exit $status; fi ; "
                        "exec tail -f /dev/null"
                    )
                kwargs["entrypoint"] = ["/bin/sh", "-c", command]
        super().__init__(*args, **kwargs)
        # OpenSandbox creates the sandbox with `_persistent_env` alone, while
        # every other backend also passes the task's own `[environment.env]`.
        # Without this an image whose ENTRYPOINT reads a role variable (task 007)
        # exits immediately and the pod never becomes ready.
        if self.task_env_config.env:
            resolved = resolve_env_vars(self.task_env_config.env)
            self._persistent_env = {**resolved, **self._persistent_env}

    async def set_network_policy(self, network_policy: NetworkPolicy) -> None:
        """Accept a phase switch without applying it.

        The sandbox keeps the policy it started with; the backend cannot
        reconfigure a running pod.
        """

    def _resolve_uid(self, user: str | int) -> int | None:
        """Resolve a named exec user through the image's passwd file.

        The backend only understands a numeric uid, so a task that names an
        unprivileged account (task 007 runs as ``researcher``) would otherwise
        silently fall back to the sandbox default user and run as root.
        """
        resolved = super()._resolve_uid(user)
        if resolved is not None:
            return resolved
        if not isinstance(user, str) or not user:
            return None
        image = self.task_env_config.docker_image
        return image_uid(image, user) if image else None

    def _build_network_policy(self, sdk: dict[str, Any]) -> Any | None:
        """Emit an explicit policy because the SDK default is deny-all.

        ``Sandbox.create`` falls back to ``NetworkPolicy()``, whose
        ``defaultAction`` is ``deny``. Harbor passes ``None`` for every mode
        except ``no-network``, so a public or allowlist task would silently run
        with no egress and an agent that never reaches its model gateway.
        """
        if self._network_disabled:
            return sdk["NetworkPolicy"](defaultAction="deny", egress=[])
        if self._network_is_public:
            return sdk["NetworkPolicy"](defaultAction="allow", egress=[])
        from opensandbox.models.sandboxes import NetworkRule

        egress = [
            NetworkRule(action="allow", **rule)
            for rule in self._network_policy.allowlist
        ]
        return sdk["NetworkPolicy"](defaultAction="deny", egress=egress)

    async def _create_sandbox(self, sdk: dict[str, Any]) -> Any:
        """Create the sandbox, retrying without an image entrypoint if it dies.

        A task image whose ENTRYPOINT is a one-shot step cannot back a sandbox:
        the container returns before readiness and the backend reports a
        terminal failure. Retry once with a keepalive entrypoint so Harbor can
        exec into a live pod instead.
        """
        try:
            return await super()._create_sandbox(sdk)
        except Exception as exc:
            if self._entrypoint is None or not exited_before_ready(exc):
                raise
            self.logger.warning(
                "Sandbox entrypoint exited before ready; retrying with a keepalive: %s",
                exc,
            )
            self._entrypoint = None
            return await super()._create_sandbox(sdk)
