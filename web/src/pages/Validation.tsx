import {BoundaryResults} from './BoundaryConditions'
import {t} from '../locale'
import {useEffect,useRef,useState} from 'react'
import type {Candidate,Detail,Frame,Run} from '../types'
import {Badge,Empty,Icon,Notice,ResultChart,SectionTitle} from '../components'
import {date,num} from '../shared'
import {ProposedExperiment} from './ActiveCrossover'

function Metric({label,value}:{label:string;value:string}){return <div className="metric"><span>{label}</span><strong>{value}</strong></div>}
export function ResultView({run,frame}:{run:Run;frame:Frame}){
  const r=run.result!,m=r.metrics,units=r.units||frame.variables
  return <div className="panel result-card"><div className={'result-heading '+(r.outcome==='supports_model'?'supported':'against')}><div className="result-symbol"><Icon name={r.outcome==='supports_model'?'check':'info'} size={24}/></div><div><span>{t("本次数据一致性检查")}</span><h3>{r.outcome_label}</h3></div><Badge tone="neutral">{t("专业评议待进行")}</Badge></div>{r.data_nature==='synthetic_demo'&&<Notice tone="warning">{t("这是合成演示数据的结果，不能用于声明实际科研效果。")}</Notice>}<div className="metric-grid"><Metric label={t("候选留出 RMSE")} value={num(m.candidate_rmse)}/><Metric label={t("基线留出 RMSE")} value={num(m.baseline_rmse)}/><Metric label={t("相对 RMSE")} value={(m.relative_rmse*100).toFixed(2)+'%'}/><Metric label={t("训练 / 留出观测")} value={`${r.train_count} / ${r.holdout_count}`}/></div><ResultChart points={r.points} xName={units.find((v:any)=>v.role==='drive')?.name} yName={units.find((v:any)=>v.role==='flow')?.name}/><div className="result-checks">{Object.entries(r.checks as Record<string,boolean>).map(([key,pass])=><span className={pass?'pass':'fail'} key={key}><Icon name={pass?'check':'close'} size={16}/>{({accuracy:t("误差阈值"),baseline:t("相对基线要求"),direction:t("关系方向")} as Record<string,string>)[key]}：{pass?t("满足"):t("未满足")}</span>)}</div><Notice>{r.scope}</Notice>{r.failures.length>0&&<ul className="failure-list">{r.failures.map((s:string)=><li key={s}>{s}</li>)}</ul>}<p className="next-action"><strong>{t("下一步")}</strong>{r.next_action}</p><details className="receipt-details"><summary>{t("查看冻结计划、用量与复现记录")}</summary><dl><dt>{t("计划指纹")}</dt><dd>{r.plan_hash}</dd><dt>{t("数据指纹")}</dt><dd>{r.dataset_hash}</dd><dt>{t("拟合系数")}</dt><dd>{num(m.positive_coefficient)}</dd><dt>{t("划分方法")}</dt><dd>{r.split_method}</dd><dt>{t("执行环境")}</dt><dd>Python {r.environment.python} · NumPy {r.environment.numpy} · SciPy {r.environment.scipy}</dd><dt>{t("任务用量")}</dt><dd>{run.meter.attempt_count}{t("次尝试 ·")}{run.meter.measured_duration_ms.toFixed(2)}{t("ms · 本次数值验证未调用模型")}</dd></dl></details></div>
}
interface Props{detail:Detail;candidate?:Candidate;run?:Run;datasetId:string;onDataset:(id:string)=>void;onExample:(k:string)=>void;onRun:(p:any)=>void;onSave:(t:string,n:string)=>void;onMaterials:()=>void;onCandidates:()=>void;onSelectRun:(id:string)=>void;onRetry:()=>void;busy:boolean
  historical?: {frameVersion: number; candidate?: Candidate}
  selectedCandidateId: string
  discoveryId?: string
  onSaveCandidate: (candidate: Candidate) => void
  onStudyChange: () => Promise<unknown>
}
function LinearValidationPage({detail,candidate,run,datasetId,onDataset,onExample,onRun,onSave,onMaterials,onCandidates,onSelectRun,onRetry,busy}:Props){
  const adopted=candidate?.decision==='adopt'?candidate:detail.candidates.find(c=>c.decision==='adopt')
  const datasets=detail.sources.filter(s=>s.dataset),dataset=datasets.find(s=>s.id===datasetId)||datasets[0]
  const[baseline,setBaseline]=useState('train_mean'),[holdout,setHoldout]=useState(30),[limit,setLimit]=useState(10)
  const[prediction,setPrediction]=useState(adopted?.recommended_prediction||''),[refutation,setRefutation]=useState(adopted?.recommended_refutation||'')
  const[consent,setConsent]=useState(false),[assetTitle,setAssetTitle]=useState(detail.project.title+t(" · 验证记录")),[note,setNote]=useState('')
  const lastRun=useRef({id:run?.id,state:run?.state})
  useEffect(()=>{if(run?.state==='completed'&&(lastRun.current.id!==run.id||lastRun.current.state!=='completed'))document.querySelector('.results-section')?.scrollIntoView({behavior:'smooth',block:'start'});lastRun.current={id:run?.id,state:run?.state}},[run?.id,run?.state])
  if(!adopted)return <><SectionTitle eyebrow="04 / VALIDATION" title={t("先选择一个值得验证的候选")}/><div className="panel"><Empty title={t("还没有采用候选")} icon="flask"><p>{t("回到迁移对照台，检查映射与边界，记录选择理由。")}</p><button className="button primary" onClick={onCandidates}>{t("比较迁移候选")}<Icon name="arrow" size={16}/></button></Empty></div></>
  return <><SectionTitle eyebrow="04 / VALIDATION" title={t("先约定标准，再让数据回答")} description={t("训练段拟合比例关系，留出段检验预测。执行完成、数据结论与专业判断分别记录。")} action={<Badge tone="teal">{adopted.mechanism.title}</Badge>}/>{adopted.condition_state&&<BoundaryResults version={adopted.condition_state.version} rules={adopted.condition_state.rules}/> }<div className="panel validation-form"><div className="form-intro"><h3>{t("最小验证计划")}</h3><span className="muted">{t("调整会生成新计划，不改写旧结果。")}</span></div><div className="dataset-box"><div><h4><Icon name="file" size={17}/>{t("观测数据")}</h4><p>{t("CSV包含")}<code>drive</code>{t("和")}<code>flow</code>{t("两列，至少10个观测点；单位沿用已确认的结构。")}</p></div>{datasets.length>0&&<select aria-label={t("选择验证数据")} value={dataset?.id||''} onChange={e=>onDataset(e.target.value)}>{datasets.map(s=><option key={s.id} value={s.id}>{s.name} · {s.dataset?.count}{t("点")}</option>)}</select>}<div className="dataset-actions"><button className="button secondary small" onClick={onMaterials}><Icon name="upload" size={15}/>{t("导入自己的数据")}</button><button className="button ghost small" disabled={busy} onClick={()=>onExample('linear')}>{t("载入线性演示数据")}</button><button className="button ghost small" disabled={busy} onClick={()=>onExample('nonlinear')}>{t("载入非线性反例")}</button></div></div>{dataset&&<Notice tone={dataset.nature==='synthetic_demo'?'warning':'info'}>{dataset.nature==='synthetic_demo'?t("当前为合成演示数据，仅演练流程，不代表真实实验。"):t("当前为用户导入数据；来源真实性与采样方法未经过独立核验。")}{t("已解析")}{dataset.dataset?.count}{t("个观测点。")}</Notice>}<form onSubmit={e=>{e.preventDefault();if(dataset&&adopted.condition_state?.status!=='not_met')onRun({candidate_id:adopted.id,dataset_id:dataset.id,baseline,holdout_fraction:holdout/100,relative_rmse_limit:limit/100,baseline_ratio_limit:1,minimum_points:10,prediction,refutation,exploratory_consent:consent})}}><div className="form-grid"><label className="field"><span>{t("要检验的预测")}</span><textarea rows={3} minLength={8} required value={prediction} onChange={e=>setPrediction(e.target.value)}/></label><label className="field"><span>{t("什么结果会反驳它？")}</span><textarea rows={3} minLength={8} required value={refutation} onChange={e=>setRefutation(e.target.value)}/></label></div><div className="plan-controls"><label className="field"><span>{t("比较基线")}</span><select value={baseline} onChange={e=>setBaseline(e.target.value)}><option value="train_mean">{t("训练段均值预测（简单参照）")}</option><option value="linear_intercept">{t("带截距线性拟合（更强参照）")}</option></select></label><label className="field"><span>{t("留出数据比例")}</span><div className="input-suffix"><input type="number" min={20} max={50} value={holdout} onChange={e=>setHoldout(Number(e.target.value))} required/><span>%</span></div></label><label className="field"><span>{t("相对RMSE上限")}</span><div className="input-suffix"><input type="number" min={.01} max={200} step="any" value={limit} onChange={e=>setLimit(Number(e.target.value))} required/><span>%</span></div></label></div><p className="method-note">{t("按原始顺序划分，最后")}{holdout}{t("% 观测不参与拟合。候选须满足误差阈值、相对基线不退步及正比例方向。完整方法、参数与输入指纹随结果保存。")}</p><label className="checkbox-label execution-consent"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/><span>{t("我确认以上标准，仅运行安全的数据一致性检查；专业有效性、因果与原创性仍待评议。")}</span></label><div className="form-bottom"><span><Icon name="shield" size={15}/>{t("只处理数值数据，不执行上传代码。")}</span><button className="button primary" type="submit" disabled={!dataset||!consent||busy||adopted.condition_state?.status==='not_met'}><Icon name="flask" size={17}/>{t("冻结计划并执行验证")}</button></div></form></div>
  {detail.runs.length>0&&<section className="results-section"><div className="section-heading"><div><span className="eyebrow">VALIDATION RECORD</span><h2>{t("验证结果")}</h2></div><select className="run-selector" aria-label={t("选择历史验证")} value={run?.id} onChange={e=>onSelectRun(e.target.value)}>{detail.runs.map((r,i)=><option key={r.id} value={r.id}>{t("验证 #")}{detail.runs.length-i} · {date(r.created)} · {t(stateLabel[r.state] || r.state)}</option>)}</select></div>{run?.result?<><ResultView run={run} frame={detail.frame}/><div className="panel save-card"><div><span className="eyebrow">KEEP THE EVIDENCE</span><h3>{t("把这次验证保存为研究资产")}</h3><p>{t("保留课题、映射、计划、数据指纹、原始结果与负例；默认仅你可见。")}</p></div><div><label className="field"><span>{t("研究版本名称")}</span><input value={assetTitle} onChange={e=>setAssetTitle(e.target.value)} minLength={2}/></label><label className="field"><span>{t("你的判断与下一步")}</span><textarea rows={2} value={note} placeholder={t("记录解释、局限与后续计划。")} onChange={e=>setNote(e.target.value)}/></label><button className="button primary" disabled={busy||assetTitle.length<2} onClick={()=>onSave(assetTitle,note)}><Icon name="archive" size={17}/>{t("保存为研究资产")}</button></div></div></>:<div className="panel"><Empty icon="flask" title={t(stateLabel[run?.state || 'queued'])}>{run?.state==='failed'?<><p>{run.attempts.at(-1)?.error||t("技术执行未完成，不能记作模型被反驳。")}</p><button className="button secondary" disabled={busy} onClick={onRetry}>{t("重试并保留失败记录")}</button></>:<p>{run?.state==='cancelled'?t("任务已取消，未生成科研结论。"):t("运行状态与每次尝试已记录，结果完成后会自动出现。")}</p>}</Empty></div>}</section>}</>
}

import {matchesCandidateAsset,stateLabel} from '../shared'

export function ValidationPage(props:Props){
  const {historical} = props
  const back = <button className="button secondary" onClick={props.onCandidates}>{t("返回本轮候选")}</button>
  const actions = (candidate: Candidate) => {
    const saved = props.detail.assets.some(asset => matchesCandidateAsset(asset,candidate))
    return <div className="run-actions">{back}
      <button className="button primary" disabled={props.busy} onClick={() => props.onSaveCandidate(candidate)}>
        <Icon name="archive" size={17}/>{saved ? t("查看候选研究包") : t("保存候选研究包")}
      </button>
    </div>
  }
  if (historical) {
    const context = t("历史轮次 · 问题结构 v{0} · 只读", [historical.frameVersion])
    if (!historical.candidate) return <SectionTitle eyebrow="04 / VALIDATION" title={t("先选择一个值得验证的候选")}
      description={context} action={back}/>
    return <>
      <Notice>{context} · {historical.candidate.mechanism.title}</Notice>
      <ProposedExperiment candidate={historical.candidate} action={actions(historical.candidate)} project={props.detail.project.id}/>
    </>
  }
  const discoveryId=props.discoveryId
  const candidates=discoveryId?props.detail.candidates.filter(c=>c.discovery_id===discoveryId):props.detail.candidates.filter(c=>c.origin!=='active_discovery')
  const c=props.candidate?.decision==='adopt'?props.candidate:candidates.find(c=>c.decision==='adopt')
  const unadoptedSelection = props.candidate?.origin === 'active_discovery' && props.candidate.id === props.selectedCandidateId &&
    props.candidate.decision !== 'adopt'
  if (discoveryId && (!c || unadoptedSelection)) return <SectionTitle eyebrow="04 / VALIDATION"
        title={t("先选择一个值得验证的候选")} description={t("请在候选页记录选择理由，再打开该候选的实验方案。")} action={back}/>
  if(c?.origin==='active_discovery')return <ProposedExperiment candidate={c} action={actions(c)} project={props.detail.project.id}
    materials={props.detail.sources} onStudyChange={props.onStudyChange}/>
  return <LinearValidationPage {...props} detail={{...props.detail,candidates}} candidate={c}/>
}
