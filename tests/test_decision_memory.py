from app.crossover.engine import DiscoveryEngine
from test_active_crossover import CATALOG, CONFIG, model, prepare, public_search


def test_rejected_mapping_reappears_as_history_not_a_new_candidate_when_renamed(tmp_path):
    store, project, run_id = prepare(tmp_path)
    try:
        def run(rid, adapter=model):
            return DiscoveryEngine(store, project, rid, adapter, public_search, lambda: CATALOG).run()['result']

        original = run(run_id)
        candidate = store.candidates(project)[0]
        revisit = '获得不同的输入分布对照资料后再评估'
        store.decide(project, candidate['id'], {
            'action':'reject', 'reason':'该条件下共同干预无法区分竞争解释', 'revisit_when':revisit,
        })
        assert store.candidate(project, candidate['id'])['revisit_when'] == revisit

        def renamed(schema, prompt, payload, tokens):
            output = model(schema, prompt, payload, tokens)
            if schema.__name__ == 'Synthesis':
                output['data']['candidates'][0]['title'] = '重命名的组件补偿机制与验证提案'
            return output

        second_id = store.start_discovery(project, CONFIG, 'rename')['id']
        second = run(second_id, renamed)
        assert second['published_candidate_ids'] == []
        item = next(r for r in second['rejected'] if r['error_kind'] == 'previously_rejected')
        assert item['prior_decision']['candidate_id'] == candidate['id']
        assert item['prior_decision']['revisit_when'] == revisit
        assert store.discovery(project,run_id)['result']['published_candidate_ids'] == original['published_candidate_ids']

        def changed(schema, prompt, payload, tokens):
            output = renamed(schema, prompt, payload, tokens)
            if schema.__name__ == 'Synthesis':
                output['data']['candidates'][0]['conditions'].append('相同数据且加入输入分布受控对照。')
            return output

        third_id = store.start_discovery(project, CONFIG, 'new-condition')['id']
        assert len(run(third_id, changed)['published_candidate_ids']) == 1
    finally:
        store.close()
