"""Run isolated, unpaid checks and save explicit PASS/FAIL/NOT_RUN results.

Exit 2 means a required execution check could not run. It never means success.
External corpus preflight is opt-in by path; this runner never enables --live.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite-root', type=Path)
    args = parser.parse_args()
    reports = ROOT / 'artifacts' / 'test-results' / 'aispark-p0'
    reports.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for key in ('OPENAI_API_KEY', 'HUB_OPENAI_API_KEY', 'HUB_LLM_API_KEY'):
        env.pop(key, None)
    env.update(PYTHONUTF8='1', HUB_AI_PROFILE='legacy', HUB_PERSONAL_AGENT_ENABLED='false',
               HUB_OPENAI_ENABLED='false', HUB_OPENAI_AUDIO_ENABLED='false', HUB_RUN_LIVE_OPENAI_TESTS='false')
    results = []

    def skipped(name, reason):
        results.append({'name': name, 'status': 'NOT_RUN', 'reason': reason})

    def check(name, command, timeout=180):
        log = reports / (name + '.log')
        try:
            with log.open('w', encoding='utf-8') as output:
                proc = subprocess.run(command, cwd=ROOT, env=env, stdout=output,
                                      stderr=subprocess.STDOUT, timeout=timeout, check=False)
            result = {'name': name, 'status': 'PASS' if proc.returncode == 0 else 'FAIL',
                      'returncode': proc.returncode, 'log': str(log.relative_to(ROOT))}
        except (OSError, subprocess.TimeoutExpired) as exc:
            result = {'name': name, 'status': 'NOT_RUN', 'reason': type(exc).__name__,
                      'log': str(log.relative_to(ROOT))}
        results.append(result)
        print(json.dumps(result), flush=True)
        return result['status'] == 'PASS'

    py = sys.executable
    with tempfile.TemporaryDirectory(prefix='roomhub-p0-') as tmp:
        env['HUB_DATA_DIR'] = tmp
        check('repository', [py, 'scripts/check_repo.py'])
        check('benchmark-policy', [py, 'scripts/check_benchmark_policy.py'])
        # Fail fast before any TestClient/asyncio test can hang in event-loop creation.
        async_ready = check('asyncio-probe', [py, '-c',
            'import asyncio; asyncio.run(asyncio.sleep(0)); print("REAL_EVENT_LOOP_READY")'], timeout=8)
        if importlib.util.find_spec('pytest'):
            if async_ready:
                check('full-pytest', [py, '-m', 'pytest', '-q',
                    '--junitxml=' + str(reports / 'full.xml')], timeout=900)
            else:
                skipped('full-pytest', 'Real asyncio event loop unavailable; no replacement scheduler used.')
                excluded = ('not integration and not unsafe_or_missing_create and not uncertain_grammar '
                    'and not collection_read_executes and not new_mutation_variant and not production_runtime '
                    'and not repeated_manager and not backup_destination')
                check('synchronous-pytest', [py, '-m', 'pytest', '-q',
                    'tests/test_p0_source_plans.py', 'tests/test_food_commands.py',
                    'tests/test_entity_resolver_m3.py', 'tests/test_agent_benchmark_projection.py',
                    'tests/test_semantic_parser_m3.py', 'tests/test_semantic_precision_m32.py',
                    'tests/test_semantic_stability_m31.py', 'tests/test_sqlite_runtime_m340.py',
                    'tests/test_personal_agent.py::TestBudgetGovernor', '-k', excluded,
                    '--junitxml=' + str(reports / 'synchronous.xml')])
        else:
            skipped('full-pytest', 'pytest is unavailable.')
        if async_ready:
            check('http-smoke', [py, 'scripts/live_smoke.py'])
        else:
            skipped('http-smoke', 'Real asyncio event loop unavailable.')
        node = shutil.which('node')
        if node:
            for filename in ('food_expiry_regression.js', 'agent_speech_transport_regression.js',
                             'odyssey_ui_regression.js', 'timer_transport_regression.js'):
                check(filename[:-3], [node, 'scripts/' + filename])
            for filename in ('speech.js', 'client.js', 'manager.js', 'manager-llm.js'):
                check('syntax-' + filename, [node, '--check', 'web/' + filename])
            if check('node-playwright-probe', [node, '-e', 'require("playwright")']):
                check('chromium-demo', [node, 'scripts/p0_browser_regression.js'])
            else:
                skipped('chromium-demo', 'Node Playwright unavailable; configure NODE_PATH or install it.')
        else:
            skipped('javascript', 'Node is unavailable.')
        if args.suite_root:
            check('external-preflight', [py, '-m', 'benchmarks.agent', '--suite-root', str(args.suite_root),
                'preflight', '--suite', 'room_hub_v1', '--agent-mode', 'local_only'])
        else:
            skipped('external-preflight', 'No external room_hub_v1 suite supplied.')
    result = {'scope': 'Isolated synthetic validation, never real audio/provider/device accuracy',
              'paid_api_calls': 0, 'results': results}
    (reports / 'summary.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return 1 if any(r['status'] == 'FAIL' for r in results) else (
        2 if any(r['status'] == 'NOT_RUN' for r in results) else 0)


if __name__ == '__main__':
    raise SystemExit(main())
