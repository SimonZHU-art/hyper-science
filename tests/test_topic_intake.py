from copy import deepcopy
import json
import sqlite3

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import frame_for_model
from app.topic_intake import review_topic


QUESTION = '道路中断后，固定车队下比较备选路线能否缩短配送时间？'
PROPOSAL = {
    'brief': {
        'title': '道路中断后的配送对照',
        'focus_quote': '备选路线能否缩短配送时间',
        'goal': '比较备选路线对配送时间的影响。',
        'baseline': {'status': 'suggested', 'text': '只重算最短路线。'},
        'constraints': {'status': 'stated', 'quote': '固定车队', 'text': '已验证三套现场数据。'},
    },
    'frame': {
        'domain': '应急物流',
        'entities': [{'id': 'E1', 'label': '备选路线', 'quote': '备选路线'},
                     {'id': 'E2', 'label': '配送时间'}],
        'relations': [{'source_id': 'E1', 'target_id': 'E2', 'hypothesis': '检查是否减少延迟。'}],
        'observables': [{'entity_id': 'E2', 'description': '准时交付比例。'}],
        'unknowns': ['哪些路段会同时失效？'],
    },
}

TYPED_QUESTION = QUESTION+'记录配送时延（ms）与比较窗口（h），空间尺度待明确。'


def typed_proposal():
    proposal=deepcopy(PROPOSAL)
    proposal['frame'].update(
        relations=[
            {'source_id':'E1','target_id':'E2','hypothesis':'比较是否减少延迟。','quote':'备选路线能否缩短配送时间'},
            {'source_id':'E2','target_id':'E2','hypothesis':'等待时间可能受到前一时段影响。','kind':'feedback'},
        ],
        observables=[
            {'entity_id':'E2','description':'配送时延','quote':'配送时延（ms）','unit':'ms'},
            {'entity_id':'E2','description':'排队时间','quote':'配送时延（ms）','unit':'ms'},
        ],
        review_slots=[
            {'kind':'resource','description':'固定车队','quote':'固定车队'},
            {'kind':'time_scale','description':'比较窗口','quote':'比较窗口（h）','unit':'h'},
            {'kind':'space_scale','description':'空间尺度','quote':'空间尺度待明确','status':'unknown','unit':'km'},
        ],
    )
    return proposal


def test_judgment_copies_stated_text_and_flags_broken_endpoints_independently():
    proposal = deepcopy(PROPOSAL)
    proposal['frame']['relations'][0]['target_id'] = 'E9'
    result = review_topic(proposal, QUESTION, 'zh-CN')
    assert result['brief']['baseline'] == '建议：只重算最短路线。'
    assert result['brief']['constraints'] == '固定车队'
    assert result['frame'] is None and result['checks']['frame']['status'] == 'needs_edit'
    assert any('未定义' in issue for issue in result['checks']['frame']['issues'])

    proposal = deepcopy(PROPOSAL)
    proposal['brief']['focus_quote'] = '我已经证明所有线路稳定'
    result = review_topic(proposal, QUESTION, 'en')
    assert result['brief'] is None and result['checks']['brief']['status'] == 'needs_edit'
    assert result['frame']['linearity'] == 'unknown'
    assert result['frame']['relations'] == ['备选路线 → 配送时间: 检查是否减少延迟。']
    assert result['grounding']['frame']['entities'][0]['quote'] == '备选路线'


def test_question_only_round_trip_records_and_adopts_a_versioned_draft(tmp_path, monkeypatch):
    database = tmp_path / 'topic.db'
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_BASE_URL', 'https://model.example.test/v1')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL', 'test-model')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_API_KEY', 'fixture-key')
    requests = []

    def model_response(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            'id': 'fixture-receipt', 'usage': {'total_tokens': 42},
            'choices': [{'message': {'content': json.dumps(PROPOSAL, ensure_ascii=False)}}],
        })

    original_client = httpx.Client
    with TestClient(create_app(database)) as client:
        session = client.get('/api/session').json()
        client.headers['X-CSRF-Token'] = session['csrf']
        monkeypatch.setattr('app.connectors.httpx.Client',
                            lambda **kwargs: original_client(transport=httpx.MockTransport(model_response), **kwargs))
        assert client.post('/api/topic-drafts', json={'question':QUESTION}).status_code == 422
        assert not requests
        response = client.post('/api/topic-drafts', json={
            'question': QUESTION, 'language': 'en', 'consent_to_send_question': True,
        })
        assert response.status_code == 200, response.text
        draft = response.json()
        assert len(requests)==1 and json.loads(requests[0]['messages'][1]['content'])=={'question':QUESTION}
        assert 'English' in requests[0]['messages'][0]['content']
        assert client.get('/api/projects').json() == []
        payload = {**draft['brief'], 'title':'我修改后的课题名称', 'question':QUESTION,
                   'draft_adoption':{'brief_draft_id':draft['id'], 'frame_draft_id':draft['id']}}
        invalid = client.post('/api/projects', json={**payload, 'question':'重拟另一项研究？'})
        assert invalid.status_code == 422 and not client.get('/api/projects').json()
        saved = client.post('/api/projects', json=payload)
        assert saved.status_code == 201,saved.text
        topic = saved.json()
        assert topic['project']['question']==QUESTION and topic['project']['title']=='我修改后的课题名称'
        assert not topic['frame']['confirmed'] and topic['frame']['entities']==['备选路线','配送时间']
        provenance = next(json.loads(event['detail']) for event in topic['events'] if event['kind']=='project.created')
        assert provenance['topic_draft']['brief']['mode']=='edited'
        assert provenance['topic_draft']['frame']['mode']=='adopted'
        pid = topic['project']['id']
        open_row=next(row for row in topic['frame']['review_items'] if row['id']=='topic-e1')
        assert open_row['basis']=='question' and open_row['question_quote']=='备选路线'
        frame={key:value for key,value in topic['frame'].items() if key not in ('id','version','confirmed')}
        edit=deepcopy(frame)
        item=next(row for row in edit['review_items'] if row['id']==open_row['id'])
        item['question_quote']='并未提交的运输限制'
        assert client.post(f'/api/projects/{pid}/frames',json={'frame':edit,'confirmed':True}).status_code==422
        item.update(question_quote=open_row['question_quote'],label='备选路线保证降低时延')
        assert client.post(f'/api/projects/{pid}/frames',json={'frame':edit,'confirmed':True}).status_code==422
        launch = client.post(f'/api/projects/{pid}/discoveries',
                             json={'consent_to_external_discovery':True},headers={'Idempotency-Key':'topic-intake'})
        assert launch.status_code == 422 and '确认问题结构' in launch.json()['detail']
        item['basis']='assumption'
        saved=client.post(f'/api/projects/{pid}/frames',json={'frame':edit,'confirmed':True}).raise_for_status().json()
        assert saved['frame']['confirmed'] and saved['frame']['version']==2
        assert saved['frame']['review_items'][0]['basis']=='assumption'
        assert saved['frame']['review_items'][0]['question_quote']=='备选路线'
        history=client.get(f'/api/projects/{pid}/frames').raise_for_status().json()
        assert history['frames'][1]['review_items'][0]==open_row
        assert history['original_brief']['question']==QUESTION
        with sqlite3.connect(database) as db:
            assert db.execute('SELECT state,receipt FROM research_model_calls').fetchall() == [('completed','fixture-receipt')]


def test_review_rows_keep_question_excerpts_and_only_attach_stated_units():
    result=review_topic(typed_proposal(),TYPED_QUESTION,'zh-CN')
    frame=result['frame']
    rows={row['id']:row for row in frame['review_items']}
    assert rows['topic-r1']['basis']=='assumption'
    assert rows['topic-r1']['question_quote']=='备选路线能否缩短配送时间'
    assert rows['topic-r1']['target_relation']=={'from_item':'topic-e1','to_item':'topic-e2','direction':'unknown'}
    assert rows['topic-r2']['kind']=='feedback' and rows['topic-r2']['target_relation']['from_item']=='topic-e2'
    assert rows['topic-r2']['target_relation']['direction']=='unknown'
    assert rows['topic-m1']['unit']=='ms' and rows['topic-m1']['basis']=='question'
    assert rows['topic-m2']['unit']=='' and rows['topic-m2']['basis']=='assumption'
    assert rows['topic-s1']['kind']=='resource' and rows['topic-s1']['basis']=='question'
    assert rows['topic-s2']['unit']=='h' and rows['topic-s3']['basis']=='unknown' and rows['topic-s3']['unit']==''
    assert not any(row['evidence'] for row in rows.values())
    assert 'review_items' not in frame_for_model(frame)


def test_review_frame_rejects_forged_quotes_or_directions_without_losing_brief():
    proposal=typed_proposal()
    proposal['frame']['review_slots'][1]['quote']='比较窗口（d）'
    missing=review_topic(proposal,TYPED_QUESTION,'zh-CN')
    assert missing['brief'] and not missing['frame']
    assert any('原文锚点' in issue for issue in missing['checks']['frame']['issues'])
    proposal=typed_proposal()
    proposal['frame']['relations'][0]['direction']='promotes'
    assert review_topic(proposal,TYPED_QUESTION,'zh-CN')['frame'] is None
    proposal=typed_proposal()
    proposal['frame']['relations'][1]['kind']='relation'
    assert '反馈' in review_topic(proposal,TYPED_QUESTION,'zh-CN')['checks']['frame']['issues'][0]


def test_observable_unit_annotation_cannot_transfer_to_a_different_measurement():
    question=QUESTION+'比较配送时长（分钟）和关键站点覆盖率。'
    proposal=typed_proposal()
    proposal['frame']['entities'][1]['label']='配送时长'
    proposal['frame']['review_slots']=[]
    proposal['frame']['observables']=[
        {'entity_id':'E2','description':'配送时长，以分钟计。','quote':'配送时长（分钟）','unit':'分钟'},
        {'entity_id':'E2','description':'配送时长预测误差，以分钟计。','quote':'配送时长（分钟）','unit':'分钟'},
    ]
    rows=review_topic(proposal,question,'zh-CN')['frame']['review_items']
    literal,derived=[row for row in rows if row['kind']=='observable']
    assert (literal['label'],literal['basis'],literal['unit'])==('配送时长','question','分钟')
    assert (derived['basis'],derived['unit'])==('assumption','')


def test_manual_project_creation_still_allows_short_questions(tmp_path):
    with TestClient(create_app(tmp_path / 'manual.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        created = client.post('/api/projects', json={'title':'熵的含义', 'question':'熵是什么？'})
        assert created.status_code == 201 and not created.json()['frame']['confirmed']
