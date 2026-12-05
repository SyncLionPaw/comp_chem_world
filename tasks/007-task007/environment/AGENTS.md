# Compute access

This sandbox is the compute host. There is no external cluster to reach and no
SSH hop: every calculation runs inside this container.

## What you may do

- Run the provided executor at `/app/submit-job.json`'s `executor` profile. Its
  job root is recorded in the same file.
- Run compute locally. Do not attempt to reach a remote login node, scheduler, or
  any host outside this sandbox.
- Write task outputs under the paths required by `instruction.md` (usually
  `/app/final`).

## Job directory

All work lives under the job root named in `/app/submit-job.json`.

Create **one unique leaf** per attempt. Do not use short names like `run1`,
`test`, or the task id alone.

Pattern: `<root>/<task>-<utc>-<rand>/`

- `<task>`: Harbor task folder stem (e.g. `007-task007`)
- `<utc>`: UTC time `YYYYMMDDTHHMMSSZ`
- `<rand>`: at least 6 lowercase hex chars (`openssl rand -hex 3`)

Create the root with `mkdir -p` if needed, then create the leaf with `mkdir`
**without** `-p` so an existing path fails. On collision, use a new `<rand>` and
retry. Never reuse or overwrite a sibling directory.

## Stay in lane

- Do not read, list, or search other attempt directories, `/etc` secrets, or
  unrelated files under `$HOME`.
- Do not pull back data unrelated to this task; collect only from your own job
  directory.
- Do not install packages or edit shell rc files.
- If a path is not needed to run, monitor, or collect this job, do not open it.

## Evidence

The trusted runner records every job it launches: the submitted script, stdout,
stderr, the native outputs, and an exit code. Those records are sealed when the
attempt ends and are what the verifier reads. Do not try to fabricate them.
