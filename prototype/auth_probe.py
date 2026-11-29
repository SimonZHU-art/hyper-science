"""Cross-process negative authorization scenarios, separate from general probe.

The barrier pauses a real admitted local calculation; it does not replace the
authorization code or assert a scientific outcome. Operator must use fresh paths.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
from prototype.core import Lab

ROOT = Path(__file__).resolve().parents[1]


def wait_for(path, seconds=15):
    deadline = time.monotonic() + seconds
    while not path.exists():
        if time.monotonic() > deadline: raise TimeoutError(str(path))
        time.sleep(.02)


def worker(db, job, signals, hold):
    import prototype.core as core
    real = core.formal_gates
    signals = Path(signals)
    def barrier(case):
        (signals/'admitted').write_text('committed running attempt', encoding='utf-8')
        if hold: wait_for(signals/'release')
        return real(case)
    core.formal_gates = barrier
    lab = Lab(db)
    try: lab.run(job, 'alice', 'tenant-a')
    finally: lab.close()


def probe(out):
    out = Path(out); out.mkdir(parents=True, exist_ok=False)
    signals = out/'signals'; signals.mkdir()
    path = out/'lab.db'; lab = Lab(path)
    for action in ('read','run'): lab.auth.grant('alice','tenant-a','mechanism',action)
    case = json.loads((ROOT/'fixtures/transfer/F02.json').read_text(encoding='utf-8'))
    job = lab.submit(case,'alice','tenant-a','mechanism','admitted-race')
    checks = []
    def check(name, condition):
        checks.append({'name':name,'passed':bool(condition)})
        if not condition: raise AssertionError(name)
    cmd = [sys.executable,'-m','prototype.auth_probe','worker',str(path),job,str(signals)]
    child = subprocess.Popen(cmd+['--hold'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        wait_for(signals/'admitted')
        check('worker-admitted-before-revoke',lab.report(job,'alice','tenant-a')['job']['state']=='running')
        # An independent process attempts to admit the same task while the first
        # is outside its transaction doing work. It must not create attempt #2.
        duplicate = subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=20)
        check('second-worker-rejected',duplicate.returncode!=0)
        check('single-admitted-attempt',lab.db.execute('SELECT COUNT(*) FROM attempts WHERE job=?',(job,)).fetchone()[0]==1)
        # The revoke is committed on this separate connection after the child
        # has begun. The child must consult this changed authority on finish.
        old_ticket = lab.auth.issue('alice','tenant-a','mechanism',time.time())
        lab.auth.revoke('alice','tenant-a','mechanism')
        (signals/'release').write_text('continue calculation after revoke',encoding='utf-8')
        _, err = child.communicate(timeout=20)
        check('admitted-worker-finished-cleanly',child.returncode==0)
        row = lab.db.execute('SELECT state,result FROM jobs WHERE id=?',(job,)).fetchone()
        check('inflight-result-withheld',row['state']=='denied' and row['result'] is None)
        check('denied-attempt-accounted',lab.db.execute('SELECT state FROM attempts WHERE job=?',(job,)).fetchone()[0]=='denied')
        check('old-ticket-denied-after-cross-process-revoke',not lab.auth.read_chunk(old_ticket,'alice','tenant-a',time.time()))
        for action in ('read','run'): lab.auth.grant('alice','tenant-a','mechanism',action)
        try: lab.report(job,'alice','tenant-a')
        except PermissionError: denied=True
        else: denied=False
        check('regrant-does-not-resurrect-admitted-output',denied)
        # New tenant gets a grant to the same asset ID; old job is still bound
        # to both actor and tenant, rather than asset permission alone.
        for action in ('read','run'): lab.auth.grant('alice','tenant-b','mechanism',action)
        try: lab.report(job,'alice','tenant-b')
        except PermissionError: denied=True
        else: denied=False
        check('new-tenant-grant-cannot-read-old-job',denied)
        new = lab.submit(case,'alice','tenant-a','mechanism','fresh-after-regrant')
        check('new-epoch-task-runs',lab.run(new,'alice','tenant-a')=='completed')
        check('fresh-task-keeps-science-review',json.loads(lab.report(new,'alice','tenant-a')['job']['result'])['auto_execute'] is False)
        receipt = {'execution_status':'succeeded','scope':'cross-process admission/revoke/result-withholding and double-admission; local SQLite, not HTTP or distributed service',
                   'same_author':True,'independence_scope':'new failure scenarios, subprocesses, distinct connection, fresh OS run; no independent security reviewer',
                   'platform':platform.platform(),'python':sys.version,'passed':len(checks),'denominator':len(checks),'checks':checks,
                   'database_counts':{t:lab.db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('jobs','attempts','events')},
                   'worker_stderr':err.decode(errors='replace'),
                   'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   'not_verified':['network authentication','HTTP streaming byte cutoff','Postgres/S3 distributed concurrency','compromised trusted OS operator']}
        (out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:receipt[k] for k in ('execution_status','passed','denominator','database_counts')}))
    finally:
        if child.poll() is None: child.kill(); child.communicate()
        lab.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('probe');a.add_argument('--out',required=True)
    a=s.add_parser('worker');a.add_argument('db');a.add_argument('job');a.add_argument('signals');a.add_argument('--hold',action='store_true')
    args=p.parse_args()
    if args.command=='worker':worker(args.db,args.job,args.signals,args.hold)
    else:probe(args.out)
