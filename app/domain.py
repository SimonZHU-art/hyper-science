"""Curated finite mechanism pack + OSS formal gates. No fabricated LLM output."""
from copy import deepcopy
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from verification.transfer import formal_gates, UREG

MECHANISMS = [
    {'id':'ohmic-network-v1','title':'欧姆线性传输关系','domain':'electrical',
     'equation':'I = V / R','source_title':'OpenStax · University Physics Vol. 2 · 9.4',
     'url':'https://openstax.org/books/university-physics-volume-2/pages/9-4-ohms-law',
     'locator':'Description of Ohm’s Law',
     'summary':'在欧姆条件与参数固定的范围，驱动与通量可用线性关系描述。这里借用角色与关系，不把不同介质认作同一物理系统。',
     'conditions':['欧姆响应范围','温度与参数保持稳定','稳态或已控制的测量窗口'],
     'failures':['非线性器件','参数随驱动改变','明显瞬态或未控制的温度变化'],
     'units':{'drive':'volt','flow':'ampere','resistance':'ohm'},
     'names':{'drive':'电压','flow':'电流','resistance':'电阻'},
     'review_state':'development_reference_not_independent_domain_review'},
    {'id':'laminar-flow-v1','title':'层流压差与流量关系','domain':'hydraulic',
     'equation':'Q = ΔP / R; R = 8ηL / (πr⁴)',
     'source_title':'OpenStax · University Physics Vol. 1 · 14.7',
     'url':'https://openstax.org/books/university-physics-volume-1/pages/14-7-viscosity-and-turbulence',
     'locator':'Flow rate and resistance · Poiseuille relation',
     'summary':'在限定管道、流体和层流条件下，将压差、流量与流动阻力分开建模。跨域映射仍需检查介质、尺度与边界。',
     'conditions':['层流','适用的不可压缩流体与均匀圆管模型','黏度与几何参数固定'],
     'failures':['湍流或明显惯性效应','黏度或几何随过程变化','不满足所用管道/流体假设'],
     'units':{'drive':'pascal','flow':'meter**3 / second','resistance':'pascal * second / meter**3'},
     'names':{'drive':'压差','flow':'流量','resistance':'流动阻力'},
     'review_state':'development_reference_not_independent_domain_review'}]


def draft_frame(text):
    lower=text.lower()
    if any(k in lower for k in ('流体','流量','压差','管道','微流','hydraulic','fluid','pressure','pipe')):domain='hydraulic'
    elif any(k in lower for k in ('电流','电压','电阻','电路','voltage','current','circuit','electrical')):domain='electrical'
    elif any(k in lower for k in ('线性传输','linear transport','阻抗','通量')):domain='generic'
    else:domain='unknown'
    if domain=='unknown':
        return {'kind':'open_problem','domain':'unknown','variables':[],'relationship':'',
                'entities':[],'relations':[],'observables':[],
                'linearity':'unknown','steady':'unknown','parameter_fixed':'unknown',
                'assumptions':'开放问题结构草案；请确认研究对象与关系，或由模型辅助整理。',
                'unknowns':['研究对象、关系及可观测量待确认','来源机制、边界及增量待主动发现']}
    source=next((m for m in MECHANISMS if m['domain']==domain),None)
    variables=[{'role':r,'name':source['names'][r] if source else {'drive':'驱动量','flow':'通量','resistance':'阻力参数'}[r],
                'unit':source['units'][r] if source else 'dimensionless','scale':1} for r in ('drive','flow','resistance')]
    return {'domain':domain,'variables':variables,'relationship':'flow = drive / resistance',
            'linearity':'unknown','steady':'unknown','parameter_fixed':'unknown',
            'assumptions':'系统按关键词提出的可编辑结构草案；需要研究者确认，不能由课题文字推定条件已成立。',
            'unknowns':['是否适用线性传输模型','测量窗口是否稳态','关键参数是否固定','相对既有方法的真实增量']}


def validate_frame(frame):
    if frame.get('kind')=='open_problem':
        if frame['variables']:raise ValueError('开放问题请用实体与关系描述，不使用线性传输变量模板')
        if not frame.get('entities') or not frame.get('relations'):
            raise ValueError('请至少写明一个研究对象和一条待研究关系；不确定项可以标为假设')
        return
    roles=[v['role'] for v in frame['variables']]
    if set(roles)!={'drive','flow','resistance'} or len(set(roles))!=3:raise ValueError('三个变量角色必须分别是驱动、通量、阻力')
    try:units={v['role']:UREG.Unit(v['unit']) for v in frame['variables']}
    except Exception as exc:raise ValueError('单位无法识别，请使用Pint可读单位，如pascal、volt、meter**3/second') from exc
    if not (units['drive']/units['resistance']).is_compatible_with(units['flow']):
        raise ValueError('驱动单位 / 阻力单位必须与通量单位相容；请检查单位和角色')
    if frame['domain']!='unknown' and frame['relationship'].replace(' ','').lower()!='flow=drive/resistance':
        raise ValueError('当前可执行规则包仅支持 flow = drive / resistance；其他关系需要单独的方法适配')


def graph_frame(domain,variables):
    return {'domain':domain,'nodes':[{'id':domain+'-'+v['role'],'role':v['role'],'unit':v['unit'],
        'normalizer':{'value':v.get('scale',1),'unit':v['unit']}} for v in variables],
        'edges':[{'from':domain+'-drive','to':domain+'-flow','relation':'promotes'},
                 {'from':domain+'-resistance','to':domain+'-flow','relation':'inhibits'}]}


class ResearchState(TypedDict):
    frame: dict
    frame_ref: str
    candidates: list
    gaps: list
    trace: list


def retrieve(state):
    frame=state['frame']
    if frame.get('kind')=='open_problem':return {'candidates':[], 'gaps':['开放问题请启动主动跨领域发现；不使用固定线性机制包。'], 'trace':['open_problem:use_active_discovery']}
    if frame['domain']=='unknown':return {'candidates':[], 'gaps':['当前规则包尚不能识别此课题的可执行问题族。请补充结构或保留探索；不生成貌似可靠的候选。'], 'trace':['mechanism_retrieval:no_covered_domain']}
    selected=sorted(MECHANISMS,key=lambda m:m['domain']==frame['domain'])
    return {'candidates':[deepcopy(m) for m in selected[:3]],'gaps':[], 'trace':['mechanism_retrieval:curated_linear_pack']}


def map_and_check(state):
    out=[]
    for mechanism in state['candidates']:
        src=[{'role':r,'unit':mechanism['units'][r],'scale':1} for r in ('drive','flow','resistance')]
        frame=state['frame']
        case={'id':'map-'+mechanism['id'],'nature':'research_mapping_proposal',
          'sources':[{'url':mechanism['url'],'locator':mechanism['locator'],'claim_scope':'限定教材机制；不证明目标领域有效或新颖'}],
          'mapping_mode':'nondimensional','source_frame':graph_frame(mechanism['domain'],src),
          'target_frame':graph_frame('target',frame['variables']),
          'source_support':'unknown',
          'preconditions':{k:frame[k] for k in ('linearity','steady','parameter_fixed')},
          'test_plan':{'baseline_ref':'user-existing-method','prediction':'固定参数下驱动改变与通量的响应符合拟定关系',
                       'refutation':'留出数据不能满足冻结误差标准或必要条件被否定时，不支持当前模型'},
          'increment_review':'unknown'}
        gates=formal_gates(case,require_fixture_expectation=False)
        mapping=[{'role':v['role'],'source_name':mechanism['names'][v['role']],
                  'target_name':v['name'],'source_unit':mechanism['units'][v['role']],
                  'target_unit':v['unit']} for v in frame['variables']]
        out.append({'mechanism':mechanism,'mapping':mapping,'formal_case':case,'gates':gates,
                    'source_relation':'same_domain_baseline' if mechanism['domain']==frame['domain'] else 'cross_domain_candidate',
                    'increment':{'status':'unknown','statement':'已知关系的跨域建模探索；是否比已有方法有增量需真实对照，不能称为新发现。'},
                    'recommended_prediction':'参数固定时，驱动与通量符合比例关系；训练段拟合的系数应能解释未参与拟合的留出数据。',
                    'recommended_refutation':'留出误差超出冻结阈值、较基线明显退步或线性/稳态/固定参数条件被否定，则不支持该条件下的迁移。'})
    return {'candidates':out,'trace':state['trace']+['structural_mapping:NetworkX','dimensional_check:Pint','scientific_review:pending']}


builder=StateGraph(ResearchState)
builder.add_node('retrieve',retrieve);builder.add_node('map_and_check',map_and_check)
builder.add_edge(START,'retrieve');builder.add_edge('retrieve','map_and_check');builder.add_edge('map_and_check',END)
RESEARCH_GRAPH=builder.compile()


def generate_candidates(frame,frame_ref):
    return RESEARCH_GRAPH.invoke({'frame':frame,'frame_ref':frame_ref,'candidates':[],'gaps':[],'trace':[]})
