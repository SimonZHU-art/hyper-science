"""Durable local workflow. Local OS account is trusted; this is not a network API."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid
from verification.access import AccessContract
from verification.transfer import formal_gates


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Lab:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.auth = AccessContract(str(path))
        self.db = self.auth.db
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, actor TEXT, tenant TEXT, asset TEXT, epoch INTEGER,
          idem TEXT, input_hash TEXT, payload TEXT, state TEXT, result TEXT,
          created REAL, UNIQUE(actor,tenant,idem));
        CREATE TABLE IF NOT EXISTS attempts(
          job TEXT, seq INTEGER, state TEXT, started REAL, ended REAL,
          duration_ms REAL, input_bytes INTEGER, output_bytes INTEGER,
          tokens INTEGER, api_cash REAL, error TEXT, PRIMARY KEY(job,seq));
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT, kind TEXT, at REAL, detail TEXT);
        ''')
        self.db.commit()

    def close(self):
        self.db.close()

    @contextmanager
    def tx(self):
        with self.auth.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def event(self, job, kind, detail=None):
        self.db.execute('INSERT INTO events(job,kind,at,detail) VALUES (?,?,?,?)',
                        (job, kind, time.time(), canonical(detail or {})))

    def owned(self, job, actor, tenant):
        row = self.db.execute('SELECT * FROM jobs WHERE id=?', (job,)).fetchone()
        if not row or row['actor'] != actor or row['tenant'] != tenant:
            raise PermissionError('job denied')
        return row

    def authorized(self, row, action):
        return (row['epoch'] == self.auth.version(row['asset']) and
                self.auth.check(row['actor'], row['tenant'], row['asset'], action))

    def submit(self, case, actor, tenant, asset, idempotency_key):
        with self.tx():
            if not all(self.auth.check(actor, tenant, asset, a) for a in ('read', 'run')):
                raise PermissionError('input denied')
            old = self.db.execute('SELECT * FROM jobs WHERE actor=? AND tenant=? AND idem=?',
                                  (actor, tenant, idempotency_key)).fetchone()
            if old:
                if old['input_hash'] != digest(case) or old['asset'] != asset:
                    raise ValueError('idempotency conflict')
                return old['id']
            job = uuid.uuid4().hex
            self.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                            (job, actor, tenant, asset, self.auth.version(asset), idempotency_key,
                             digest(case), canonical(case), 'queued', None, time.time(),))
            self.event(job, 'submitted', {'input_hash': digest(case)})
            return job

    def run(self, job, actor, tenant, fault=None, executor=None):
        """Synchronous worker. Fault injection is test-only, never a success substitute."""
        with self.tx():
            row = self.owned(job, actor, tenant)
            if row['state'] != 'queued':
                raise ValueError('not queued')
            if not self.authorized(row, 'run') or not self.authorized(row, 'read'):
                self.db.execute("UPDATE jobs SET state='denied' WHERE id=?", (job,))
                self.event(job, 'denied')
                return 'denied'
            seq = self.db.execute('SELECT COUNT(*) FROM attempts WHERE job=?', (job,)).fetchone()[0] + 1
            self.db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                            (job, seq, 'running', time.time(), None, None,
                             len(row['payload'].encode()), 0, 0, 0.0, None))
            self.db.execute("UPDATE jobs SET state='running' WHERE id=?", (job,))
            self.event(job, 'attempt_started', {'attempt': seq})
        # The committed running row survives process termination.
        start = time.perf_counter()
        if fault == 'interrupt':
            raise KeyboardInterrupt('simulated interrupted worker')
        result, error = None, None
        try:
            if fault == 'timeout':
                raise TimeoutError('injected connector deadline')
            result = (executor or formal_gates)(json.loads(row['payload']))
        except Exception as exc:
            error = type(exc).__name__ + ': ' + str(exc)
        elapsed = (time.perf_counter() - start) * 1000
        with self.tx():
            fresh = self.owned(job, actor, tenant)
            # An admitted calculation may finish after revoke; its result is withheld.
            denied = not self.authorized(fresh, 'read') or not self.authorized(fresh, 'run')
            state = 'denied' if denied else 'failed' if error else 'completed'
            output = canonical(result) if result is not None else None
            self.db.execute('UPDATE attempts SET state=?,ended=?,duration_ms=?,output_bytes=?,error=? WHERE job=? AND seq=?',
                            (state, time.time(), elapsed, len(output.encode()) if output else 0, error, job, seq))
            self.db.execute('UPDATE jobs SET state=?,result=? WHERE id=?',
                            (state, None if denied else output, job))
            self.event(job, 'attempt_finished', {'attempt': seq, 'state': state})
        return state

    def recover(self):
        """Exclusive local operator recovery: use only with stopped workers."""
        with self.tx():
            jobs = [r[0] for r in self.db.execute("SELECT id FROM jobs WHERE state='running'")]
            for job in jobs:
                self.db.execute("UPDATE attempts SET state='interrupted',ended=?,error='worker interrupted' WHERE job=? AND state='running'",
                                (time.time(), job))
                self.db.execute("UPDATE jobs SET state='failed' WHERE id=?", (job,))
                self.event(job, 'recovered')
        return jobs

    def retry(self, job, actor, tenant):
        with self.tx():
            row = self.owned(job, actor, tenant)
            if row['state'] != 'failed' or not self.authorized(row, 'run'):
                raise ValueError('retry denied')
            self.db.execute("UPDATE jobs SET state='queued' WHERE id=?", (job,))
            self.event(job, 'retry_queued')

    def cancel(self, job, actor, tenant):
        with self.tx():
            row = self.owned(job, actor, tenant)
            if row['state'] != 'queued':
                raise ValueError('only queued tasks cancel synchronously')
            self.db.execute("UPDATE jobs SET state='cancelled' WHERE id=?", (job,))
            self.event(job, 'cancelled')

    def report(self, job, actor, tenant):
        row = self.owned(job, actor, tenant)
        if not self.authorized(row, 'read'):
            raise PermissionError('report denied')
        attempts = [dict(a) for a in self.db.execute('SELECT * FROM attempts WHERE job=? ORDER BY seq', (job,))]
        events = [dict(a) for a in self.db.execute('SELECT * FROM events WHERE job=? ORDER BY seq', (job,))]
        return {'schema_version': '1.0', 'prototype_version': '0.1.0-technical',
                'nature': 'formal_engineering_fixture_not_scientific_discovery',
                'job': dict(row), 'attempts': attempts, 'events': events,
                'meter': {'attempt_count': len(attempts), 'tokens': sum(a['tokens'] for a in attempts),
                          'api_cash': sum(a['api_cash'] for a in attempts),
                          'input_bytes': sum(a['input_bytes'] for a in attempts),
                          'output_bytes': sum(a['output_bytes'] for a in attempts),
                          'measured_duration_ms': sum(a['duration_ms'] or 0 for a in attempts),
                          'duration_unknown_attempts': sum(a['duration_ms'] is None for a in attempts),
                          'human_research_minutes': None, 'model_calls': 0,
                          'cash_scope': 'external API only; local equipment/time not priced'}}

    def export(self, job, actor, tenant, destination):
        report = self.report(job, actor, tenant)
        package = {'report': report, 'sha256': digest(report),
                   'rights': 'project-owned synthetic input; upstream sources are links only',
                   'authorization': 'not included; fresh grants required after import'}
        destination = Path(destination)
        if destination.exists():
            raise FileExistsError(destination)
        destination.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding='utf-8')
        return package

    def import_case(self, package, actor, tenant, asset, key):
        if digest(package['report']) != package['sha256']:
            raise ValueError('package hash mismatch')
        # Recreate only the case, never the old authorization or asserted result.
        return self.submit(json.loads(package['report']['job']['payload']), actor, tenant, asset, key)

    def backup(self, destination):
        destination = Path(destination)
        if destination.exists():
            raise FileExistsError(destination)
        with sqlite3.connect(destination) as dst:
            self.db.backup(dst)

    def verify_meter(self, job, actor, tenant):
        r = self.report(job, actor, tenant)
        starts = sum(e['kind'] == 'attempt_started' for e in r['events'])
        attempts = r['attempts']
        if starts != len(attempts) or [a['seq'] for a in attempts] != list(range(1, starts + 1)):
            raise ValueError('missing or duplicate attempt ledger')
        if any(a['tokens'] != 0 or a['api_cash'] != 0 for a in attempts):
            raise ValueError('local formal connector cannot bill model tokens')
        if any(a['state'] == 'running' for a in attempts) and r['job']['state'] != 'running':
            raise ValueError('orphan running attempt')
        return {'attempts': starts, 'state': r['job']['state'], 'meter_consistent': True}
