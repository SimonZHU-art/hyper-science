"""Versioned research objects sharing the proven local task/ACL database."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import time
import uuid
from pypdf import PdfReader
from prototype.core import Lab, canonical, digest
from app.domain import draft_frame, validate_frame, generate_candidates
from app.validation import parse_dataset, compute_validation
from app.crossover.assets import DiscoveryAssets
from app.crossover.decision_memory import with_failure_origin
from app.crossover.workspace import TransferWorkspace
from app.crossover.boundary_workspace import BoundaryWorkspace
from app.crossover.study_workspace import StudyWorkspace
from app.crossover.selection import SelectionWorkspace
from app.crossover.authority import AuthorityWorkspace
from app.crossover.trial_workspace import TrialWorkspace
from app.crossover.revisit import RevisitWorkspace, effective_frame
from app.embeddings import semantic_scores
from app.evidence import ResearchEvidence, local_source_key, normalized_text
from app.frame_structure import validate_target_structure
from app.fulltext import FulltextUnavailable, parse_jats_document
from app.mechanisms import MechanismRegistry
from app.ocr import OcrWorkspace
from app.pdf_tables import PdfTableWorkspace

ACTOR='local-researcher'
TENANT='local-workspace'
MAX_BYTES=8*1024*1024


def ident():return uuid.uuid4().hex
def unpack(row):return json.loads(row['payload'])


class ResearchStore(DiscoveryAssets, ResearchEvidence, MechanismRegistry, TransferWorkspace, StudyWorkspace,
                    SelectionWorkspace, RevisitWorkspace, AuthorityWorkspace, OcrWorkspace, TrialWorkspace, BoundaryWorkspace,
                    PdfTableWorkspace):
    def __init__(self,path):
        self.path=Path(path);self.lab=Lab(path);self.db=self.lab.db
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_projects(id TEXT PRIMARY KEY,owner TEXT,payload TEXT,created REAL,updated REAL);
        CREATE TABLE IF NOT EXISTS research_briefs(id TEXT PRIMARY KEY,project TEXT,seq INTEGER,payload TEXT,created REAL,UNIQUE(project,seq));
        CREATE TABLE IF NOT EXISTS research_frames(id TEXT PRIMARY KEY,project TEXT,seq INTEGER,payload TEXT,confirmed INTEGER,created REAL,UNIQUE(project,seq));
        CREATE TABLE IF NOT EXISTS research_sources(id TEXT PRIMARY KEY,project TEXT,name TEXT,mime TEXT,sha256 TEXT,content BLOB,payload TEXT,created REAL,UNIQUE(project,sha256));
        CREATE VIRTUAL TABLE IF NOT EXISTS research_text USING fts5(content,source_id UNINDEXED,project_id UNINDEXED,locator UNINDEXED);
        CREATE TABLE IF NOT EXISTS research_candidates(id TEXT PRIMARY KEY,project TEXT,frame TEXT,payload TEXT,decision TEXT,reason TEXT,created REAL);
        CREATE TABLE IF NOT EXISTS research_plans(id TEXT PRIMARY KEY,project TEXT,frame TEXT,candidate TEXT,payload TEXT,sha256 TEXT,created REAL);
        CREATE TABLE IF NOT EXISTS research_run_refs(job TEXT PRIMARY KEY,project TEXT,plan TEXT);
        CREATE TABLE IF NOT EXISTS research_assets(id TEXT PRIMARY KEY,project TEXT,run TEXT,version INTEGER,payload TEXT,sha256 TEXT,created REAL,UNIQUE(project,run));
        CREATE TABLE IF NOT EXISTS research_sessions(token_hash TEXT PRIMARY KEY,csrf TEXT,expires REAL);
        CREATE TABLE IF NOT EXISTS research_model_calls(id TEXT PRIMARY KEY,project TEXT,model TEXT,state TEXT,usage TEXT,receipt TEXT,duration_ms REAL,error TEXT,created REAL);
        CREATE TABLE IF NOT EXISTS research_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,kind TEXT,detail TEXT,created REAL);
        CREATE INDEX IF NOT EXISTS research_candidate_events ON research_events(project, json_extract(detail,'$.candidate_id'), seq)
            WHERE kind='candidate.decided';
        CREATE TABLE IF NOT EXISTS research_topic_drafts(id TEXT PRIMARY KEY,question_hash TEXT,payload TEXT,sha256 TEXT,created REAL);
        ''')
        self.db.commit()
        self.init_discoveries()
        self.init_ocr()
        self.init_pdf_tables()
        self.init_evidence()
        self.init_mechanisms()
        self.init_transfer_workspace()
        self.init_boundary_workspace()
        self.init_study_workspace()
        self.init_selection_workspace()
        self.init_revisit_workspace()
        self.init_authority_workspace()
        self.init_trials()

    def close(self):self.lab.close()

    def event(self,project,kind,detail):
        return self.db.execute('INSERT INTO research_events(project,kind,detail,created) VALUES (?,?,?,?)',
                               (project,kind,canonical(detail),time.time())).lastrowid

    def project(self,project):
        r=self.db.execute('SELECT * FROM research_projects WHERE id=? AND owner=?',(project,ACTOR)).fetchone()
        if not r:raise KeyError('课题不存在或不可访问')
        return {'id':r['id'],**unpack(r),'created':r['created'],'updated':r['updated']}

    def list_projects(self):
        return [self.project(r[0]) for r in self.db.execute('SELECT id FROM research_projects WHERE owner=? ORDER BY updated DESC',(ACTOR,))]

    def save_topic_draft(self,question,review,model_result):
        identifier=ident()
        draft={**review,'model':model_result['model'],'usage':model_result['usage'],
                'receipt':model_result['external_receipt_id']}
        with self.lab.tx():
            self.db.execute('INSERT INTO research_topic_drafts VALUES (?,?,?,?,?)',
                            (identifier,digest(question),canonical(draft),digest(draft),time.time()))
        return {'id':identifier,**draft}

    def _adopt_topic_part(self,identifier,question,part):
        row=self.db.execute('SELECT * FROM research_topic_drafts WHERE id=?',(identifier,)).fetchone()
        if not row or row['question_hash']!=digest(question):
            raise ValueError('研究问题已变更，请重新生成或改用手动填写。')
        draft=unpack(row)
        if digest(draft)!=row['sha256'] or draft[part] is None:
            raise ValueError('所选研究建议尚不可采用，请重新生成或手动补充。')
        return draft

    def create_project(self,brief,*,draft_adoption=None):
        project=ident();now=time.time()
        initial_frame=None
        provenance={}
        for part in ('brief','frame'):
            identifier=(draft_adoption or {}).get(f'{part}_draft_id')
            if identifier:
                draft=self._adopt_topic_part(identifier,brief['question'],part)
                mode='adopted'
                if part=='frame':
                    initial_frame=draft['frame']
                    validate_frame(initial_frame)
                    validate_target_structure(initial_frame)
                elif any(brief[key]!=value for key,value in draft['brief'].items()):
                    mode='edited'
                provenance[part]={'draft_id':identifier,'policy':draft['policy'],'policy_hash':draft['policy_hash'],'mode':mode}
        frame=draft_frame(brief['question']+' '+brief.get('goal','')) if initial_frame is None else initial_frame
        with self.lab.tx():
            self.db.execute('INSERT INTO research_projects VALUES (?,?,?,?,?)',(project,ACTOR,canonical(brief),now,now))
            self.db.execute('INSERT INTO research_briefs VALUES (?,?,?,?,?)',(ident(),project,1,canonical(brief),now))
            self.db.execute('INSERT INTO research_frames VALUES (?,?,?,?,?,?)',(ident(),project,1,canonical(frame),0,now))
            self.event(project,'project.created',{'brief_hash':digest(brief),**({'topic_draft':provenance} if provenance else {})})
        return self.detail(project)

    def revise_project(self,project,brief):
        self.project(project);now=time.time()
        with self.lab.tx():
            seq=(self.db.execute('SELECT MAX(seq) FROM research_briefs WHERE project=?',(project,)).fetchone()[0] or 0)+1
            self.db.execute('INSERT INTO research_briefs VALUES (?,?,?,?,?)',(ident(),project,seq,canonical(brief),now))
            self.db.execute('UPDATE research_projects SET payload=?,updated=? WHERE id=?',(canonical(brief),now,project))
            fseq=self.db.execute('SELECT MAX(seq) FROM research_frames WHERE project=?',(project,)).fetchone()[0]+1
            self.db.execute('INSERT INTO research_frames VALUES (?,?,?,?,?,?)',(ident(),project,fseq,canonical(draft_frame(brief['question']+' '+brief.get('goal',''))),0,now))
            self.event(project,'brief.revised',{'version':seq,'brief_hash':digest(brief),'downstream':'new frame requires confirmation; old runs/assets preserved'})
        return self.detail(project)

    def frame(self,project,frame_id=None):
        self.project(project)
        r=self.db.execute('SELECT * FROM research_frames WHERE project=? '+('AND id=? ' if frame_id else '')+'ORDER BY seq DESC LIMIT 1',
                          (project,frame_id) if frame_id else (project,)).fetchone()
        if not r:raise KeyError('问题结构版本不存在')
        return {'id':r['id'],'version':r['seq'],'confirmed':bool(r['confirmed']),**unpack(r)}

    def problem_history(self,project):
        self.project(project)
        briefs=[{'id':row['id'],'version':row['seq'],'created':row['created'],**unpack(row)} for row in self.db.execute(
            'SELECT * FROM research_briefs WHERE project=? ORDER BY seq',(project,))]
        frames=[]
        for row in self.db.execute('SELECT * FROM research_frames WHERE project=? ORDER BY seq DESC',(project,)):
            brief=next((item for item in reversed(briefs) if item['created']<=row['created']),None)
            frames.append({'id':row['id'],'version':row['seq'],'confirmed':bool(row['confirmed']),
                           'created':row['created'],'brief_id':brief['id'] if brief else None,**unpack(row)})
        return {'original_brief':briefs[0] if briefs else None,'briefs':briefs,'frames':frames}

    def confirm_frame(self,project,frame,confirmed):
        validate_frame(frame)
        validate_target_structure(frame)
        with self.lab.tx():
            prior=self.frame(project)
            self._review_frame_items(project,frame.get('review_items', []))
            if confirmed and prior['confirmed'] and self.condition_profile(project,prior['id']):
                def frame_content(value):
                    content={key:item for key,item in value.items() if key not in ('id','version','confirmed')}
                    content['review_items']=[{key:item for key,item in row.items() if key!='target_aliases' or item}
                                             for row in value.get('review_items',[])]
                    return content

                if frame_content(frame)==frame_content(prior):
                    return self.detail(project)
            seq=self.db.execute('SELECT MAX(seq) FROM research_frames WHERE project=?',(project,)).fetchone()[0]+1
            fid=ident();self.db.execute('INSERT INTO research_frames VALUES (?,?,?,?,?,?)',(fid,project,seq,canonical(frame),int(confirmed),time.time()))
            self.db.execute('UPDATE research_projects SET updated=? WHERE id=?',(time.time(),project))
            self.event(project,'problem.versioned',{'frame_id':fid,'version':seq,'confirmed_by_user':confirmed})
            if confirmed and effective_frame(frame)!=effective_frame(prior):
                self.trigger_new_frame(project,fid)
        return self.detail(project)

    def _review_frame_items(self,project,items):
        brief=self.project(project)
        originals=[normalized_text(brief[key]) for key in ('question','goal','baseline','constraints')]
        by_id={item['id']:item for item in items}
        if len(by_id)!=len(items):
            raise ValueError('结构复核项的标识必须唯一')
        excluded=self.excluded_evidence(project) if items else {}
        for item in items:
            question_quote=item.get('question_quote')
            if question_quote and question_quote not in brief['question']:
                raise ValueError('结构复核项的摘录未在当前研究问题中找到')
            if question_quote and item['basis']=='question' and item['label'] not in question_quote:
                raise ValueError('直接来自问句的复核项须使用摘录中的原文')
            evidence=item.get('evidence')
            if item['basis']=='material':
                if evidence is None:
                    raise ValueError('材料支持项必须选取原文及定位：'+item['label'])
                key,locations=self.evidence_reference(project,evidence['source_id'],None)
                passage=normalized_text(locations.get(evidence['locator'],''))
                quote=normalized_text(evidence['quote'])
                if key in excluded or not quote or quote not in passage:
                    raise ValueError('原文未在有效材料的指定位置找到：'+item['label'])
            elif evidence is not None:
                raise ValueError('请在标为材料支持后附上原文定位')
            if item['basis']=='question' and not any(normalized_text(item['label']) in value for value in originals):
                raise ValueError('该条内容未在原问题、目标、基线或约束中找到：'+item['label'])
            conflict=item.get('conflict_with')
            if conflict and (conflict==item['id'] or item['kind'] not in ('goal','constraint')
                or by_id.get(conflict,{}).get('kind') not in ('goal','constraint')):
                raise ValueError('冲突必须连接两个不同的目标或约束')

    def source(self,project,source_id,include_content=False):
        self.project(project)
        r=self.db.execute('SELECT * FROM research_sources WHERE project=? AND id=?',(project,source_id)).fetchone()
        if not r:raise KeyError('材料不存在或不可访问')
        data={'id':r['id'],'name':r['name'],'mime':r['mime'],'sha256':r['sha256'],**unpack(r)}
        if data['mime']=='application/pdf':
            data['ocr_pages']=self._ocr_records(project,source_id)
            data['pages']=[*data['pages'],*(item['reviewed'] for item in data['ocr_pages'] if item.get('reviewed'))]
            data['pdf_tables']=self._pdf_table_records(project,source_id)
            data['pages'].extend(span for entry in data['pdf_tables'] for review in entry['reviews']
                                 for span in self._pdf_table_spans(entry['page'],review['seq'],review))
        if include_content:data['content']=bytes(r['content'])
        return data

    def ingest(self,project,name,content,rights,nature='user_provided',metadata=None):
        self.project(project)
        if not rights.strip():raise ValueError('请确认材料使用权限与限制')
        if not 0<len(content)<=MAX_BYTES:raise ValueError('文件为空或超过8MB')
        name=Path(name.replace('\\','/')).name[:180];suffix=Path(name).suffix.lower()
        sha=hashlib.sha256(content).hexdigest()
        old=self.db.execute('SELECT id FROM research_sources WHERE project=? AND sha256=?',(project,sha)).fetchone()
        if old:return self.source(project,old['id'])
        pages=[];gaps=[];rows=None;parser='utf8/csv'
        if suffix=='.pdf':
            reader=PdfReader(io.BytesIO(content))
            if reader.is_encrypted:raise ValueError('暂不支持加密PDF，请提供可读取且有权使用的文件')
            if len(reader.pages)>100:raise ValueError('prototype单份PDF最多100页，请拆分相关章节')
            for i,page in enumerate(reader.pages):
                text=(page.extract_text() or '')[:60000]
                pages.append({'locator':f'第{i+1}页','text':text,'reading_scope':'pdf_text' if text.strip() else 'text_unavailable'})
            if not any(p['text'].strip() for p in pages):gaps.append('PDF没有可提取文本，可能需要OCR；当前不推定已阅读正文。')
            mime='application/pdf'
            parser='pypdf'
        elif suffix in ('.txt','.md','.csv'):
            try:text=content.decode('utf-8-sig')
            except UnicodeDecodeError:raise ValueError('请使用UTF-8编码的文本或CSV')
            if len(text)>1500000:raise ValueError('文本过大，请拆分相关内容')
            if suffix=='.csv':rows=parse_dataset(text)
            lines=text.splitlines()
            for i in range(0,len(lines),30):pages.append({'locator':f'第{i+1}—{min(i+30,len(lines))}行','text':'\n'.join(lines[i:i+30])})
            mime='text/csv' if suffix=='.csv' else 'text/plain'
        elif suffix=='.json' and metadata and metadata.get('provider')=='Crossref':
            text=content.decode('utf-8');pages=[{'locator':'Crossref元数据；未获取论文全文','text':text,'reading_scope':'bibliographic_metadata'}];mime='application/json'
            parser='crossref_metadata'
        elif suffix=='.xml' and metadata and metadata.get('provider')=='Europe PMC':
            try:pages,_,gaps=parse_jats_document(content,metadata['doi'])
            except FulltextUnavailable as exc:raise ValueError('开放全文未通过身份、许可或正文检查') from exc
            mime='application/xml';parser='jats'
            metadata={**metadata,'structured_spans':True}
        else:raise ValueError('支持PDF、TXT、Markdown与drive/flow格式的CSV')
        payload={'rights':rights,'nature':nature,'pages':pages,'gaps':gaps,'metadata':metadata or {},
                 'dataset':{'count':len(rows),'preview':rows[:8]} if rows else None,
                 'parser':parser,'external_model_allowed':False}
        sid=ident()
        with self.lab.tx():
            old=self.db.execute('SELECT id FROM research_sources WHERE project=? AND sha256=?',(project,sha)).fetchone()
            if old:return self.source(project,old['id'])
            self.db.execute('INSERT INTO research_sources VALUES (?,?,?,?,?,?,?,?)',(sid,project,name,mime,sha,content,canonical(payload),time.time()))
            for p in pages:self.db.execute('INSERT INTO research_text(content,source_id,project_id,locator) VALUES (?,?,?,?)',(p['text'],sid,project,p['locator']))
            self.event(project,'asset.ingested',{'source_id':sid,'sha256':sha,'nature':nature,'parser':payload['parser']})
            self.trigger_new_material(project,sid)
        return self.source(project,sid)

    def augment_open_fulltext(self,project,sid):
        """Add structured spans to older imports while keeping original citations."""
        with self.lab.tx():
            source=self.source(project,sid,include_content=True)
            if source['nature']!='open_access_fulltext' or source['mime']!='application/xml':
                raise ValueError('请选择已导入的开放 XML 正文')
            if local_source_key(source) in self.excluded_evidence(project):
                raise ValueError('请先恢复此材料的证据使用范围')
            if not source['metadata'].get('structured_spans'):
                try:
                    parsed,_,gaps=parse_jats_document(source['content'],source['metadata']['doi'])
                except FulltextUnavailable as exc:
                    raise ValueError('开放全文未通过身份、许可或正文检查') from exc
                data=unpack(self.db.execute('SELECT payload FROM research_sources WHERE project=? AND id=?',
                                            (project,sid)).fetchone())
                taken={page['locator'] for page in data['pages']}
                spans=[page for page in parsed if page['reading_scope']!='fulltext_paragraph' and page['locator'] not in taken]
                data['pages'].extend(spans)
                data['gaps']=list(dict.fromkeys([*data['gaps'],*gaps]))
                data['metadata']['structured_spans']=True
                self.db.execute('UPDATE research_sources SET payload=? WHERE project=? AND id=?',(canonical(data),project,sid))
                self.db.executemany('INSERT INTO research_text VALUES (?,?,?,?)',
                                    [(span['text'],sid,project,span['locator']) for span in spans])
                self.event(project,'evidence.structured_spans_added',{'source_id':sid,'count':len(spans)})
                self.trigger_new_material(project,sid)
        return self.source(project,sid)

    def saved_reference(self,project,doi,*,metadata_only=False):
        self.project(project)
        excluded=set(self.excluded_local_source_ids(project))
        rows=self.db.execute('''SELECT id,json_extract(payload,'$.nature') AS nature,
            json_extract(payload,'$.metadata.provider') AS provider FROM research_sources
            WHERE project=? AND lower(json_extract(payload,'$.metadata.doi'))=?
            ORDER BY nature='open_access_fulltext' DESC, created DESC''',(project,doi))
        for row in rows:
            if row['id'] in excluded:
                continue
            if (row['nature'],row['provider'])==('bibliographic_metadata','Crossref') or (
                not metadata_only and (row['nature'],row['provider'])==('open_access_fulltext','Europe PMC')
            ):
                return self.source(project,row['id'])
        return None

    def reference_history(self,project):
        self.project(project)
        rows=self.db.execute('''SELECT seq,kind,created,detail FROM research_events WHERE project=?
            AND kind IN ('evidence.reference_search','evidence.reference_checked','evidence.fulltext_checked')
            ORDER BY seq DESC LIMIT 25''',(project,))
        return [{'seq':row['seq'],'kind':row['kind'],'created':row['created'],**json.loads(row['detail'])}
                for row in rows]

    def search(self,project,query):
        self.project(project)
        tokens=re.findall(r'[\w\u4e00-\u9fff]+',query)[:8]
        if not tokens:return []
        match=' OR '.join('"'+t.replace('"','')+'"' for t in tokens)
        excluded = canonical(self.excluded_local_source_ids(project))
        rows=self.db.execute('''
            SELECT t.source_id,s.name AS source_name,t.locator,substr(t.content,1,3000) AS text,
                CASE WHEN json_extract(s.payload,'$.nature')='bibliographic_metadata' THEN 'bibliographic_metadata'
                WHEN s.mime='application/pdf' AND t.locator LIKE '% · OCR' THEN 'ocr_reviewed'
                WHEN s.mime='application/pdf' AND t.locator LIKE '% · 已核对表格 %行' THEN 'pdf_table_reviewed'
                WHEN s.mime='application/xml' AND t.locator LIKE '正文表格 %行' THEN 'fulltext_table_row'
                WHEN s.mime='application/xml' AND t.locator LIKE '正文公式 %' THEN 'fulltext_formula'
                ELSE 'local_fulltext' END AS kind,bm25(research_text) AS rank FROM research_text t
            JOIN research_sources s ON s.id=t.source_id AND s.project=t.project_id
            WHERE research_text MATCH ? AND t.project_id=? AND t.source_id NOT IN (SELECT value FROM json_each(?))
            ORDER BY rank LIMIT 12
        ''',(match,project,excluded)).fetchall()
        return [dict(row) for row in rows]

    def hybrid_search(self,project,query):
        self.project(project)
        excluded=canonical(self.excluded_local_source_ids(project))
        where="t.project_id=? AND t.source_id NOT IN (SELECT value FROM json_each(?)) AND length(trim(t.content))>0"
        limit=240
        rows=self.db.execute(f'''SELECT t.source_id, t.locator, substr(t.content,1,3000) AS text, s.name AS source_name,
            CASE WHEN json_extract(s.payload,'$.nature')='bibliographic_metadata' THEN 'bibliographic_metadata'
            WHEN s.mime='application/pdf' AND t.locator LIKE '% · OCR' THEN 'ocr_reviewed'
            WHEN s.mime='application/pdf' AND t.locator LIKE '% · 已核对表格 %行' THEN 'pdf_table_reviewed'
            WHEN s.mime='application/xml' AND t.locator LIKE '正文表格 %行' THEN 'fulltext_table_row'
            WHEN s.mime='application/xml' AND t.locator LIKE '正文公式 %' THEN 'fulltext_formula'
            ELSE 'local_fulltext' END AS kind, COUNT(*) OVER () AS eligible_count
            FROM research_text t JOIN research_sources s ON s.id=t.source_id AND s.project=t.project_id
            WHERE {where} ORDER BY t.rowid DESC LIMIT ?''',(project,excluded,limit)).fetchall()
        hits={}
        for rank,row in enumerate(self.search(project,query),1):
            hits[row['source_id'],row['locator']]={**row,'rank':1/(10+rank),'routes':['keyword']}
        scores, backend=semantic_scores(query,[row['text'] for row in rows])
        scored=sorted(((score,row) for score,row in zip(scores,rows,strict=True) if score is not None),
                      key=lambda entry:entry[0],reverse=True)
        for rank,(score,row) in enumerate(scored[:12],1):
            key=row['source_id'],row['locator']
            entry=hits.setdefault(key,{**{k:row[k] for k in ('source_id','source_name','locator','text','kind')},'rank':0,'routes':[]})
            entry['rank']+=1/(10+rank)
            entry['routes'].append('semantic')
            entry['semantic_similarity']=score
        selected=sorted(hits.values(),key=lambda hit:hit['rank'],reverse=True)[:12]
        # Exclusion may have changed while the local CPU model was ranking.
        current=set(self.excluded_local_source_ids(project))
        return {'results':[item for item in selected if item['source_id'] not in current],
                'vector':backend,'scope':{'eligible_segments':rows[0]['eligible_count'] if rows else 0,
                    'vector_segments':len(rows),'segment_character_limit':3000,'result_limit':12}}

    def candidates(self,project):
        frame=self.frame(project)
        records=[self._candidate_record(row) for row in self.db.execute(
            'SELECT * FROM research_candidates WHERE project=? AND frame=? ORDER BY created',(project,frame['id']))]
        if records and (signatures:=self.negative_signatures(project,frame)):
            for candidate in records:
                if match:=self.matching_negative(project,candidate,frame,signatures):
                    candidate['negative_match']=match
        return records

    def _candidate_record(self, row, *, include_transfer=True):
        last = self.db.execute('''
            SELECT json_extract(detail,'$.revisit_when') FROM research_events
            WHERE project=? AND kind='candidate.decided' AND json_extract(detail,'$.candidate_id')=?
            ORDER BY seq DESC LIMIT 1
        ''',(row['project'],row['id'])).fetchone()
        record={'id':row['id'],'frame_id':row['frame'],**unpack(row),'decision':row['decision'],
                'decision_reason':row['reason'],'revisit_when':(last[0] or '') if last else ''}
        native=record.get('native_mechanism') or {}
        if record.get('discovery_id') and native.get('source_id') and not native.get('origin_fingerprint'):
            sources=self._frozen_public_sources(row['project'],record['discovery_id'])
            record=with_failure_origin(record,sources.get(native['source_id']))
        if not include_transfer:return record
        candidate=self.overlay_study(row['project'],self.overlay_transfer(row['project'],record))
        if (notice:=candidate.get('possible_negative_repeat')) and not self.failure_notice_eligible(row['project'],notice):
            candidate.pop('possible_negative_repeat',None)
        if candidate.get('native_mechanism'):
            if linked:=self.linked_failure_reviews(row['project'],[candidate]).get(candidate['id']):
                candidate.update(linked_negative_repeat=linked,linked_negative_state_key=digest(linked))
        if findings:=self.candidate_findings(row['project'],row['id']):
            candidate['negative_state_key']=digest(findings)
        if candidate.get('transfer_sha256'):
            trials=self.trial_records(row['project'],row['id'])
            if trials:
                candidate['trial_state_key']=digest(trials)
                candidate['trial_counts']={'registered':len(trials),'completed':sum(not item['cancelled'] and item['validated'] for item in trials)}
        return candidate

    def generate(self,project):
        frame=self.frame(project)
        if not frame['confirmed']:raise ValueError('请先确认课题结构，再生成候选')
        existing=self.candidates(project)
        if existing:return {'candidates':existing,'gaps':[],'trace':['reused_existing_frame_candidates']}
        result=generate_candidates(frame,frame['id'])
        with self.lab.tx():
            for c in result['candidates']:
                self.db.execute('INSERT INTO research_candidates VALUES (?,?,?,?,?,?,?)',(ident(),project,frame['id'],canonical(c),'undecided','',time.time()))
            self.event(project,'mapping.proposed',{'frame_id':frame['id'],'count':len(result['candidates']),'trace':result['trace'],'gaps':result['gaps']})
        return {'candidates':self.candidates(project),'gaps':result['gaps'],'trace':result['trace']}

    def candidate(self,project,cid,*,include_transfer=True):
        self.project(project)
        r=self.db.execute('SELECT * FROM research_candidates WHERE id=? AND project=?',(cid,project)).fetchone()
        if not r:raise KeyError('候选不存在或不可访问')
        return self._candidate_record(r,include_transfer=include_transfer)

    def apply_model_advice(self,project,frame_id,result):
        if self.frame(project)['id']!=frame_id:raise ValueError('问题版本已改变，模型讨论保留为调用记录，未覆盖当前候选')
        with self.lab.tx():
            for advice in result['advice']['candidates']:
                row=self.db.execute('SELECT * FROM research_candidates WHERE project=? AND frame=? AND id=?',(project,frame_id,advice['candidate_id'])).fetchone()
                if not row:raise ValueError('模型引用了当前课题以外的候选')
                payload=unpack(row)
                payload['model_advice']={**advice,'model':result['model'],'receipt':result['external_receipt_id'],
                                         'evidence_kind':'model_discussion_not_independent_review','scientific_status':'not_run'}
                # Advice cannot mutate authority, gates, original mappings,
                # citations or controlled review states.
                self.db.execute('UPDATE research_candidates SET payload=? WHERE id=?',(canonical(payload),row['id']))
                self.event(project,'model.crossover_advice',{'candidate_id':row['id'],'advice':payload['model_advice']})
        return self.candidates(project)

    def decide(self,project,cid,decision):
        with self.lab.tx():
            c=self.candidate(project,cid)
            frame=self.frame(project)
            if c['frame_id']!=frame['id']:raise ValueError('问题结构已更新，请使用当前版本候选')
            assessment=self.selection_assessment(project,c)
            if decision['action']=='adopt':
                self._review_frame_items(project,frame.get('review_items', []))
                if any(item.get('conflict_with') for item in frame.get('review_items', [])):
                    raise ValueError('当前结构存在研究者标注的目标或约束冲突，请先复核问题结构')
                self.check_transfer_source_access(project,c)
                if ((c.get('transfer_assessment') or {}).get('action')=='blocked' or
                    (c.get('condition_state') or {}).get('status')=='not_met'):
                    raise ValueError('当前映射有明确冲突，请修订或暂存后再选择')
                if assessment.get('negative_match'):
                    raise ValueError('同一研究条件下已有负例，请先复核并登记有效变化')
                if c.get('origin')=='active_discovery' and assessment['gate']=='blocked':
                    raise ValueError('当前候选有明确不满足的研究门槛')
                self.check_composition_access(project,c)
            self.db.execute('UPDATE research_candidates SET decision=?,reason=? WHERE id=?',(decision['action'],decision['reason'],cid))
            sequence=self.event(project,'candidate.decided',{'candidate_id':cid,'frame_id':frame['id'],
                'transfer_version':c.get('transfer_version'),'study_revision':c.get('study_revision'),
                'assessment':assessment,'scope':'exploration_only','disagrees':decision['action']!=assessment['advice'],**decision})
            if decision['action']=='reject':self.record_decision_negative(project,c,frame,decision,sequence)
        return self.candidate(project,cid)

    def create_plan(self,project,data):
        candidate=self.candidate(project,data['candidate_id']);frame=self.frame(project)
        if candidate.get('origin')=='active_discovery':raise ValueError('主动迁移候选只有待执行实验方案；尚未接入相应执行适配器，不能套用线性数据验证器')
        if candidate['frame_id']!=frame['id']:raise ValueError('候选已因问题版本变化而待复核')
        if candidate['decision']!='adopt':raise ValueError('请先选择采用该候选，并记录理由')
        if not data['exploratory_consent']:raise ValueError('需要确认仅执行数据一致性检查，不替代专业判断')
        checks=candidate['gates']['results']
        if any(checks.get(k)=='not_met' for k in ('DN02','DN03','DN04')):raise ValueError('必要结构/单位/前提已不满足，不能执行当前验证')
        source=self.source(project,data['dataset_id'],True)
        excluded=self.excluded_local_source_ids(project)
        if source['id'] in excluded:raise ValueError('已排除的材料不能作为验证数据')
        if source['mime']!='text/csv':raise ValueError('请选择CSV观测数据')
        rows=parse_dataset(source['content'].decode('utf-8-sig'))
        if len(rows)<data['minimum_points']:raise ValueError('数据少于计划要求的最小点数')
        payload={**data,'frame_ref':frame['id'],'frame_version':frame['version'],'candidate_snapshot':candidate,
                 'dataset_hash':source['sha256'],'data_nature':source['nature'],
                 'validation_kind':'exploratory_data_consistency','scientific_review':'not_run',
                 'method':'proportional-model-lstsq-v1','units':frame['variables'],'brief_snapshot':self.project(project),
                  'source_refs':[{'id':r['id'],'sha256':r['sha256']} for r in self.db.execute('SELECT id,sha256 FROM research_sources WHERE project=? ORDER BY created',(project,)) if r['id'] not in excluded]}
        pid=ident();sha=digest(payload)
        with self.lab.tx():
            self.db.execute('INSERT INTO research_plans VALUES (?,?,?,?,?,?,?)',(pid,project,frame['id'],data['candidate_id'],canonical(payload),sha,time.time()))
            self.event(project,'plan.frozen',{'plan_id':pid,'sha256':sha,'user_confirmed':True})
        for action in ('read','run'):self.lab.auth.grant(ACTOR,TENANT,'plan:'+pid,action)
        return {'id':pid,'sha256':sha,**payload}

    def plan(self,project,pid):
        self.project(project);r=self.db.execute('SELECT * FROM research_plans WHERE id=? AND project=?',(pid,project)).fetchone()
        if not r:raise KeyError('验证计划不存在')
        return {'id':r['id'],'sha256':r['sha256'],**unpack(r)}

    def start_run(self,project,pid,key):
        plan=self.plan(project,pid)
        if plan['frame_ref']!=self.frame(project)['id']:raise ValueError('课题结构已更新，请重新确认计划')
        candidate=self.candidate(project,plan['candidate_id'])
        if candidate['decision']!='adopt':
            raise ValueError('当前候选的验证选择已变更，请重新确认')
        if candidate.get('condition_state')!=plan.get('candidate_snapshot',{}).get('condition_state'):
            raise ValueError('适用条件或依据已更新，请重新冻结验证计划')
        if plan['dataset_id'] in self.excluded_local_source_ids(project):raise ValueError('已排除的材料不能作为验证数据')
        source=self.source(project,plan['dataset_id'],True)
        if source['sha256']!=plan['dataset_hash']:raise ValueError('数据已改变，需要重新冻结计划')
        p={k:v for k,v in plan.items() if k not in ('id','sha256')}
        payload={'plan':p,'plan_hash':plan['sha256'],'rows':parse_dataset(source['content'].decode('utf-8-sig')),
                 'dataset_hash':source['sha256'],'data_nature':source['nature']}
        job=self.lab.submit(payload,ACTOR,TENANT,'plan:'+pid,key)
        with self.lab.tx():self.db.execute('INSERT OR IGNORE INTO research_run_refs VALUES (?,?,?)',(job,project,pid))
        return self.run(project,job)

    def execute(self,job):
        row=self.db.execute('SELECT project FROM research_run_refs WHERE job=?',(job,)).fetchone()
        if not row:raise KeyError('运行缺少已授权的研究计划')
        project=row['project']

        def execute_frozen(payload):
            plan=payload['plan']
            candidate=self.candidate(project,plan['candidate_id'])
            if self.frame(project)['id']!=plan['frame_ref'] or candidate['decision']!='adopt':
                raise ValueError('验证工作在实际执行前失去当前候选授权')
            if candidate.get('condition_state')!=plan.get('candidate_snapshot',{}).get('condition_state'):
                raise ValueError('适用条件或依据在执行前已更新')
            if plan['dataset_id'] in self.excluded_local_source_ids(project):
                raise ValueError('验证数据在实际执行前已被排除')
            return compute_validation(payload)

        result=self.lab.run(job,ACTOR,TENANT,executor=execute_frozen)
        self.record_run_negative(project,job)
        return result

    def run(self,project,job):
        self.project(project)
        r=self.db.execute('SELECT * FROM research_run_refs WHERE job=? AND project=?',(job,project)).fetchone()
        if not r:raise KeyError('运行不存在或不可访问')
        report=self.lab.report(job,ACTOR,TENANT)
        return {'id':job,'plan_id':r['plan'],'state':report['job']['state'],'created':report['job']['created'],
                'result':json.loads(report['job']['result']) if report['job']['result'] else None,
                'attempts':report['attempts'],'meter':report['meter'],'events':report['events']}

    def save_asset(self,project,data):
        run=self.run(project,data['run_id'])
        if run['state']!='completed' or not run['result']:raise ValueError('请等待验证完成，技术失败不能保存为科研结论')
        if run['result'].get('outcome')=='against_model':self.record_run_negative(project,run['id'])
        old=self.db.execute('SELECT id FROM research_assets WHERE project=? AND run=?',(project,run['id'])).fetchone()
        if old:return self.asset(project,old['id'])
        plan=self.plan(project,run['plan_id']);brief=plan['brief_snapshot']
        source=self.source(project,plan['dataset_id'])
        snapshot={'title':data['title'],'note':data['note'],'brief':brief,'frame':self.frame(project,plan['frame_ref']),
          'candidate':plan['candidate_snapshot'],'plan':plan,'run':run,
          'sources':[self.source(project,r['id']) for r in plan['source_refs']],
          'data_nature':source['nature'],'scientific_status':'needs_domain_review',
          'contribution':{'actor':ACTOR,'roles':['question_definition','mapping_selection','validation_execution'],'confirmation':'local_self_record_not_authorship_ruling'},
          'model_calls':[dict(r) for r in self.db.execute('SELECT model,state,usage,receipt,duration_ms,error,created FROM research_model_calls WHERE project=? ORDER BY created',(project,))],
          'visibility':'private','prototype_version':'0.2.0-prototype','created':time.time()}
        finding=self.db.execute('SELECT id FROM research_negative_findings WHERE project=? AND origin=?',
                                (project,'run:'+run['id'])).fetchone()
        if finding:snapshot['negative_finding_id']=finding['id']
        aid=ident()
        with self.lab.tx():
            version=self.db.execute('SELECT COUNT(*) FROM research_assets WHERE project=?',(project,)).fetchone()[0]+1
            self.db.execute('INSERT INTO research_assets VALUES (?,?,?,?,?,?,?)',(aid,project,run['id'],version,canonical(snapshot),digest(snapshot),time.time()))
            self.event(project,'research.version_saved',{'asset_id':aid,'version':version,'run_id':run['id'],'sha256':digest(snapshot)})
        return self.asset(project,aid)

    def asset(self,project,aid):
        self.project(project);r=self.db.execute('SELECT * FROM research_assets WHERE project=? AND id=?',(project,aid)).fetchone()
        if not r:raise KeyError('资产不存在或不可访问')
        data=unpack(r)
        if digest(data)!=r['sha256']:raise ValueError('研究资产内容hash异常')
        return {'id':r['id'],'version':r['version'],'sha256':r['sha256'],**data}

    def detail(self,project):
        p=self.project(project)
        return {'project':p,'frame':self.frame(project),'candidates':self.candidates(project),
          'discoveries':self.discoveries(project),'discovery_history':self.discovery_history(project),
          'sources':[self.source(project,r[0]) for r in self.db.execute('SELECT id FROM research_sources WHERE project=? ORDER BY created DESC',(project,))],
          'plans':[self.plan(project,r[0]) for r in self.db.execute('SELECT id FROM research_plans WHERE project=? ORDER BY created DESC',(project,))],
          'runs':[self.run(project,r[0]) for r in self.db.execute('SELECT job FROM research_run_refs WHERE project=? ORDER BY rowid DESC',(project,))],
          'assets':[dict(r) for r in self.db.execute(
              """SELECT id,version,sha256,created,json_extract(payload,'$.title') AS title,
                 COALESCE(json_extract(payload,'$.kind'),'validation_result') AS kind,
                 json_extract(payload,'$.candidate_id') AS candidate_id,
                 json_extract(payload,'$.transfer_state_key') AS transfer_state_key,
                 json_extract(payload,'$.trial_state_key') AS trial_state_key,
                 json_extract(payload,'$.negative_state_key') AS negative_state_key,
                 json_extract(payload,'$.linked_negative_state_key') AS linked_negative_state_key
                 FROM research_assets WHERE project=? ORDER BY version DESC""",(project,))],
          'model_calls':[dict(r) for r in self.db.execute('SELECT model,state,usage,receipt,duration_ms,error,created FROM research_model_calls WHERE project=? ORDER BY created',(project,))],
          'events':[dict(r) for r in self.db.execute('SELECT kind,detail,created FROM research_events WHERE project=? ORDER BY seq DESC LIMIT 40',(project,))]}
