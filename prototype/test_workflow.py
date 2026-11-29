"""Persistence, isolation, failure and recovery acceptance on synthetic inputs."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import pytest
from prototype.core import Lab

ROOT = Path(__file__).resolve().parents[1]


def case():
    return json.loads((ROOT/'fixtures/transfer/F01.json').read_text(encoding='utf-8'))


def ready(path):
    lab = Lab(path)
    for action in ('read', 'run'):
        lab.auth.grant('a', 't', 'source', action)
    return lab


def test_persistence_idempotency_and_conflict(tmp_path):
    path = tmp_path/'lab.db'; lab = ready(path)
    job = lab.submit(case(), 'a', 't', 'source', 'one')
    assert lab.submit(case(), 'a', 't', 'source', 'one') == job
    c = case(); c['id'] = 'other'
    with pytest.raises(ValueError): lab.submit(c, 'a', 't', 'source', 'one')
    assert lab.run(job, 'a', 't') == 'completed'
    before = lab.report(job, 'a', 't'); lab.close()
    lab = Lab(path)
    assert lab.report(job, 'a', 't') == before
    assert json.loads(before['job']['result'])['auto_execute'] is False
    lab.close()


def test_timeout_retry_includes_failed_attempt(tmp_path):
    lab = ready(tmp_path/'lab.db'); job = lab.submit(case(), 'a', 't', 'source', 'retry')
    assert lab.run(job, 'a', 't', fault='timeout') == 'failed'
    lab.retry(job, 'a', 't'); assert lab.run(job, 'a', 't') == 'completed'
    r = lab.report(job, 'a', 't')
    assert [a['state'] for a in r['attempts']] == ['failed', 'completed']
    assert r['meter']['input_bytes'] == 2*len(r['job']['payload'].encode())
    assert r['meter']['tokens'] == 0 and r['meter']['api_cash'] == 0
    assert lab.verify_meter(job, 'a', 't')['attempts'] == 2
    lab.close()


def test_process_interrupt_reopen_recover(tmp_path):
    path = tmp_path/'lab.db'; lab = ready(path)
    job = lab.submit(case(), 'a', 't', 'source', 'interrupt'); lab.close()
    code = "from prototype.core import Lab;import sys;l=Lab(sys.argv[1]);l.run(sys.argv[2],'a','t',fault='interrupt')"
    run = subprocess.run([sys.executable, '-c', code, str(path), job], cwd=ROOT, capture_output=True)
    assert run.returncode != 0
    lab = Lab(path); assert lab.report(job, 'a', 't')['job']['state'] == 'running'
    assert lab.recover() == [job]; lab.retry(job, 'a', 't'); lab.run(job, 'a', 't')
    r = lab.report(job, 'a', 't')
    assert [a['state'] for a in r['attempts']] == ['interrupted', 'completed']
    assert r['meter']['duration_unknown_attempts'] == 1
    assert lab.verify_meter(job, 'a', 't')['meter_consistent']
    lab.close()


def test_cancel_and_tenant_actor_isolation(tmp_path):
    lab = ready(tmp_path/'lab.db'); job = lab.submit(case(), 'a', 't', 'source', 'cancel')
    for actor, tenant in [('b', 't'), ('a', 'other')]:
        with pytest.raises(PermissionError): lab.report(job, actor, tenant)
        with pytest.raises(PermissionError): lab.run(job, actor, tenant)
    lab.cancel(job, 'a', 't')
    with pytest.raises(ValueError): lab.run(job, 'a', 't')
    assert lab.verify_meter(job, 'a', 't')['attempts'] == 0
    lab.close()


def test_revoke_persists_and_queued_job_stays_denied(tmp_path):
    path = tmp_path/'lab.db'; lab = ready(path)
    job = lab.submit(case(), 'a', 't', 'source', 'revoke')
    lab.auth.revoke('a', 't', 'source'); lab.close(); lab = Lab(path)
    assert lab.run(job, 'a', 't') == 'denied'
    with pytest.raises(PermissionError): lab.report(job, 'a', 't')
    for action in ('read', 'run'): lab.auth.grant('a', 't', 'source', action)
    with pytest.raises(PermissionError): lab.report(job, 'a', 't')
    lab.close()


def test_export_import_integrity_and_fresh_authorization(tmp_path):
    lab = ready(tmp_path/'lab.db'); job = lab.submit(case(), 'a', 't', 'source', 'export')
    lab.run(job, 'a', 't'); package = lab.export(job, 'a', 't', tmp_path/'package.json')
    fresh = Lab(tmp_path/'fresh.db')
    with pytest.raises(PermissionError): fresh.import_case(package, 'a', 't', 'new', 'import')
    for action in ('read', 'run'): fresh.auth.grant('a', 't', 'new', action)
    new = fresh.import_case(package, 'a', 't', 'new', 'import')
    fresh.run(new, 'a', 't')
    assert fresh.report(new, 'a', 't')['job']['result'] == lab.report(job, 'a', 't')['job']['result']
    broken = deepcopy(package); broken['report']['job']['state'] = 'forged'
    with pytest.raises(ValueError): fresh.import_case(broken, 'a', 't', 'new', 'bad')
    fresh.close(); lab.close()


def test_live_backup_restores_and_detects_deleted_meter(tmp_path):
    lab = ready(tmp_path/'lab.db'); job = lab.submit(case(), 'a', 't', 'source', 'backup')
    lab.run(job, 'a', 't'); before = lab.report(job, 'a', 't')
    lab.backup(tmp_path/'backup.db')
    restored = Lab(tmp_path/'backup.db')
    assert restored.report(job, 'a', 't') == before
    restored.db.execute('DELETE FROM attempts WHERE job=?', (job,)); restored.db.commit()
    with pytest.raises(ValueError): restored.verify_meter(job, 'a', 't')
    restored.close(); lab.close()


def test_missing_dependency_failure_record_and_retry(tmp_path, monkeypatch):
    import prototype.core as core
    original = core.formal_gates
    def unavailable(_): raise ImportError('injected dependency unavailable')
    lab = ready(tmp_path/'lab.db'); job = lab.submit(case(), 'a', 't', 'source', 'dep')
    monkeypatch.setattr(core, 'formal_gates', unavailable)
    assert lab.run(job, 'a', 't') == 'failed'
    monkeypatch.setattr(core, 'formal_gates', original)
    lab.retry(job, 'a', 't'); assert lab.run(job, 'a', 't') == 'completed'
    assert lab.verify_meter(job, 'a', 't')['attempts'] == 2
    lab.close()
