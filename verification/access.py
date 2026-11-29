"""Casbin + authoritative SQLite reference for revocation contract tests."""
import secrets
import sqlite3
from threading import RLock
import casbin

MODEL='''
[request_definition]
r = sub, dom, obj, act
[policy_definition]
p = sub, dom, obj, act
[policy_effect]
e = some(where (p.eft == allow))
[matchers]
m = r.sub == p.sub && r.dom == p.dom && r.obj == p.obj && r.act == p.act
'''

class AccessContract:
    def __init__(self,path=':memory:'):
        self.db=sqlite3.connect(path,check_same_thread=False)
        self.lock=RLock();self.dispatched=[]
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS epoch(asset TEXT PRIMARY KEY, version INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS grants(actor TEXT, tenant TEXT, asset TEXT, action TEXT, active INTEGER,
                            PRIMARY KEY(actor,tenant,asset,action));
        CREATE TABLE IF NOT EXISTS tickets(token TEXT PRIMARY KEY, actor TEXT, tenant TEXT, asset TEXT, epoch INTEGER, expires REAL);
        ''')
    def grant(self,actor,tenant,asset,action):
        with self.lock:
            self.db.execute('INSERT OR IGNORE INTO epoch VALUES (?,0)',(asset,))
            self.db.execute('INSERT OR REPLACE INTO grants VALUES (?,?,?,?,1)',(actor,tenant,asset,action));self.db.commit()
    def version(self,asset):
        row=self.db.execute('SELECT version FROM epoch WHERE asset=?',(asset,)).fetchone()
        return row[0] if row else None
    def check(self,actor,tenant,asset,action):
        try:
            model=casbin.Model();model.load_model_from_text(MODEL);e=casbin.Enforcer(model)
            for row in self.db.execute('SELECT actor,tenant,asset,action FROM grants WHERE active=1'):e.add_policy(*row)
            return e.enforce(actor,tenant,asset,action)
        except sqlite3.Error:return False
    def issue(self,actor,tenant,asset,now,ttl=60):
        with self.lock:
            if not 0<ttl<=60:raise ValueError('invalid TTL')
            if not self.check(actor,tenant,asset,'read'):raise PermissionError('denied')
            token=secrets.token_urlsafe(24)
            self.db.execute('INSERT INTO tickets VALUES (?,?,?,?,?,?)',(token,actor,tenant,asset,self.version(asset),now+ttl));self.db.commit()
            return token
    def read_chunk(self,token,actor,tenant,now):
        """Call for every chunk; no reusable positive authorization decision."""
        with self.lock:
            try:
                row=self.db.execute('SELECT actor,tenant,asset,epoch,expires FROM tickets WHERE token=?',(token,)).fetchone()
                if not row or row[0]!=actor or row[1]!=tenant or now>=row[4]:return False
                return row[3]==self.version(row[2]) and self.check(actor,tenant,row[2],'read')
            except sqlite3.Error:return False
    def enqueue(self,actor,tenant,asset):
        with self.lock:
            return {'actor':actor,'tenant':tenant,'asset':asset,'epoch':self.version(asset)}
    def dispatch(self,job):
        """Authorization admission is the linearization point, not completion."""
        with self.lock:
            if job['epoch']!=self.version(job['asset']) or not self.check(job['actor'],job['tenant'],job['asset'],'external_send'):return 'denied'
            self.dispatched.append(dict(job));return 'admitted_inflight'
    def revoke(self,actor,tenant,asset):
        with self.lock:
            self.db.execute('UPDATE grants SET active=0 WHERE actor=? AND tenant=? AND asset=?',(actor,tenant,asset))
            self.db.execute('UPDATE epoch SET version=version+1 WHERE asset=?',(asset,));self.db.commit()
            return {'new_epoch':self.version(asset),'already_admitted':sum(x['asset']==asset for x in self.dispatched),
                    'past_bytes_recalled':False}
