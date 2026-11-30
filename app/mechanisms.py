"""Editable mechanism cards with frozen source anchors and immutable revisions."""
import json
import time
import uuid

from pydantic import Field, ValidationError, model_validator
from typing import Literal

from app.crossover.contracts import Entity, NativeMechanism, NativeRelation, SystemKind
from app.crossover.graph import native_graph_errors
from app.evidence import normalized_text, public_source_key
from app.mechanism_links import MechanismLinks
from app.schemas import ApplicabilityCondition, StrictModel, check_condition_keys
from app.serialization import canonical, digest


class MechanismContent(StrictModel):
    kind: Literal['mechanism', 'model', 'empirical_rule', 'process', 'heuristic'] = 'mechanism'
    title: str = Field(min_length=2, max_length=180)
    mechanism: str = Field(min_length=4, max_length=2000)
    system_kind: SystemKind
    entities: list[Entity] = Field(min_length=2, max_length=12)
    relations: list[NativeRelation] = Field(min_length=1, max_length=12)
    assumptions: list[str] = Field(default_factory=list, max_length=12)
    conditions: list[str] = Field(min_length=1, max_length=12)
    failures: list[str] = Field(min_length=1, max_length=12)
    units: dict[str, str] = Field(default_factory=dict, max_length=12)
    scale: str = Field(default='', max_length=280)
    requirements: list[ApplicabilityCondition] = Field(default_factory=list, max_length=16)
    verification_effort: Literal['standard','specialized','unknown'] = 'unknown'

    @model_validator(mode='after')
    def check_graph(self):
        check_condition_keys(self.requirements)
        body = self.model_dump()
        errors = native_graph_errors(body)
        labels = [normalized_text(e.label) for e in self.entities]
        if any(not label for label in labels) or len(labels) != len(set(labels)):
            errors.append('机制卡实体名称需要明确且互不重复')
        if set(self.units) - {e.entity_id for e in self.entities}:
            errors.append('单位必须绑定机制卡中的实体')
        if not self.mechanism.strip() or not self.title.strip() or not all(
            item.strip() for item in self.assumptions + self.conditions + self.failures
        ):
            errors.append('机制卡的说明、条件和失效边界不得为空')
        if errors:
            raise ValueError('；'.join(errors))
        return self


class MechanismCapture(StrictModel):
    source_id: str = Field(min_length=1, max_length=80)
    locator: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=2, max_length=4000)
    content: MechanismContent


class MechanismRevision(StrictModel):
    expected_version: int = Field(ge=1)
    action: Literal['revise', 'verify', 'withdraw']
    reason: str = Field(min_length=2, max_length=2000)
    content: MechanismContent | None = None
    share_workspace: bool = False
    allow_external_use: bool = False

    @model_validator(mode='after')
    def check_action(self):
        if (self.action == 'revise') != (self.content is not None):
            raise ValueError('修订时需提交机制卡内容')
        if (self.share_workspace or self.allow_external_use) and self.action != 'verify':
            raise ValueError('复用范围需在核验时确认')
        if len(self.reason.strip()) < 2:
            raise ValueError('请填写核验或修订理由')
        return self


class MechanismMerge(StrictModel):
    source_card_id: str = Field(min_length=1, max_length=80)
    source_version: int = Field(ge=1)
    target_version: int = Field(ge=1)
    reason: str = Field(min_length=2, max_length=2000)


def equivalence_key(content):
    entities = {row['entity_id']: (normalized_text(row['label']), row['role_type']) for row in content['entities']}
    relations = sorted((entities[row['from_entity_id']], entities[row['to_entity_id']], row['direction'])
                       for row in content['relations'])
    return digest({
        'kind': content['kind'], 'system_kind': content['system_kind'], 'entities': sorted(entities.values()),
        'mechanism': normalized_text(content['mechanism']),
        'relations': relations, 'units': sorted((entities[key], value.strip()) for key, value in content['units'].items()),
        **{key: sorted(normalized_text(item) for item in content[key]) for key in ('conditions', 'failures', 'assumptions')},
        'scale': content['scale'].strip(), 'requirements': sorted((entry['key'],entry['value'])
            for entry in content.get('requirements', [])),
    })


class MechanismRegistry(MechanismLinks):
    def init_mechanisms(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_mechanism_cards(
            id TEXT PRIMARY KEY, project TEXT NOT NULL, origin_key TEXT NOT NULL,
            UNIQUE(project, origin_key)
        );
        CREATE TABLE IF NOT EXISTS research_mechanism_versions(
            card TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL, shared INTEGER NOT NULL,
            payload TEXT NOT NULL, sha256 TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL,
            PRIMARY KEY(card, version)
        );
        ''')
        self.init_mechanism_links()

    def _read_mechanism_row(self, row):
        payload = json.loads(row['payload'])
        if digest(payload) != row['sha256']:
            raise ValueError('机制卡版本指纹异常')
        return {'id': row['id'], 'project_id': row['project'], 'version': row['version'], 'state': row['state'],
                'shared': bool(row['shared']), 'sha256': row['sha256'], 'reason': row['reason'],
                'created': row['created'], **payload}

    def _mechanism_versions(self, card_id):
        return self.db.execute('''
            SELECT c.id,c.project,v.* FROM research_mechanism_cards c JOIN research_mechanism_versions v ON v.card=c.id
            WHERE c.id=? ORDER BY v.version DESC
        ''', (card_id,))

    def _mechanism_owner(self, project, card_id):
        self.project(project)
        row = self._mechanism_versions(card_id).fetchone()
        if row is None or row['project'] != project:
            raise KeyError('机制卡不存在或当前课题无权修改')
        return self._read_mechanism_row(row)

    def mechanism_history(self, project, card_id):
        self._mechanism_owner(project, card_id)
        return [self._read_mechanism_row(row) for row in self._mechanism_versions(card_id)]

    def mechanism_cards(self, project):
        self.project(project)
        rows = self.db.execute('''
            SELECT c.id,c.project,v.* FROM research_mechanism_cards c JOIN research_mechanism_versions v ON v.card=c.id
            WHERE v.version=(SELECT MAX(version) FROM research_mechanism_versions WHERE card=c.id)
              AND (c.project=? OR (v.state='verified' AND v.shared=1))
            ORDER BY v.created DESC,c.id
        ''', (project,))
        exclusions = {project: self.excluded_evidence(project)}
        cards = []
        for row in rows:
            card = self._read_mechanism_row(row)
            owner = card['project_id']
            if owner not in exclusions:
                exclusions[owner] = self.excluded_evidence(owner)
            card['source_excluded'] = any(item['key'] in exclusions[owner] or item['key'] in exclusions[project]
                                          for item in card['sources'])
            if owner == project or not card['source_excluded']:
                cards.append(card)
        return cards

    def failed_mechanism_transfers(self,project,card_id):
        card=next((item for item in self.mechanism_cards(project) if item['id']==card_id),None)
        if card is None:
            raise KeyError('机制卡不存在或当前课题无权查看')
        origins={(item['discovery_id'],item['native_id']) for item in card['sources'] if item['kind']=='public'}
        related_cards={card_id,*(entry['id'] for entry in card.get('merged_cards',[]))}
        excluded=self.excluded_evidence(project)
        links=[]
        for finding in self._findings(project):
            if finding['kind'] not in ('manual','run','trial') or finding.get('fixture'):
                continue
            context=finding.get('mechanism_context')
            if context is None:
                row=self.db.execute('''SELECT json_extract(payload,'$.native_mechanism') AS native
                                     FROM research_candidates WHERE project=? AND id=?''',(project,finding['candidate_id'])).fetchone()
                context=json.loads(row['native']) if row and row['native'] else {}
            ref=context.get('registry_ref') or {}
            if ref.get('id') not in related_cards and (finding.get('discovery_id'),context.get('native_id')) not in origins:
                continue
            evidence=finding['evidence']
            links.append({**{field:finding.get(field) for field in ('id','candidate_id','discovery_id','frame_id','title',
                'mapping_version','reason','conditions','revisit_when','created','kind')},
                'card_version':ref.get('version'),'source_id':evidence.get('source_id'),
                'locator':evidence.get('locator'),'source_excluded':evidence.get('source_key') in excluded})
        return links

    def verified_mechanism_refs(self, project):
        return {card['id']:{key:card[key] for key in ('version','sha256')}
                for card in self.mechanism_cards(project) if card['state']=='verified' and not card['source_excluded']}

    def frozen_mechanism_cards(self, project, refs):
        if not refs:
            return []
        return [card for card in self.mechanism_cards(project) if card['id'] in refs and card['state']=='verified'
                and not card['source_excluded'] and refs[card['id']]=={key:card[key] for key in ('version','sha256')}]

    def public_mechanism_basis(self, card):
        """Recover the original public quotes and the material someone verified."""
        origin=next((item for item in card['sources'] if item['kind']=='public'),None)
        if not origin:
            return None, None, 'local_only'
        run=self.discovery(card['project_id'],origin['discovery_id'])['result'] or {}
        originals=run.get('native_mechanisms',[])+run.get('reference_mechanisms',[])
        native=next((item for item in originals if item['native_id']==origin['native_id']),None)
        source=next((item for item in run.get('sources',[]) if item['id']==origin['source_id']),None)
        if not native or not source or not source.get('abstract') or public_source_key(source)!=origin['key']:
            return None, None, 'public_basis_missing'
        content=card['content']
        public_keys=('title','mechanism','system_kind','entities','relations','conditions','failures')
        unchanged=all(content[key]==native[key] for key in public_keys)
        if not unchanged and not card.get('allow_external_use'):
            return native, source, 'revision_local_only'
        draft={key:native[key] for key in NativeMechanism.model_fields if key in native}
        draft.update({key:content[key] for key in public_keys})
        try:
            accepted=NativeMechanism.model_validate(draft).model_dump()
        except ValidationError:
            return native, source, 'revision_outside_discovery_contract'
        return accepted, source, 'public_basis'

    def _append_mechanism(self, project, card_id, version, state, shared, payload, reason):
        self.db.execute('INSERT INTO research_mechanism_versions VALUES (?,?,?,?,?,?,?,?)',
            (card_id, version, state, int(shared), canonical(payload), digest(payload), reason, time.time()))
        self.event(project, 'mechanism.versioned', {'card_id': card_id, 'version': version, 'state': state})

    def _capture_mechanism(self, project, origin, content, key):
        with self.lab.tx():
            if origin['key'] in self.excluded_evidence(project):
                raise ValueError('已排除证据不能用来建立机制卡')
            old = self.db.execute('SELECT id FROM research_mechanism_cards WHERE project=? AND origin_key=?',
                                  (project, key)).fetchone()
            if old:
                return self._mechanism_owner(project, old['id'])
            card_id = uuid.uuid4().hex
            self.db.execute('INSERT INTO research_mechanism_cards VALUES (?,?,?)', (card_id, project, key))
            self._append_mechanism(project, card_id, 1, 'draft', False, {'content': content, 'sources': [origin]}, '')
        return self._mechanism_owner(project, card_id)

    def capture_local_mechanism(self, project, body):
        sid, locator, quote = body['source_id'], body['locator'], body['quote']
        key, locations = self.evidence_reference(project, sid, None)
        excerpt = normalized_text(quote)
        if locator not in locations or not excerpt or excerpt not in normalized_text(locations[locator]):
            raise ValueError('引文未在指定位置找到，请核对原文')
        origin = {'key': key, 'source_id': sid, 'locator': locator, 'quote': quote, 'kind': 'local'}
        content = body['content']
        return self._capture_mechanism(project, origin, content, digest([key, locator, excerpt, equivalence_key(content)]))

    def capture_discovered_mechanism(self, project, run_id, native_id):
        run = self.discovery(project, run_id)
        result = run['result'] or {}
        native = next((m for m in result.get('native_mechanisms', []) + result.get('reference_mechanisms', [])
                       if m['native_id'] == native_id and m['qualification']['accepted']), None)
        if native is None:
            raise KeyError('本轮没有可保存的来源机制')
        source = next((item for item in result['sources'] if item['id'] == native['source_id']), None)
        if not source or not source.get('abstract'):
            raise ValueError('缺少带原文的来源记录')
        raw = {
            key: native[key] for key in ('title', 'mechanism', 'system_kind', 'entities', 'relations', 'conditions', 'failures')
        }
        if raw['entities'] and isinstance(raw['entities'][0], str):
            ids = {name: f'E{index}' for index, name in enumerate(raw['entities'], 1)}
            raw['entities'] = [{'entity_id': identifier, 'label': name} for name, identifier in ids.items()]
            raw['relations'] = [{'relation_id': f'R{index}', 'from_entity_id': ids[relation['from_entity']],
                                 'to_entity_id': ids[relation['to_entity']], 'direction': relation['direction']}
                                for index, relation in enumerate(raw['relations'], 1)]
        content = MechanismContent.model_validate(raw).model_dump()
        origin = {'key': public_source_key(source), 'source_id': source['id'], 'discovery_id': run_id,
                  'native_id': native_id, 'locator': 'abstract', 'quote': native['mechanism_quote'],
                  'title': source['title'], 'url': source['url'], 'kind': 'public'}
        return self._capture_mechanism(project, origin, content, digest([origin['key'], native_id]))

    def revise_mechanism(self, project, card_id, revision):
        with self.lab.tx():
            current = self._mechanism_owner(project, card_id)
            if revision['expected_version'] != current['version']:
                raise ValueError('机制卡版本已更新，请重新打开')
            action = revision['action']
            if current['state'] == 'merged' or (current['state'] == 'withdrawn' and action != 'revise'):
                raise ValueError('此机制卡不能直接核验，请先修订有效卡片')
            sources = current['sources']
            shared = revision['share_workspace']
            external = revision.get('allow_external_use',False)
            if action == 'verify':
                excluded = self.excluded_evidence(project)
                if any(item['key'] in excluded for item in sources):
                    raise ValueError('已排除证据不能用于核验机制卡')
                if shared and any(item['kind'] != 'public' for item in sources):
                    raise ValueError('含本机材料的机制卡只能在原课题复用')
                if external and any(item['kind'] != 'public' for item in sources):
                    raise ValueError('含本机材料的机制卡不能发送给外部模型')
            payload = {'content': revision['content'] or current['content'], 'sources': sources, 'allow_external_use': external}
            if current.get('merged_cards'):
                payload['merged_cards'] = current['merged_cards']
            state = {'revise': 'draft', 'verify': 'verified', 'withdraw': 'withdrawn'}[action]
            self._append_mechanism(project, card_id, current['version'] + 1, state, shared, payload, revision['reason'])
        return self._mechanism_owner(project, card_id)

    def merge_mechanisms(self, project, target_id, merge):
        if target_id == merge['source_card_id'] or len(merge['reason'].strip()) < 2:
            raise ValueError('请选择另一张机制卡并填写合并理由')
        with self.lab.tx():
            target = self._mechanism_owner(project, target_id)
            source = self._mechanism_owner(project, merge['source_card_id'])
            if target['version'] != merge['target_version'] or source['version'] != merge['source_version']:
                raise ValueError('机制卡版本已更新，请重新打开')
            if target['state'] != 'verified' or source['state'] != 'verified':
                raise ValueError('只有两张已核验机制卡可以合并')
            if equivalence_key(target['content']) != equivalence_key(source['content']):
                raise ValueError('机制、作用关系或边界不同，请保留为独立卡片')
            exclusions = self.excluded_evidence(project)
            sources = {digest(item): item for item in target['sources'] + source['sources']}
            if any(item['key'] in exclusions for item in sources.values()):
                raise ValueError('含有已排除证据的机制卡不能合并')
            identities = list({item['id']:item for item in [*target.get('merged_cards', []), *source.get('merged_cards', []),
                            {'id': source['id'], 'version': source['version']}]}.values())
            payload = {'content': target['content'], 'sources': list(sources.values()), 'merged_cards': identities,
                       'allow_external_use':target.get('allow_external_use',False) and source.get('allow_external_use',False)}
            self._append_mechanism(project, target_id, target['version'] + 1, 'verified',
                                   target['shared'] and source['shared'], payload, merge['reason'])
            payload = {'content': source['content'], 'sources': source['sources'], 'merged_into': target_id}
            self._append_mechanism(project, source['id'], source['version'] + 1, 'merged', False, payload, merge['reason'])
        return self._mechanism_owner(project, target_id)
