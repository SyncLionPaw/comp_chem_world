#!/usr/bin/env bash
set -euo pipefail
TESTS="$(cd -- "$(dirname -- "$0")" && pwd)"
APP="${1:-${APP:-/app}}"
LOGS="${LOGS:-/logs/verifier}"
export APP TESTS LOGS
mkdir -p "$LOGS"
rm -f "$LOGS/reward.txt" "$LOGS/reward.json"
tmp="$(mktemp "$LOGS/.verify.XXXXXX")"
set +e
python3 -B "$TESTS/verify.py" "$APP" >"$tmp"
rc=$?
set -e
python3 - "$tmp" "$LOGS" "$rc" <<'PY'
import json, pathlib, sys
src, logs, rc = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), int(sys.argv[3])
try:
    report=json.loads(src.read_text(encoding='utf-8'))
    if not isinstance(report,dict): raise ValueError('verifier report is not an object')
except Exception as exc:
    report={'status':'INFRA_ERROR','error':f'verifier emitted invalid JSON: {exc}'}
status=report.get('status')
if status == 'PASS' and rc != 0:
    report={'status':'INFRA_ERROR','error':f'verifier status {status} conflicts with exit code {rc}'}; status='INFRA_ERROR'
elif status == 'FAIL' and rc not in (0,1):
    report={'status':'INFRA_ERROR','error':f'verifier status FAIL conflicts with exit code {rc}'}; status='INFRA_ERROR'
elif status == 'REVIEW_REQUIRED':
    report={'status':'INFRA_ERROR','error':'REVIEW_REQUIRED is no longer a graded terminal status; LLM judge must return PASS or FAIL'}; status='INFRA_ERROR'
elif status not in {'FAIL','PASS','INFRA_ERROR'}:
    report={'status':'INFRA_ERROR','error':f'unsupported status: {status!r}'}; status='INFRA_ERROR'
(logs/'verification.json').write_text(json.dumps(report,ensure_ascii=False)+'\n',encoding='utf-8')
(logs/'raw-verifier.stdout.json').write_text(src.read_text(encoding='utf-8'),encoding='utf-8')
src.unlink(missing_ok=True)
(logs/'reward.txt').unlink(missing_ok=True)
(logs/'reward.json').unlink(missing_ok=True)

def write_multi(rewards):
    if not isinstance(rewards, dict) or not rewards:
        raise ValueError('empty rewards')
    payload = {}
    for key, value in rewards.items():
        if not isinstance(key, str) or not isinstance(value, (int, float)):
            raise ValueError(f'invalid reward entry: {key!r}={value!r}')
        score = float(value)
        if score < -1e-9 or score > 1.0 + 1e-9:
            raise ValueError(f'reward {key!r} out of range: {score}')
        payload[key] = min(1.0, max(0.0, score))
    (logs/'reward.json').write_text(json.dumps(payload, ensure_ascii=False)+'\n', encoding='utf-8')

rewards = report.get('rewards')
reward = report.get('reward')
if status == 'PASS' and isinstance(rewards, dict) and rewards:
    try:
        write_multi(rewards)
        code = 0
    except ValueError as exc:
        report={'status':'INFRA_ERROR','error':f'invalid multi-reward payload: {exc}'}
        (logs/'verification.json').write_text(json.dumps(report,ensure_ascii=False)+'\n',encoding='utf-8')
        (logs/'reward.json').write_text('{"infra_or_pending": 1, "reward": null}\n', encoding='ascii')
        code = 2
elif status in {'PASS','FAIL'} and isinstance(reward, (int, float)):
    (logs/'reward.txt').write_text(f'{float(reward):.6g}\n', encoding='ascii')
    code = 0 if status == 'PASS' else 1
elif status == 'PASS':
    (logs/'reward.txt').write_text('1\n', encoding='ascii'); code=0
elif status == 'FAIL':
    (logs/'reward.txt').write_text('0\n', encoding='ascii'); code=1
else:
    # Infra / pending: leave reward unset rather than scoring a model 0.
    (logs/'reward.json').write_text('{"infra_or_pending": 1, "reward": null}\n', encoding='ascii')
    code=2
raise SystemExit(code)
PY
