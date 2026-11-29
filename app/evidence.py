"""Project-scoped, append-only decisions about frozen evidence sources."""
import re
import time
from unicodedata import normalize


def normalized_text(value):
    return ' '.join(normalize('NFKC', value).casefold().split())


def public_source_key(record):
    doi = normalized_text(record.get('doi') or '')
    doi = re.sub(r'^https?://(?:dx\.)?doi\.org/|^doi:\s*', '', doi).rstrip('/')
    if doi:
        return 'doi:' + doi
    url = (record.get('url') or '').strip().rstrip('/')
    return 'url:' + url if url else 'title:' + normalized_text(record.get('title') or '')


def local_source_key(source):
    metadata = source.get('metadata') or {}
    if metadata.get('doi'):
        return public_source_key(metadata)
    return 'file:' + source['sha256']


def candidate_source_ids(candidate):
    proposal = candidate.get('proposal') or {}
    ids = {evidence['source_id'] for evidence in proposal.get('evidence', [])}
    ids.update(proposal.get('prior_work_ids', []))
    if candidate.get('native_mechanism'):
        ids.add(candidate['native_mechanism']['source_id'])
    if candidate.get('challenge'):
        ids.update(candidate['challenge'].get('source_ids', []))
    ids.update(row['source_id'] for row in (candidate.get('prior_work') or {}).get('matrix',[]) if row.get('anchor'))
    ids.update(row['anchor']['source_id'] for row in (candidate.get('study') or {}).get('predictions',[])
               if row.get('anchor') and row.get('source_scope')!='project_material')
    return ids


class ResearchEvidence:
    def init_evidence(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_evidence_reviews(
            seq INTEGER PRIMARY KEY, project TEXT NOT NULL, source_key TEXT NOT NULL,
            source_id TEXT NOT NULL, discovery_id TEXT, state TEXT NOT NULL, action TEXT NOT NULL,
            locator TEXT, quote TEXT, reason TEXT NOT NULL, created REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS research_evidence_reviews_key
            ON research_evidence_reviews(project, source_key, seq DESC);
        ''')

    def evidence_reference(self, project, source_id, discovery_id):
        if discovery_id is None:
            source = self.source(project, source_id)
            return local_source_key(source), {page['locator']: page['text'] for page in source['pages']}
        discovery = self.discovery(project, discovery_id)
        result = discovery['result'] or {}
        source = next((entry for entry in result.get('sources', []) if entry['id'] == source_id), None)
        if source is None:
            raise KeyError('本轮没有这个来源')
        locations = {'title': source['title']}
        if source.get('abstract'):
            locations['abstract'] = source['abstract']
        return public_source_key(source), locations

    def evidence_review_summary(self, project, key):
        latest = self.db.execute(
            'SELECT state,seq FROM research_evidence_reviews WHERE project=? AND source_key=? ORDER BY seq DESC LIMIT 1',
            (project, key),
        ).fetchone()
        return dict(latest) if latest else {'state': 'included', 'seq': None}

    def evidence_review(self, project, source_id, discovery_id=None):
        key, locations = self.evidence_reference(project, source_id, discovery_id)
        history = self.db.execute('''
            SELECT seq,source_id,discovery_id,state,action,locator,quote,reason,created
            FROM research_evidence_reviews WHERE project=? AND source_key=? ORDER BY seq DESC
        ''', (project, key))
        return {**self.evidence_review_summary(project, key), 'locators': list(locations),
                'history': [dict(row) for row in history]}

    def review_evidence(self, project, source_id, discovery_id, review):
        key, locations = self.evidence_reference(project, source_id, discovery_id)
        action = review['action']
        reason = review['reason'].strip()
        if len(reason) < 2:
            raise ValueError('请填写依据')
        locator, quote = review.get('locator'), review.get('quote')
        if action == 'annotate':
            if locator not in locations or not quote or not normalized_text(quote) or (
                normalized_text(quote) not in normalized_text(locations[locator])
            ):
                raise ValueError('引文未在指定位置找到，请核对原文')
        elif locator or quote:
            raise ValueError('排除或恢复请填写理由；带定位的说明可单独保存')
        with self.lab.tx():
            current = self.evidence_review_summary(project, key)
            if current['seq'] != review.get('expected_seq'):
                raise ValueError('证据状态已更新，请重新读取后再操作')
            state = {'include': 'included', 'exclude': 'excluded'}.get(action, current['state'])
            change = self.db.execute('''
                INSERT INTO research_evidence_reviews
                (project,source_key,source_id,discovery_id,state,action,locator,quote,reason,created)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            ''', (project, key, source_id, discovery_id, state, action, locator, quote, reason, time.time()))
            self.event(project, 'evidence.reviewed', {
                'revision': change.lastrowid, 'source_id': source_id,
                'discovery_id': discovery_id, 'action': action, 'state': state,
            })
            self.trigger_source_review(project,source_id,key,action,change.lastrowid)
        return self.evidence_review(project, source_id, discovery_id)

    def excluded_evidence(self, project):
        return {
            row['source_key']: row['seq']
            for row in self.db.execute('''
                SELECT source_key,seq FROM research_evidence_reviews
                WHERE project=? AND state='excluded' AND seq IN (
                    SELECT MAX(seq) FROM research_evidence_reviews WHERE project=? GROUP BY source_key
                )
            ''', (project, project))
        }

    def excluded_local_source_ids(self, project):
        exclusions = self.excluded_evidence(project)
        if not exclusions:
            return []
        return [row['id'] for row in self.db.execute('''
            SELECT id,sha256,json_extract(payload,'$.metadata.doi') AS doi
            FROM research_sources WHERE project=?
        ''', (project,)) if local_source_key({'sha256': row['sha256'], 'metadata': {'doi': row['doi']}}) in exclusions]
