"""Fresh-environment acceptance with denominators, receipts and reuse measurements.

Same author, distinct OS/interpreter/storage/input trials. No independent human review.
"""
import argparse
from copy import deepcopy
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
from prototype.core import Lab, digest

ROOT = Path(__file__).resolve().parents[1]


def run(destination, label):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    t0, cpu0 = time.perf_counter(), time.process_time()
    lab = Lab(destination/'lab.db')
    for action in ('read', 'run'): lab.auth.grant('operator', label, 'own-fixtures', action)
    checks, tasks = [], []

    def check(name, condition, detail=None):
        checks.append({'name': name, 'passed': bool(condition), 'detail': detail})
        if not condition: raise AssertionError(name)

    def deny(name, f, error=PermissionError):
        try: f()
        except error: check(name, True)
        else: check(name, False)

    def submit(case, key):
        job = lab.submit(case, 'operator', label, 'own-fixtures', key)
        tasks.append(job)
        return job

    def execute(job, fault=None): return lab.run(job, 'operator', label, fault)
    def report(job): return lab.report(job, 'operator', label)
    fixtures = []
    for i in range(1, 7):
        c = json.loads((ROOT/f'fixtures/transfer/F{i:02}.json').read_text(encoding='utf-8'))
        # Linux trial uses fresh IDs and positive normalizer magnitudes; expected gate
        # states remain frozen, and are never derived from checker output.
        if label != 'windows-primary':
            c['id'] = label + '-' + c['id']
            for f in ('source_frame', 'target_frame'):
                for n in c[f]['nodes']:
                    if n.get('normalizer'): n['normalizer']['value'] *= 7
        fixtures.append(c)
        j = submit(c, 'formal-'+str(i)); check('complete-'+str(i), execute(j) == 'completed')
        actual = json.loads(report(j)['job']['result'])
        check('frozen-outcome-'+str(i), all(actual[k] == v for k,v in c['expected'].items()),
              {'input_sha256': digest(c), 'formal_status': actual['formal_status']})
    normal = fixtures[0]
    j = submit(normal, 'timeout'); check('timeout-recorded', execute(j, 'timeout') == 'failed')
    lab.retry(j, 'operator', label); check('retry-completed', execute(j) == 'completed')
    check('failed-attempt-included', [a['state'] for a in report(j)['attempts']] == ['failed', 'completed'])
    j = submit(normal, 'interrupt')
    child = "from prototype.core import Lab;import sys;l=Lab(sys.argv[1]);l.run(sys.argv[2],'operator',sys.argv[3],fault='interrupt')"
    p = subprocess.run([sys.executable, '-c', child, str(destination/'lab.db'), j, label], cwd=ROOT, capture_output=True)
    check('child-interrupted', p.returncode != 0)
    lab.close(); lab = Lab(destination/'lab.db')
    check('interruption-persisted', report(j)['job']['state'] == 'running')
    check('recovery-found-task', lab.recover() == [j])
    lab.retry(j, 'operator', label); execute(j)
    check('unknown-interrupted-duration-visible', report(j)['meter']['duration_unknown_attempts'] == 1)
    j = submit(normal, 'cancel'); lab.cancel(j, 'operator', label)
    deny('cancel-cannot-run', lambda: execute(j), ValueError)
    check('cancel-zero-attempts', report(j)['meter']['attempt_count'] == 0)
    deny('cross-tenant-read', lambda: lab.report(tasks[0], 'operator', 'other'))
    deny('cross-actor-run', lambda: lab.run(tasks[0], 'other', label))
    original = tasks[0]
    package = lab.export(original, 'operator', label, destination/'research-package.json')
    fresh = Lab(destination/'imported.db')
    deny('import-needs-new-grants', lambda: fresh.import_case(package, 'new-owner', 'new-tenant', 'new-asset', 'import'))
    for action in ('read', 'run'): fresh.auth.grant('new-owner', 'new-tenant', 'new-asset', action)
    imported = fresh.import_case(package, 'new-owner', 'new-tenant', 'new-asset', 'import')
    fresh.run(imported, 'new-owner', 'new-tenant')
    check('import-recomputed-same-result', fresh.report(imported, 'new-owner', 'new-tenant')['job']['result'] == report(original)['job']['result'])
    corrupted = deepcopy(package); corrupted['report']['job']['input_hash'] = 'corrupted'
    deny('corrupted-export-rejected', lambda: fresh.import_case(corrupted, 'new-owner', 'new-tenant', 'new-asset', 'bad'), ValueError)
    fresh.close()
    # Measure repeated retrieval against actual fresh computation, not hypothetical
    # development hours. The scope is local formal output reuse on the same fixture.
    reuse = []
    for n in range(3):
        c = fixtures[n]
        start = time.perf_counter(); new = submit(c, 'fresh-reuse-'+str(n)); execute(new)
        full_ms = (time.perf_counter()-start)*1000
        start = time.perf_counter()
        old = lab.submit(c, 'operator', label, 'own-fixtures', 'formal-'+str(n+1))
        cached = report(old)
        cached_ms = (time.perf_counter()-start)*1000
        check('reuse-no-recompute-'+str(n), cached['job']['result'] == report(new)['job']['result'] and cached['meter']['attempt_count'] == 1)
        reuse.append({'fresh_ms': full_ms, 'cached_ms': cached_ms, 'fresh_attempts': 1, 'extra_cached_attempts': 0})
    for job in tasks: lab.verify_meter(job, 'operator', label)
    check('all-task-ledgers-consistent', True, {'tasks': len(tasks)})
    lab.backup(destination/'snapshot.db')
    restored = Lab(destination/'snapshot.db')
    check('live-backup-restored', restored.report(original, 'operator', label) == report(original))
    restored.db.execute('DELETE FROM attempts WHERE job=?', (original,)); restored.db.commit()
    deny('meter-deletion-detected', lambda: restored.verify_meter(original, 'operator', label), ValueError)
    restored.close()
    ledgers = [report(j) for j in tasks]
    queued = submit(normal, 'revoke')
    token = lab.auth.issue('operator', label, 'own-fixtures', time.time())
    check('ticket-valid-before-revoke', lab.auth.read_chunk(token, 'operator', label, time.time()))
    lab.auth.revoke('operator', label, 'own-fixtures')
    check('queued-denied-after-revoke', execute(queued) == 'denied')
    check('old-ticket-denied', not lab.auth.read_chunk(token, 'operator', label, time.time()))
    deny('completed-report-withheld-after-revoke', lambda: report(original))
    for action in ('read', 'run'): lab.auth.grant('operator', label, 'own-fixtures', action)
    deny('regrant-does-not-revive-old-job', lambda: report(original))
    lab.db.close()
    check('auth-database-failure-closes-access', not lab.auth.check('operator', label, 'own-fixtures', 'read'))
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for directory in ('prototype', 'verification', 'specs') for p in (ROOT/directory).glob('*')
              if p.is_file() and p.suffix in ('.py', '.json', '.txt')}
    result = {'execution_status': 'succeeded', 'label': label, 'same_author': True,
              'independence_scope': 'OS/interpreter/fresh database and input trial; no independent reviewer or user',
              'platform': platform.platform(), 'python': sys.version,
              'packages': {k: md.version(k) for k in ('jsonschema','Pint','networkx','scipy','casbin','pytest')},
              'passed': len(checks), 'denominator': len(checks), 'checks': checks,
              'jobs': len(tasks), 'attempts': sum(len(r['attempts']) for r in ledgers),
              'ledger_scope': 'all tasks before revoke plus one authorization-denied admission with no attempt',
              'attempt_states': {s: sum(a['state']==s for r in ledgers for a in r['attempts'])
                                 for s in ('completed','failed','interrupted','running')},
              'wall_seconds': time.perf_counter()-t0, 'main_process_cpu_seconds': time.process_time()-cpu0,
              'tokens': sum(r['meter']['tokens'] for r in ledgers), 'external_api_cash_CNY': 0,
              'human_research_minutes': None, 'local_equipment_and_authoring_cost_CNY': None,
              'reuse_observations': reuse, 'source_hashes': hashes,
              'scientific_validation': 'not_run', 'professional_user_feedback': 'deferred_until_prototype'}
    (destination/'receipt.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    (destination/'task-ledgers.json').write_text(json.dumps(ledgers, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('label','execution_status','passed','denominator','jobs','attempts','wall_seconds')}, ensure_ascii=False))


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--out', required=True); p.add_argument('--label', required=True)
    args = p.parse_args(); run(args.out, args.label)
