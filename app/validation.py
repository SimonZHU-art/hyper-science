"""Allowlisted numerical consistency check; never executes user/model code."""
import csv
import io
import math
import platform
import importlib.metadata as md
import numpy as np
from scipy.linalg import lstsq
from app.serialization import digest


def parse_dataset(text):
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not reader.fieldnames or not {'drive','flow'}<=set(reader.fieldnames):
        raise ValueError('CSV必须包含 drive,flow 两列；单位在课题结构中指定')
    rows=[]
    for i,row in enumerate(reader,start=2):
        if len(rows)>=5000:raise ValueError('prototype每次最多接受5000个观测点')
        try:x=float(row['drive']);y=float(row['flow'])
        except (ValueError,TypeError):raise ValueError(f'CSV第{i}行不是有效数值')
        if not math.isfinite(x) or not math.isfinite(y) or max(abs(x),abs(y))>1e15:
            raise ValueError(f'CSV第{i}行含非有限值或超出数值范围')
        rows.append({'drive':x,'flow':y})
    if len(rows)<10:raise ValueError('至少需要10个观测点，才能分开训练段与留出段')
    if len({r['drive'] for r in rows})<4:raise ValueError('驱动量至少需要4个不同取值')
    return rows


def example_csv(kind='linear'):
    rng=np.random.default_rng(20261116)
    x=np.linspace(1,20,30)
    y=1.8*x if kind=='linear' else .13*x*x+.2*x
    y=y+rng.normal(0,.12,len(x))
    return 'drive,flow\n'+'\n'.join(f'{a:.8f},{b:.8f}' for a,b in zip(x,y))+'\n'


def compute_validation(payload):
    plan=payload['plan'];rows=payload['rows']
    if digest(plan)!=payload['plan_hash']:raise ValueError('冻结计划hash不匹配')
    if len(rows)<plan['minimum_points']:raise ValueError('数据量低于冻结计划的最小点数')
    split=int(len(rows)*(1-plan['holdout_fraction']))
    if split<5 or len(rows)-split<3:raise ValueError('训练段至少5点，留出段至少3点')
    train,test=rows[:split],rows[split:]
    x=np.array([r['drive'] for r in train]);y=np.array([r['flow'] for r in train])
    tx=np.array([r['drive'] for r in test]);ty=np.array([r['flow'] for r in test])
    if np.ptp(x)<=1e-12 or float(x@x)<=1e-12:raise ValueError('训练段缺少足够驱动变化，不能估计关系')
    coefficient=float(lstsq(x[:,None],y)[0][0])
    predicted=tx*coefficient
    if plan['baseline']=='train_mean':
        bp=np.full_like(tx,float(np.mean(y)));baseline_params={'mean':float(np.mean(y))}
    else:
        params=lstsq(np.column_stack([x,np.ones_like(x)]),y)[0]
        bp=params[0]*tx+params[1];baseline_params={'slope':float(params[0]),'intercept':float(params[1])}
    rmse=float(np.sqrt(np.mean((predicted-ty)**2)))
    brmse=float(np.sqrt(np.mean((bp-ty)**2)))
    scale=max(float(np.sqrt(np.mean(ty**2))),1e-12)
    relative=rmse/scale
    epsilon=max(1e-10,scale*1e-9)
    against_baseline=rmse<=brmse*plan['baseline_ratio_limit']+epsilon
    accuracy=relative<=plan['relative_rmse_limit']
    direction=coefficient>0
    supported=accuracy and against_baseline and direction
    failures=[]
    if not accuracy:failures.append('留出段相对RMSE超过冻结阈值')
    if not against_baseline:failures.append('候选未满足相对基线的冻结要求')
    if not direction:failures.append('拟合方向不满足当前正阻力关系')
    return {'execution_status':'succeeded','outcome':'supports_model' if supported else 'against_model',
      'outcome_label':'当前数据支持该模型' if supported else '当前数据不支持该模型',
      'scientific_status':'needs_domain_review','auto_execute':False,
      'scope':'只检验当前数据与冻结比例模型的一致性；不证明因果、原创性、普遍适用或领域专家认可。',
      'data_nature':payload['data_nature'],'plan_hash':payload['plan_hash'],'dataset_hash':payload['dataset_hash'],'units':plan['units'],
      'train_count':split,'holdout_count':len(test),'split_method':'按CSV原始顺序前段训练、后段留出；留出段未参与拟合',
      'metrics':{'candidate_rmse':rmse,'baseline_rmse':brmse,'relative_rmse':relative,
        'candidate_to_baseline_ratio':rmse/brmse if brmse>epsilon else None,
        'positive_coefficient':coefficient,'resistance_estimate':1/coefficient if coefficient>0 else None},
      'checks':{'accuracy':accuracy,'baseline':against_baseline,'direction':direction},'failures':failures,
      'baseline_parameters':baseline_params,
      'points':[{'drive':r['drive'],'observed':r['flow'],'prediction':r['drive']*coefficient,
                 'baseline':float(baseline_params['mean'] if plan['baseline']=='train_mean' else baseline_params['slope']*r['drive']+baseline_params['intercept']),
                 'partition':'train' if i<split else 'holdout'} for i,r in enumerate(rows)],
      'environment':{'python':platform.python_version(),'numpy':md.version('numpy'),'scipy':md.version('scipy'),
        'runner':'allowlisted-local-numerical-check-v1; no uploaded code or network'},
      'next_action':'保存此条件下的模型一致性结果，并补领域评议/独立数据。' if supported else '保存负结果；检查条件、竞争解释或缩小适用范围，再形成新问题/计划版本。'}
