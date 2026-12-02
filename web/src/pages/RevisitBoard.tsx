import {useState} from 'react'
import {post,request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import {date,stateLabel} from '../shared'
import type {Candidate,DiscoveryRoundSummary,RevisitBranch,Source} from '../types'
import {conditionLabels} from '../applicability'

type Link={candidate_id:string;frame_id:string;discovery_id?:string;title:string}
type Conditions=string|string[]|Record<string,unknown>
type Material={source_id:string;locator:string;quote:string;basis:string;terms?:string[];reason?:string}
type FrameChanges={fields:string[];applicability:{key:string;before:string;after:string}[]}
type Task=Link&{id:string;kind:string;revisit_when?:string;material?:Material;material_eligible?:boolean;
  mapping_version?:number;decision_at_creation?:string;decision_reason?:string;previous_conditions?:Conditions;
  changes?:FrameChanges;resolution?:{outcome:string;reason:string;changes?:FrameChanges;branch_frame_id:string|null}}
type Finding=Link&{id:string;kind:string;reason:string;conditions?:Conditions;fixture?:boolean;useful_example?:boolean;
  revisit_when?:string;mapping_version?:number;trial_id?:string;tag?:{useful_example:boolean};evidence_eligible?:boolean;
  evidence?:{source_id?:string;quote?:string;locator?:string;plan_sha256?:string;result_sha256?:string}}
type RecordSet={tasks:Task[];findings:Finding[];watched:{id:string;frame:string;title:string;decision:string;reason:string;revisit_when?:string;discovery_id?:string}[]}
const triggers:Record<string,string>={new_material:'新材料到达',conditions_changed:'适用条件变化',source_excluded:'引用已排除',source_restored:'引用已恢复'}
const negativeOrigins:Record<string,string>={run:'验证负结果',manual:'人工记录的负结果',decision:'研究者否决',trial:'试次负结果'}
const basisLabels:Record<string,string>={same_publication:'已引用工作的正文',condition_phrase:'匹配已登记的重看短语',
  condition_terms:'匹配已登记的重看条件用词',researcher_link:'研究者关联'}
const fields:Record<string,string>={target_context:'目标范围',conditions:'适用条件',boundary_or_constraint:'边界或约束',
  scenario:'试次场景',observable:'观测量',baseline:'比较基线',holdout_fraction:'留出数据比例',
  relative_rmse_limit:'相对RMSE上限',prediction:'主预测',refutation:'反驳条件'}
const scenarios:Record<string,string>={pilot:'最小试次',pressure:'压力场景',boundary:'边界反例',replication:'独立重复'}
const frameFields:Record<string,string>={kind:'问题类型',linearity:'线性条件',steady:'稳态',parameter_fixed:'参数固定',
  entities:'研究对象',relations:'作用关系',observables:'观测量',domain:'研究领域',relationship:'问题结构摘要',
  assumptions:'假设、资源与边界',variables:'变量',applicability:'适用条件',review_items:'结构复核项',target_structure:'绑定的角色与关系'}
const conditionValues:Record<string,string>={present:'具备',absent:'不具备',unknown:'待明确'}

export type BranchLaunch={taskId:string;frameId:string;title:string}

export function BranchContext({branch,onOriginalRound}:{branch:RevisitBranch;onOriginalRound?:(id:string)=>void}) {
  const originalRound=branch.original_discovery_id
  return <div className="mapping-detail">
    <strong>{t('复核分支 · 结构 v{0} → v{1}',[branch.original_frame_version,branch.frame_version])}</strong>
    <p>{t('原候选')} · {branch.original_title}</p>
    <p>{branch.reason}</p>
    {branch.evidence&&<small>{t('复核依据位置')} · {branch.evidence.locator}</small>}
    {originalRound&&onOriginalRound&&<button type="button" className="text-button"
      onClick={()=>onOriginalRound(originalRound)}>{t('查看原发现轮次')}</button>}
  </div>
}

export function NegativeKind({kind}:{kind:string}) {
  return <Badge>{t(negativeOrigins[kind]||kind)}</Badge>
}

function ChangedConditions({changes}:{changes?:FrameChanges}) {
  if(!changes?.fields.length)return null
  return <div><p>{t('已有变化的研究条件')} · {changes.fields.map(key=>t(frameFields[key]||key)).join('、')}</p>
    {changes.applicability.length>0&&<ul>{changes.applicability.map(row=><li key={row.key}>
      {t(conditionLabels[row.key]||row.key)} · {t(conditionValues[row.before])} → {t(conditionValues[row.after])}
    </li>)}</ul>}</div>
}

export function RecordedConditions({value}:{value?:Conditions}) {
  if(typeof value==='string')return value?<p>{t('适用条件')} · {value}</p>:null
  if(Array.isArray(value))return value.length?<ul>{value.map((row,index)=><li key={index}>{row}</li>)}</ul>:null
  return value?<dl className="snapshot-summary">{Object.entries(value).filter(([,entry])=>entry!==''&&entry!=null).map(([key,entry])=>
    <div key={key}><dt>{t(fields[key]||key)}</dt><dd>{key==='scenario'?t(scenarios[String(entry)]||String(entry)):String(entry)}</dd></div>)}</dl>:null
}

export function RevisitBoard({project,candidate,sources,currentFrame,rounds,onOpen,onChange,onBranch,onRound}:{
  project:string;candidate?:Candidate;sources:Source[];currentFrame:string;rounds:DiscoveryRoundSummary[];
  onOpen:(item:Link)=>Promise<void>;onChange?:()=>Promise<unknown>;
  onBranch:(branch:BranchLaunch)=>void;onRound:(id:string)=>void;
}) {
  const path=`/projects/${project}/revisit`
  const [data,setData]=useState<RecordSet>()
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const [reasons,setReasons]=useState<Record<string,string>>({})
  async function load(endpoint=path,body?:unknown) {
    setBusy(true);setError('')
    try {
      setData(body?await post(endpoint,body):await request(endpoint))
      if(body)await onChange?.()
    }
    catch(failure) {setError(failure instanceof Error?failure.message:t('无法读取复核记录'))}
    finally {setBusy(false)}
  }
  function open(entry:Link) {void onOpen(entry).catch(failure=>setError(failure.message))}
  const choices=new Map<string,string>(data?.watched.map(item=>[item.id,item.title]))
  for(const finding of data?.findings||[])if(!finding.fixture)choices.set(finding.candidate_id,finding.title)
  return <details className="panel comparison-board" onToggle={event=>{if(event.currentTarget.open&&!data&&!busy)void load()}}>
    <summary><Icon name="repeat" size={18}/>{t('负结果与复核任务')}{data&&<span>{t('{0} 项待复核',[data.tasks.filter(item=>!item.resolution).length])}</span>}</summary>
    {error&&<Notice tone="warning">{error} {!data&&<button type="button" className="text-button" onClick={()=>void load()}>{t('刷新复核记录')}</button>}</Notice>}
    {busy&&!data&&<p role="status" className="disclosure-content">{t('正在读取复核记录…')}</p>}
    {data&&<>
      {data.tasks.length>0&&<details className="utility-disclosure"><summary>{t('复核任务')} · {data.tasks.length}</summary>
        {data.tasks.map(task=><div className="mapping-detail" key={task.id}>
          <button className="text-button" type="button" onClick={()=>open(task)}>{task.title}</button>
          <Badge>{t(triggers[task.kind]||task.kind)}</Badge>
          {task.decision_at_creation&&<p>{t('原决定')} · {t(stateLabel[task.decision_at_creation]||task.decision_at_creation)}{task.decision_reason&&' · '+task.decision_reason}</p>}
          {task.mapping_version&&<small>{t('原映射版本 {0}',[task.mapping_version])}</small>}
          {task.revisit_when&&<p>{t('重看条件')} · {task.revisit_when}</p>}
          <RecordedConditions value={task.previous_conditions}/>
          <ChangedConditions changes={task.resolution?.changes||task.changes}/>
          {task.material&&<blockquote>{task.material.quote}
            <small>{sources.find(item=>item.id===task.material?.source_id)?.name||task.material.source_id} · {task.material.locator}</small>
            <small>{t(basisLabels[task.material.basis]||task.material.basis)}
              {task.material.terms?.length?' · '+task.material.terms.join('、'):''}</small>
            {task.material.reason&&<p>{task.material.reason}</p>}
          </blockquote>}
          {task.material_eligible===false&&<Notice tone="warning">{t('复核材料已排除')}</Notice>}
          {task.resolution?<><p>{t(task.resolution.outcome==='new_branch'?'已登记新分支':'保持原决定')} · {task.resolution.reason}</p>
            {task.resolution.branch_frame_id&&<div className="run-actions">
              {task.resolution.branch_frame_id===currentFrame&&task.material_eligible!==false&&
                <button type="button" className="button secondary small" onClick={()=>onBranch({
                  taskId:task.id,frameId:currentFrame,title:task.title,
                })}>{t('准备分支探索')}</button>}
              {rounds.filter(round=>round.revisit_task_id===task.id).map(round=>
                <button type="button" key={round.id} className="button ghost small"
                  onClick={()=>onRound(round.id)}>{t('查看分支轮次 · {0}',[date(round.created)])}</button>)}
            </div>}
            {task.resolution.branch_frame_id&&task.resolution.branch_frame_id!==currentFrame&&
              <small>{t('分支对应历史结构，当前结构需要新的复核分支。')}</small>}
          </>:
            <><label className="field"><span>{t('复核依据')}</span><input value={reasons[task.id]||''} onChange={event=>setReasons({...reasons,[task.id]:event.target.value})}/></label>
              <div className="run-actions">{['retain','new_branch'].map(outcome=><button type="button" className="button secondary small" key={outcome}
                disabled={busy||(reasons[task.id]||'').trim().length<5||(outcome==='new_branch'&&task.material_eligible===false)}
                onClick={()=>void load(path+'/tasks/'+task.id,{outcome,reason:reasons[task.id]})}>
                {t(outcome==='retain'?'保持原决定':'登记新分支')}</button>)}</div></>}
        </div>)}
      </details>}
      {data.watched.length>0&&<details className="utility-disclosure"><summary>{t('暂存、否决和需补证')} · {data.watched.length}</summary>
        {data.watched.map(item=><div className="mapping-detail" key={item.id}><button type="button" className="text-button"
          onClick={()=>open({...item,candidate_id:item.id,frame_id:item.frame})}>{item.title}</button><Badge>{t(stateLabel[item.decision])}</Badge>
          <p>{item.reason}</p>{item.revisit_when&&<p>{t('重看条件')} · {item.revisit_when}</p>}</div>)}
      </details>}
      {data.findings.length>0&&<details className="utility-disclosure"><summary>{t('负结果记录')} · {data.findings.length}</summary>
        {data.findings.map(row=>{
          const useful=row.tag?.useful_example??row.useful_example??false
          return <div className="mapping-detail" key={row.id}><button className="text-button" type="button" onClick={()=>open(row)}>{row.title}</button>
            <NegativeKind kind={row.kind}/>{row.fixture&&<Badge>{t('合成演示')}</Badge>}{useful&&<Badge>{t('有用负例')}</Badge>}
            {row.evidence_eligible===false&&!row.fixture&&<Badge tone="amber">{t('负例证据当前不可用')}</Badge>}
            {row.mapping_version&&<small>{t('原映射版本 {0}',[row.mapping_version])}</small>}
            <p>{t(row.reason)}</p><RecordedConditions value={row.conditions}/>
            {row.evidence?.quote&&<blockquote>{row.evidence.quote}<small>{row.evidence.locator}</small></blockquote>}
            {row.trial_id&&row.evidence?.plan_sha256&&<details className="utility-disclosure"><summary>{t('原始试次与方案指纹')}</summary>
              <p>{sources.find(item=>item.id===row.evidence?.source_id)?.name||row.evidence.source_id}</p>
              <p><code>{row.trial_id}</code></p><p><code>{row.evidence.plan_sha256}</code></p>
              <p><code>{row.evidence.result_sha256}</code></p></details>}
            {row.revisit_when&&<p>{t('重看条件')} · {row.revisit_when}</p>}
            <label className="field"><span>{t('标记依据')}</span><input value={reasons[row.id]||''} onChange={event=>setReasons({...reasons,[row.id]:event.target.value})}/></label>
            <button type="button" className="button ghost small" disabled={busy||(reasons[row.id]||'').trim().length<2}
              onClick={()=>void load(path+'/findings/'+row.id+'/tag',{useful_example:!useful,reason:reasons[row.id]})}>{t(useful?'撤销有用负例标记':'标为有用负例')}</button></div>
        })}
      </details>}
      {candidate&&<NegativeForm key={candidate.id} candidate={candidate} sources={sources} busy={busy} save={body=>load(path+'/findings',body)}/>}
      {choices.size>0&&<MaterialLinkForm choices={choices} preferred={candidate?.id} sources={sources} busy={busy} save={body=>load(path+'/materials',body)}/>}
      <button type="button" className="button ghost small" disabled={busy} onClick={()=>void load()}>{t('刷新复核记录')}</button>
    </>}
  </details>
}

function MaterialLinkForm({choices,preferred,sources,busy,save}:{choices:Map<string,string>;preferred?:string;sources:Source[];
  busy:boolean;save:(body:unknown)=>void}) {
  const [candidate,setCandidate]=useState(preferred&&choices.has(preferred)?preferred:'')
  const [source,setSource]=useState(''),[locator,setLocator]=useState(''),[quote,setQuote]=useState(''),[reason,setReason]=useState('')
  const pages=sources.find(item=>item.id===source)?.pages.filter(page=>page.text.trim())||[]
  return <details className="utility-disclosure"><summary>{t('关联新材料')}</summary>
    <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();save({candidate_id:candidate,source_id:source,locator,quote,reason})}}>
      <label className="field"><span>{t('要重看的候选')}</span><select required value={candidate} onChange={e=>setCandidate(e.target.value)}>
        <option value="">{t('选择候选')}</option>{[...choices].map(([id,title])=><option key={id} value={id}>{title} · {id.slice(0,6)}</option>)}</select></label>
      <label className="field"><span>{t('来源材料')}</span><select required value={source} onChange={e=>{setSource(e.target.value);setLocator('');setQuote('')}}>
        <option value="">{t('选择材料')}</option>{sources.filter(item=>!['bibliographic_metadata','synthetic_demo'].includes(item.nature))
          .map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="field"><span>{t('原文位置')}</span><select required value={locator} onChange={e=>{setLocator(e.target.value);setQuote('')}}>
        <option value="">{t('选择位置')}</option>{pages.map(page=><option key={page.locator}>{page.locator}</option>)}</select></label>
      {locator&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{pages.find(page=>page.locator===locator)?.text}</blockquote></details>}
      <label className="field"><span>{t('原文引文')}</span><textarea rows={2} required maxLength={2000} value={quote} onChange={e=>setQuote(e.target.value)}/></label>
      <label className="field"><span>{t('材料与重看条件的关系')}</span><textarea rows={2} required maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <button className="button primary small" disabled={busy||!candidate||!source||!locator||quote.trim().length<8||reason.trim().length<5}>
        {t('关联并创建复核任务')}</button>
    </form>
  </details>
}

function NegativeForm({candidate,sources,busy,save}:{candidate:Candidate;sources:Source[];busy:boolean;save:(body:unknown)=>void}) {
  const [sourceId,setSourceId]=useState(''),[locator,setLocator]=useState(''),[quote,setQuote]=useState('')
  const [reason,setReason]=useState(''),[conditions,setConditions]=useState(''),[revisit,setRevisit]=useState('')
  const [same,setSame]=useState(false),[useful,setUseful]=useState(false)
  const source=sources.find(item=>item.id===sourceId)
  return <details className="utility-disclosure"><summary>{t('记录当前候选的负结果')}</summary>
    <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();save({candidate_id:candidate.id,
      source_id:sourceId,locator,quote,reason,conditions,revisit_when:revisit,same_conditions:same,useful_example:useful})}}>
      <label className="field"><span>{t('实验记录')}</span><select value={sourceId} onChange={event=>{setSourceId(event.target.value);setLocator('');setQuote('')}}>
        <option value="">{t('选择材料')}</option>{sources.filter(item=>!['bibliographic_metadata','synthetic_demo'].includes(item.nature)).map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      {source&&<label className="field"><span>{t('原文位置')}</span><select value={locator} onChange={event=>setLocator(event.target.value)}><option value="">{t('选择位置')}</option>{source.pages.map(page=><option key={page.locator}>{page.locator}</option>)}</select></label>}
      {locator&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{source?.pages.find(page=>page.locator===locator)?.text}</blockquote></details>}
      <label className="field"><span>{t('原文引文')}</span><textarea rows={2} value={quote} onChange={event=>setQuote(event.target.value)}/></label>
      <label className="field"><span>{t('负结果与依据')}</span><textarea rows={2} value={reason} onChange={event=>setReason(event.target.value)}/></label>
      <label className="field"><span>{t('适用条件')}</span><textarea rows={2} value={conditions} onChange={event=>setConditions(event.target.value)}/></label>
      <label className="field"><span>{t('重看条件')}</span><input value={revisit} onChange={event=>setRevisit(event.target.value)}/></label>
      <label className="checkbox-label"><input type="checkbox" checked={same} onChange={event=>setSame(event.target.checked)}/><span>{t('确认负结果适用于当前映射及条件')}</span></label>
      <label className="checkbox-label"><input type="checkbox" checked={useful} onChange={event=>setUseful(event.target.checked)}/><span>{t('标为有用负例')}</span></label>
      <button className="button primary small" disabled={busy||!sourceId||!locator||quote.trim().length<8||reason.trim().length<5||conditions.trim().length<5||revisit.trim().length<2}>{t('保存负结果记录')}</button>
    </form></details>
}
