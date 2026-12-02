# AGENTS.md

Guidance for coding agents working in this repo.

## Newcomer path (clone → run all)

End users should be able to evaluate **without** rebuilding the offline archive:

1. Confirm the **Linux host kernel is ≥ 6.8** (`uname -r`; Ubuntu 24.04 LTS default). Base images are `ubuntu:24.04` and Harbor/Docker expect **cgroup v2**. Kernels older than 6.8 are unsupported. On macOS/Windows only the Docker Desktop (or equivalent) **Linux VM kernel** counts.
2. Install [uv](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh`
3. Clone this repo; `cd` into it.
4. Obtain the offline archive from **AI4EC** (not in git) and place it at **`shared/inputs.tar.zst`** (only path that matters; do not unpack by hand).
5. Ensure Docker works (`docker info`; Cgroup Version 2), then: **`uv run init`**. That restores inputs, rebuilds base if it lacks the offline CPython mirror, builds every `ccw/<family>` image, then prebuilds and pins the task images that use those families. Goal: **Harbor should not be the first place a family task Dockerfile hits the network**. To skip the local build and take the same images from a registry: **`uv run init --pull <registry>`** (for example `192.168.17.4:5000`). A machine that built them publishes with **`uv run init --upload <registry>`**. Narrow restore: **`uv run init -s configs/local-a.yaml`** (or `configs/local-b.yaml`); the image set follows that subset. A one-off subset file is not committed; see “What stays off main”. Escape hatch only: `uv run init --skip-prebuild` (family images are still built, task images are not). Tasks 194 and 196 stay on the local HPC image and are not built or uploaded by init.
6. Put `ANTHROPIC_API_KEY` and `ANTHROPIC_BASE_URL` in `.env` (created from `.env.example` by `init` if missing). Any Anthropic-compatible endpoint works. For LLM-judge tasks (062–067), also set `REWARDKIT_API_KEY` / `REWARDKIT_BASE_URL` / `REWARDKIT_JUDGE` if the judge uses a different gateway (see README). Change the default agent model in `configs/agent.yaml`, or override per run with `-m` / `--base-url` / `--api-key-name`.
7. Run all local tasks: **`uv run harbor run -c configs/local.yaml -c configs/agent.yaml --env-file .env -y`**; run HPC tasks with **`configs/hpc.yaml -c configs/agent.yaml`**. Infra/build exceptions are setup bugs; do not treat them as agent score.

That is the supported onboarding loop. Human-oriented copy lives in `README.md`; keep both in sync when the path changes.

## Project

- **Name**: `comp-chem-world` — computational chemistry agent environments / evals
- **Host**: Linux kernel **≥ 6.8** (cgroup v2); validated on Ubuntu 24.04 (`6.8.x`)
- **Python**: 3.13 (see `.python-version`)
- **Package manager / build**: `uv` + `uv_build`, src layout under `src/comp_chem_world/`
- **Entry**: `uv run init` / `reset` / `pack` / `prebuild` → `comp_chem_world.cli:command_main`; `uv run harbor` → Harbor CLI, pinned as a dev dependency (`harbor==0.26.0` in `[dependency-groups]`)

## Commands

```bash
# restore inputs, build base + every family image, then prebuild+pin the family task images
uv run init
# same images, published to or taken from a registry (host[:port], optional path prefix)
uv run init --upload 192.168.17.4:5000
uv run init --pull 192.168.17.4:5000

# HPC connectivity image (after base exists; needs images/connectivity/hpc.toml)
# cp images/connectivity/hpc.toml.example images/connectivity/hpc.toml
bash images/connectivity/build.sh
# bash images/connectivity/build.sh --platform linux/amd64   # → :hpc-amd64

# only verify/restore shared wheels + assets (no Docker / image build)
uv run init --inputs-only

# restore only tasks listed in a canonical Harbor job config (same inputs.tar.zst; narrower prepare)
uv run init -s configs/local-a.yaml

# pack offline inputs (requires a complete, non-restored store: uv run reset first if needed)
uv run pack
uv run pack -s configs/local-a.yaml
# -> shared/inputs-local-a.tar.zst (recipients rename to shared/inputs.tar.zst)

# clean restored task inputs while keeping images, results, and the project environment
uv run reset

# Build every family image. zeolite-science is built before zeolite-nnp.
uv run python images/families/build.py
uv run python images/families/build.py --only-missing

# Prebuild task images and pin Harbor docker_image.
# Tasks that FROM ccw/<family> get that family image built first.
# Tasks that still RUN uv python install get a host UV mirror when one is present.
# Proxy: only if set — CCW_BUILD_PROXY or https_proxy/http_proxy (no hardcoded port).
uv run prebuild --pin
uv run prebuild --tasks 109,138,198 --pin
uv run prebuild --unpin-only --tasks 109,138,198
# -s <job-config.yaml> is allowed; a one-off list is not committed to main

# run all local tasks (after init + .env)
uv run harbor run -c configs/local.yaml -c configs/agent.yaml --env-file .env -y

# run Harbor with other args
uv run harbor run ...

# sync / install for package development (creates .venv as needed)
uv sync

# add a runtime dependency
uv add <package>

# add a dev dependency
uv add --dev <package>
```

Prefer `uv run …` over activating `.venv` manually. Do not commit `.venv`. After changing dependencies, keep `pyproject.toml` (and lockfile if present) consistent via `uv add` / `uv remove` / `uv sync` — do not hand-edit dependency pins unless necessary.

## Layout

```
src/comp_chem_world/   # installable package only
tasks/                 # Harbor tasks (one subdirectory per task)
docs/benchmarks/       # paper-to-task catalog and preserved bench READMEs
shared/inputs.tar.zst  # single offline inputs archive (wheels + assets); gitignored
shared/wheelhouse/     # content-addressed, deduplicated offline Python wheels
shared/asset-store/    # deduplicated large task assets, test inputs, and solution payloads
scripts/               # repository maintenance helpers
images/                # shared Docker base images, plus family parents on this branch
  base/                #   → comp-chem-world-base (Python, uv, pytest, Claude Code)
  chem/                #   → comp-chem-world-base-chem (ase, rdkit; no current task FROM it)
  connectivity/        #   → compchembench-connectivity:hpc (SSH + /app/AGENTS.md)
  families/            #   → local task-family parents (this branch only; not merged to main)
  build.sh
configs/               # canonical Harbor task sets (local, local-a, local-b, hpc) and agent presets; no one-off subset yamls
jobs/                  # Harbor run outputs (gitignored)
.env.example           # API key template (copy to .env; never commit .env)
pyproject.toml         # project metadata + deps
AGENTS.md              # this file
```

- Put library code in `src/comp_chem_world/`.
- Keep the package importable; avoid scripts that only work from a specific cwd.
- Harbor tasks live under `tasks/NNN-<name>/` (e.g. `tasks/000-hello/`). Imported benchmark tasks are flattened into this same directory so Harbor's `datasets.path: tasks` discovers them directly. Each task has `instruction.md`, `task.toml`, `environment/`, `tests/`, optional `solution/`; not mixed into library modules.
- Imported task assets can be very large. Keep task input data with its task when needed for reproducibility; do not copy Harbor `jobs/`, runner metadata, or source-repository author archives into a task.
- **Agent visibility of `environment/assets/`**: Harbor builds with `environment/` as the Docker context and does **not** bind-mount `assets/` into the agent container. The agent only sees paths that the task `Dockerfile` `COPY`s into the final image (typically `/app/inputs` or `/app/assets`). Prefer narrow `COPY` of required inputs; put offline build caches under paths copied only to `/tmp` in a multi-stage build. Never add a read/write bind of `environment/assets` in `docker-compose.yaml` (if a bind is unavoidable, `read_only: true`). `uv run init` restores asset files as read-only on the host to reduce accidental write-back; `scripts/audit_task_assets.py` reports visibility and mount issues. Do not leave `__pycache__`, `reward.*`, or other run outputs under `assets/`.
- **Verifier `refs.json` modes**: Harbor `prepare.py` rejects group/world-writable `tests/refs.json`. Prefer host `umask 022`. `uv run init` clears those write bits on all `tasks/*/tests/refs.json` after restore. Separate-verifier Dockerfiles that run `harbor_runtime/prepare.py` must `chmod go-w` on `refs.json` after `COPY tests/` (tasks 042–047).
- **Offline inputs archive (required for newcomers)**: put the file at **`shared/inputs.tar.zst`** only. It is gitignored and is the single distribution bundle for all offline wheels + scientific assets (tasks 001–185 and 186–245). `uv run init` unpacks it into `shared/wheelhouse/` + `shared/asset-store/` and restores task paths; then Harbor can run the full dataset. Maintainers rebuild with `uv run pack` (full) or `uv run pack -s <job-config.yaml>` (subset → `shared/inputs-<stem>.tar.zst`; recipients still rename to `shared/inputs.tar.zst` and may use `uv run init -s` with the same config). `uv run reset` removes restored copies under `tasks/` (required before packing if restore-state is present). Manifests (`shared/wheelhouse/manifest.json`, `shared/asset-store/manifest.json`) stay in git as the path→SHA-256 source of truth.
- Offline wheels live in `shared/wheelhouse/`; task assets live in `shared/asset-store/` (all of `tasks/*/environment/assets/`, plus `tasks/*/tests/` and `tasks/*/solution/` files ≥ 1 MiB). Both have SHA-256 manifests. Maintainers: `python3 -I scripts/task_wheels.py compact` / `task_assets.py compact`, then `python3 -I scripts/task_inputs.py pack` to refresh `shared/inputs.tar.zst`. Do not commit restored paths, `*.whl` / `*.blob` under `shared/`, or `inputs.tar.zst`—commit manifests only; do not modify shared blobs in place.
- Preserve both ARM64 and x86_64 dependency variants when migrating tasks. Store both wheels in the shared store, include both hashes in pip locks, and select Conda manifests and local binaries by host architecture; do not replace one architecture with the other.
- Do not use Git LFS by default. Only use it when you understand which files are covered by `.gitattributes`, where the LFS objects are stored, how collaborators and CI will retrieve them, and how migration or removal affects existing pointers. If any of that is unclear, do not enable Git LFS, run `git lfs install`, or add LFS-tracked files; use the repository's shared asset-store workflow instead.
- Maintain the paper/task index in `docs/benchmarks/README.md` and the 28 preserved bench Markdown files in `docs/benchmarks/` when imported bench tasks change. Bench 17 has no paper common to every task: its MACE-OFF23 citation applies only to Task 110.
- Build base images from `images/`: `bash images/build.sh` or `bash images/build.sh -f` (pass host `http_proxy`/`https_proxy` so downloads work). `images/base/uv`, `images/base/codex.tgz`, and `images/base/python-standalone/` are downloaded by `build.sh` (host-arch-matched; stamps in `uv.arch` / `codex.stamp` / `python-standalone.stamp`) when missing and are gitignored. Versions listed in `images/base/python-standalone.manifest` are installed into the base image with `UV_PYTHON_INSTALL_MIRROR=file:///opt/ccw-python-mirror` so task Dockerfiles that `uv python install` / `uv venv --python` do not hit GitHub at Harbor build time. Optional: seed from `CCW_PYTHON_MIRROR_DIR` (same layout as the Astral release tags).
- Image chain: `ubuntu:24.04` → `comp-chem-world-base` (system Python, uv-managed 3.9.25/3.11.x/3.12.12, pytest, Claude Code, Codex) → `ccw/<family>:latest` for tasks listed in `images/families/*/family.toml`. `comp-chem-world-base-chem` is still built (+ ase, rdkit in `/app/.venv`); no current task or family Dockerfile uses it. Tasks that are not in a family `FROM comp-chem-world-base`. There is no separate Claude image.
- Offline `shared/inputs.tar.zst` covers **wheels + scientific assets**, not Astral CPython tarballs; those ride with the base image (above) or `uv run prebuild --pin` for already-built task tags.
- HPC connectivity image (separate, credential-bearing): after `comp-chem-world-base` exists, `cp images/connectivity/hpc.toml.example images/connectivity/hpc.toml`, fill host/user/key, then `bash images/connectivity/build.sh` → tag `compchembench-connectivity:hpc` (use `--platform linux/amd64` for `:hpc-amd64`). Bakes `/root/.ssh/` (alias `hpc`) and `/app/AGENTS.md` (stay-in-lane + unique `~/submit-jobs/<task>-<utc>-<rand>/` rules). Prefer a cluster account restricted to that job tree when operators can provide one (`authorized_keys` restrict/command=, or a dedicated home). Never commit `hpc.toml` or `images/connectivity/ssh/`.
- Tasks listed in a family `FROM ccw/<family>:latest` and only copy that task's inputs. Other local tasks `FROM comp-chem-world-base`. HPC/cluster tasks `FROM` or `COPY --from` `compchembench-connectivity:hpc`. Tasks 194 and 196 stay on that HPC image and copy the installed trees from `ccw/zeolite-nnp:latest`. Do not replace the connectivity image with a credential-free base without checking the task's execution model.
- Claude Code version is pinned in two places that must stay equal: `CLAUDE_CODE_VERSION` in `images/build.sh` and `kwargs.version` in Claude Code agent configs. When they match, Harbor reuses the preinstalled binary.
- Codex CLI is also baked into `comp-chem-world-base`: pin `CODEX_VERSION` in `images/build.sh` and `kwargs.version` in `configs/agent-codex-*.yaml` to the same value so Harbor skips the per-trial nvm/npm install.


## What stays off main

`main` is the supported dataset and the base image chain. Two kinds of local workflow stay off this branch.

**Self-hosted family images.** The pipeline that builds shared task-family images and runs from those local tags lives on branch `selfhost-build` (`images/families/<name>/`, `family.toml`, `images/families/build.py`). Do not merge that pipeline onto `main`, and do not switch task Dockerfiles on `main` to those tags. `main` keeps `images/base`, `images/chem`, `images/connectivity`, and per-task Dockerfiles. Harbor on `main` builds those Dockerfiles, or uses tags pinned by `uv run prebuild --pin`.

**Ad-hoc subset job configs.** A Harbor yaml whose purpose is one specific task slice — a hand-picked list, a build-retry list, a follow-up run — is not committed. Keep it on the machine that runs it, or on a working branch other than `main`. `uv run init -s`, `uv run pack -s`, and `uv run prebuild -s` accept such a file; the file itself is not a `main` artifact.

Configs that belong on `main`:

- Task sets: `configs/local.yaml` (full local), `configs/local-a.yaml` and `configs/local-b.yaml` (paper-boundary halves of that full set; together they cover local with no overlap), `configs/hpc.yaml`.
- Agent presets: `configs/agent.yaml`, `configs/agents.clear.yaml`, and reusable model presets (`configs/agent-sage-a15.yaml`, `configs/agent-codex-*.yaml`). A preset selects a harness and a model. It is not a task subset.

`local-a` / `local-b` are the supported parallel split, not ad-hoc subsets.

## Self-hosted family images (this branch)

This branch builds shared task-family images locally and runs from those tags. Do not merge it to `main`.

Each family is `images/families/<name>/` with a `Dockerfile` and `family.toml`. The toml records the local image tag, the build context (usually one task's `environment/`), the tasks that share that image, and the dependency files whose hashes must match across those tasks. Family Dockerfiles install from the task's offline wheels or locks. `ccw/zeolite-nnp` is `FROM ccw/zeolite-science`; every other family is `FROM comp-chem-world-base`. Restore inputs before building; the context copies files that `uv run init` puts back.

```bash
uv run python images/families/build.py
uv run python images/families/build.py --list
uv run python images/families/build.py --check-only
uv run python images/families/build.py amber
```

No family name builds every family, parents first. `--only-missing` skips tags that already exist. `--check-only` checks that every listed task exists and that `dependency_files` are byte-identical across the family. `dependency_superset_files` checks that each task's file is a subset of the context task's file. The build tags the name in `family.toml` (for example `ccw/amber:latest`) with `docker build --network=host`. A host `http_proxy` / `https_proxy` is forwarded as build-args when set.

`uv run init` builds these images after the base image, then prebuilds and pins every task image whose Dockerfile uses a family tag. `uv run init --upload <registry>` tags that set as `<registry>/<local-tag>` and pushes it. `uv run init --pull <registry>` pulls and retags the same set, then pins task images, and does not build base, family, or task images. `uv run prebuild` still builds only the families referenced by the task Dockerfiles it is about to build. Tasks listed in a `family.toml` have `environment/Dockerfile` starting `FROM` that family's tag and only copy that task's inputs. Tasks 194 and 196 stay `FROM compchembench-connectivity:hpc` and `COPY --from=ccw/zeolite-nnp:latest` the installed `/opt/zeolite-nnp`, `/opt/uv-python`, and `/opt/zeolite-science` trees; init builds `ccw/zeolite-nnp` but does not build, push, or pull those two task images.

## Python style

- Clear and minimal: no unnecessary wrappers, facades, or entities.
- No try/except solely to soft-fail imports; missing deps should fail loudly.
- No `_`-prefixed pseudo-private helpers unless there is a real encapsulation need.
- Type-annotate public functions; prefer stdlib and explicit dependencies over ad-hoc utilities.
- Match existing naming: `snake_case` modules/functions, `PascalCase` classes.

## Harbor (when touching evals)

This repo is expected to integrate with [Harbor](https://harborframework.com/) for sandboxed agent evaluation.

- Harbor is pinned in `[dependency-groups] dev` in `pyproject.toml` and runs via `uv run harbor …` (the project venv provides the CLI). Do not add it to the library's runtime deps; the package does not import it. Bump the pin with `uv add --dev harbor==<version>`.
- Task verifiers must write a numeric reward to `/logs/verifier/reward.txt` or `/logs/verifier/reward.json`.
- Prefer absolute paths inside `tests/test.sh`.
- Local task run shape: `harbor run -p "<path/to/task-or-dataset>" -a "<agent>" -m "<model>"`.
- Full local job: `harbor run -c configs/local.yaml -c configs/agent.yaml --env-file .env -y`.
- Full HPC job: `harbor run -c configs/hpc.yaml -c configs/agent.yaml --env-file .env -y`.
- Default agent/model: `configs/agent.yaml` (override model with clear + `-m`, or edit that file).
- Check a task's reference solution with the `oracle` agent before running a model against it.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <summary>

<optional body: what changed and why>
```

- **type**: `feat`, `fix`, `refactor`, `docs`, `test`, `build`, `chore`.
- **scope** (optional): `images`, `tasks/<task-name>`, `configs`, `pkg` (for `src/comp_chem_world/`), `docs`.
- **summary**: imperative mood, lowercase, no trailing period, ≤ 72 chars. Write in English.
- One logical change per commit. Don't mix image changes, task additions and refactors in one commit.
- Use a body when the reason isn't obvious from the diff (e.g. a version bump or a verifier change).
- Never commit `.env`, `jobs/`, `.venv`, `images/base/uv`, `images/base/uv.arch`, `images/connectivity/hpc.toml`, `images/connectivity/ssh/`, any API key, a one-off subset job config, or `images/families/` (that pipeline is `selfhost-build` only). Check `git status` before committing.
- Bumping the Claude Code version updates `images/build.sh` and both full-run configs in the same commit.

Examples:

```
feat(tasks/001-geometry-opt): add ASE geometry optimization task
build(images): merge Claude Code into base image
fix(configs): align claude-code version with build.sh
```

## Do / Don’t

- **Do** use `uv` for all Python env and dependency changes.
- **Do** keep changes scoped; update this file when workflow or layout conventions change.
- **Don’t** invent parallel packaging (poetry/pipenv/conda) or commit secrets / API keys.
- **Don’t** commit ad-hoc task-subset yamls or `images/families/` to `main`. The family-image pipeline stays on `selfhost-build`.
- **Don’t** expand scope into unrelated docs or refactors.
