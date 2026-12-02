import {useState} from 'react'
import {post,request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {BoundaryRuleResult,Frame,Source} from '../types'

type Evidence = {source_id:string;locator:string;quote:string}
type Anchor = Evidence & {source_name:string;source_key:string}
type Fact = 'present'|'absent'
type Observation = {value:Fact|null;reason:string;evidence:Anchor}
type Declaration = {id:string;label:string;check:string;role_id:string|null;minimum_evidence:string;observation:Observation|null}
type Rule = Declaration & ({kind:'fact';expected:Fact}|{kind:'range';minimum:number;maximum:number;unit:string})
type Profile = {version:number;reason:string;rules:Rule[]}
type Workspace = {current:Profile|null;editable:boolean;history:{version:number;reason:string}[];exclusions:string[]}

const checks = {necessary_conditions:'必要前提',scale:'尺度适配',boundary:'边界条件',
  conservation_or_identification:'守恒或识别条件',measurement:'测量可得性'}
const templates = [
  ['线性响应','提供工作区间内多个输入水平的响应记录及偏离线性的检查。'],
  ['测量稳态','提供到达稳态后的时序观测和稳态判准。'],
  ['参数固定','提供各观测组的参数记录和允许波动范围。'],
  ['可对照干预','提供干预分配、对照组和关键混杂因素的研究记录。'],
]
const factLabels = {present:'具备',absent:'不具备'}
const valueText = (value:Fact|number|number[]|undefined) => Array.isArray(value)?value.join(' – '):
  typeof value==='string'?t(factLabels[value]):value===undefined?'':Number(value.toPrecision(8)).toString()
const resultLabels:Record<string,string> = {met:'满足',not_met:'不满足',unknown:'待补证',not_applicable:'本候选不适用'}
const resultReasons:Record<string,string> = {condition_evidence_missing:'等待带原文的条件观察',condition_role_unmapped:'候选尚未明确对应此角色',
  condition_evidence_excluded:'所用证据已排除',condition_observation_reviewed:'已登记可定位的条件观察'}

export function BoundaryResults({version,rules}:{version:number;rules:BoundaryRuleResult[]}) {
  return <details className="utility-disclosure condition-results" open={rules.some(row=>row.status==='not_met')}>
    <summary>{t('课题边界规则')} · v{version}</summary>
    {rules.map(row=><div className="mapping-detail" key={row.id}>
      <div className="transfer-check"><strong>{row.label}</strong><Badge tone={row.status==='met'?'teal':'amber'}>{t(resultLabels[row.status])}</Badge></div>
      <p>{t(resultReasons[row.reason])}{row.evidence&&` · ${row.evidence.source_name} / ${row.evidence.locator}`}</p>
      {row.observation_reason&&<p>{row.observation_reason}</p>}
      {row.required!==undefined&&<p>{t('要求 {0}，当前 {1}',[valueText(row.required)+(row.unit?' '+row.unit:''),
        valueText(row.observed)+(row.unit?' '+row.unit:'')])}</p>}
      {row.status==='unknown'&&<p>{t('最小补证')} · {row.minimum_evidence}</p>}
    </div>)}
  </details>
}

export function BoundaryConditions({project,frame,sources=[],readOnly=false,onUpdate}:{
  project:string;frame:Frame;sources?:Source[];readOnly?:boolean;onUpdate?:()=>Promise<unknown>}) {
  const path=`/projects/${project}/frames/${frame.id}/conditions`
  const [data,setData]=useState<Workspace>()
  const [selectedVersion,setSelectedVersion]=useState('')
  const [error,setError]=useState(''),[busy,setBusy]=useState(false)
  async function load(callback:()=>Promise<Workspace>,version='',save=false) {
    setBusy(true);setError('')
    try {
      const result=await callback()
      setData(result);setSelectedVersion(version)
      if(save&&onUpdate)await onUpdate()
      return true
    } catch(failure) {
      setError(failure instanceof Error?failure.message:t('无法读取课题边界规则'))
      return false
    } finally {setBusy(false)}
  }
  const profile=data?.current
  const editable=!readOnly&&data?.editable
  const roles=frame.review_items?.filter(row=>row.target_term)||[]
  const materials=sources.filter(source=>!['bibliographic_metadata','synthetic_demo'].includes(source.nature) && source.pages.some(page=>page.text))
  return <details className="panel comparison-board boundary-rules" onToggle={event=>{
    if(event.currentTarget.open&&!data&&!busy)void load(()=>request(path))
  }}>
    <summary><Icon name="settings" size={18}/>{t('课题边界规则')}{profile&&<Badge>v{profile.version}</Badge>}</summary>
    {error&&<div role="alert"><Notice tone="warning">{error}</Notice></div>}
    {busy&&<p className="muted" role="status">{t('正在读取或保存规则…')}</p>}
    {!data&&!busy&&error&&<button type="button" className="button ghost small" onClick={()=>void load(()=>request(path))}>{t('重试连接')}</button>}
    {data&&<>
      <p>{t('规则绑定此问题结构。已知违反会阻止选择，缺证据时保留探索。新的结构版本需要重新登记适用条件。')}</p>
      {data.history.length>1&&<label className="field"><span>{t('规则版本')}</span>
        <select aria-label={t('规则版本')} value={selectedVersion} disabled={busy} onChange={event=>{
          const version=event.target.value
          void load(()=>request(version?`${path}?version=${version}`:path),version)
        }}>
          <option value="">{t('当前规则')}</option>
          {data.history.map(row=><option value={row.version} key={row.version}>v{row.version} · {row.reason}</option>)}
        </select>
      </label>}
      {profile?<>
        <p className="muted">{profile.reason}</p>
        {profile.rules.map(rule=><article className="mapping-detail" key={rule.id}>
          <div className="transfer-check"><strong>{rule.label}</strong><Badge>{t(checks[rule.check as keyof typeof checks])}</Badge></div>
          <p>{roles.find(role=>role.id===rule.role_id)?.target_term||t('整个课题')} · {
            rule.kind==='fact'?t(factLabels[rule.expected]):`${rule.minimum} – ${rule.maximum} ${rule.unit}`}</p>
          <small>{t('最小补证')} · {rule.minimum_evidence}</small>
          {rule.observation&&<blockquote>{rule.observation.evidence.quote}<small>
            {rule.observation.evidence.source_name} · {rule.observation.evidence.locator}
          </small><p>{rule.observation.reason}</p></blockquote>}
          {rule.observation&&data.exclusions.includes(rule.observation.evidence.source_key)&&
            <Notice tone="warning">{t('所用证据已排除')}</Notice>}
          {editable&&<ObservationForm key={profile.version} sources={materials} rule={rule} busy={busy} onSave={(evidence,value,reason)=>
            load(()=>post(`${path}/${rule.id}/observations`,{evidence,value,reason,expected_version:profile.version}),'',true)
          }/>}
        </article>)}
      </>:<p className="muted">{t('此结构版本尚未登记边界规则。')}</p>}
      {editable&&<DeclarationForm key={profile?.version||0} roles={roles} busy={busy} onSave={(rule,reason)=>
        load(()=>post(path,{rule,reason,expected_version:profile?.version||0}),'',true)
      }/>}
    </>}
  </details>
}

function DeclarationForm({roles,busy,onSave}:{roles:NonNullable<Frame['review_items']>;busy:boolean;
  onSave:(rule:unknown,reason:string)=>Promise<boolean>}) {
  const [label,setLabel]=useState(''),[check,setCheck]=useState('necessary_conditions'),[scope,setScope]=useState('')
  const [kind,setKind]=useState('fact'),[expected,setExpected]=useState<Fact>('present')
  const [minimum,setMinimum]=useState(''),[maximum,setMaximum]=useState(''),[unit,setUnit]=useState('')
  const [proof,setProof]=useState(''),[reason,setReason]=useState('')
  return <details className="utility-disclosure">
    <summary>{t('登记边界规则')}</summary>
    <form onSubmit={event=>{
      event.preventDefault()
      const test=kind==='fact'?{expected}:{minimum:Number(minimum),maximum:Number(maximum),unit}
      void onSave({check,kind,label,role_id:scope||null,minimum_evidence:proof,...test},reason)
    }}>
      <label className="field"><span>{t('前提示例')}</span>
        <select aria-label={t('前提示例')} value="" onChange={event=>{
          if(!event.target.value)return
          const [title,evidence]=templates[Number(event.target.value)]
          setLabel(t(title));setProof(t(evidence));setKind('fact');setExpected('present');setCheck('necessary_conditions')
        }}>
          <option value="">{t('自定义或选用示例')}</option>
          {templates.map(([name],index)=><option key={name} value={index}>{t(name)}</option>)}
        </select>
      </label>
      <label className="field"><span>{t('规则名称')}</span><input required minLength={4} maxLength={500}
        value={label} onChange={event=>setLabel(event.target.value)}/></label>
      <div className="form-grid">
        <label className="field"><span>{t('检查项')}</span><select aria-label={t('检查项')} value={check} onChange={event=>setCheck(event.target.value)}>
          {Object.entries(checks).map(([value,name])=><option key={value} value={value}>{t(name)}</option>)}
        </select></label>
        <label className="field"><span>{t('作用范围')}</span><select aria-label={t('作用范围')} value={scope} onChange={event=>setScope(event.target.value)}>
          <option value="">{t('整个课题')}</option>
          {roles.map(role=><option value={role.id} key={role.id}>{role.target_term}</option>)}
        </select></label>
        <label className="field"><span>{t('核对方式')}</span><select aria-label={t('核对方式')} value={kind} onChange={event=>setKind(event.target.value)}>
          <option value="fact">{t('有据可查的事实')}</option><option value="range">{t('定量区间')}</option>
        </select></label>
        {kind==='fact'&&<label className="field"><span>{t('所需条件')}</span>
          <select aria-label={t('所需条件')} value={expected} onChange={event=>setExpected(event.target.value as Fact)}>
            {Object.entries(factLabels).map(([value,name])=><option key={value} value={value}>{t(name)}</option>)}
          </select></label>}
        {kind==='range'&&<>
          <label className="field"><span>{t('下限')}</span><input required type="number" step="any" value={minimum} onChange={event=>setMinimum(event.target.value)}/></label>
          <label className="field"><span>{t('上限')}</span><input required type="number" step="any" value={maximum} onChange={event=>setMaximum(event.target.value)}/></label>
          <label className="field"><span>{t('单位')}</span><input required maxLength={100} value={unit}
            placeholder="millisecond" onChange={event=>setUnit(event.target.value)}/></label>
        </>}
      </div>
      <label className="field"><span>{t('最小补证')}</span><input required minLength={4} maxLength={1000}
        value={proof} onChange={event=>setProof(event.target.value)}/></label>
      <label className="field"><span>{t('登记理由')}</span><input required minLength={4} maxLength={1000}
        value={reason} onChange={event=>setReason(event.target.value)}/></label>
      <button type="submit" className="button primary small" disabled={busy}>{t('保存边界规则')}</button>
    </form>
  </details>
}

function ObservationForm({sources,rule,busy,onSave}:{sources:Source[];rule:Rule;busy:boolean;
  onSave:(evidence:Evidence,value:Fact|null,reason:string)=>Promise<boolean>}) {
  const [sourceId,setSourceId]=useState(''),[locator,setLocator]=useState(''),[quote,setQuote]=useState('')
  const [value,setValue]=useState<Fact>('present'),[reason,setReason]=useState('')
  const source=sources.find(item=>item.id===sourceId)
  return <details className="utility-disclosure">
    <summary>{t(rule.observation?'引用新证据更新观察':'登记条件观察')}</summary>
    {sources.length?<form onSubmit={event=>{
      event.preventDefault()
      void onSave({source_id:sourceId,locator,quote},rule.kind==='fact'?value:null,reason)
    }}>
      <div className="form-grid">
        <label className="field"><span>{t('证据材料')}</span><select aria-label={t('证据材料')} required value={sourceId} onChange={event=>{
          setSourceId(event.target.value);setLocator('')
        }}>
          <option value="">{t('请选择')}</option>
          {sources.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label className="field"><span>{t('原文位置')}</span><select aria-label={t('原文位置')} required value={locator} onChange={event=>setLocator(event.target.value)}>
          <option value="">{t('请选择')}</option>
          {source?.pages.filter(page=>page.text).map(page=><option key={page.locator} value={page.locator}>{page.locator}</option>)}
        </select></label>
      </div>
      {rule.kind==='fact'?<label className="field"><span>{t('观察到的条件')}</span>
        <select aria-label={t('观察到的条件')} value={value} onChange={event=>setValue(event.target.value as Fact)}>
          {Object.entries(factLabels).map(([option,name])=><option key={option} value={option}>{t(name)}</option>)}
        </select></label>:<p>{t('逐字引用一条测量记录，例如')} <code>{'{"value":0.4,"unit":"second"}'}</code></p>}
      <label className="field"><span>{t('原文引文')}</span><textarea rows={3} required minLength={2} maxLength={4000}
        value={quote} onChange={event=>setQuote(event.target.value)}/></label>
      <label className="field"><span>{t('观察依据')}</span><input required minLength={4} maxLength={1000}
        value={reason} onChange={event=>setReason(event.target.value)}/></label>
      <button type="submit" className="button primary small" disabled={busy}>{t('保存条件观察')}</button>
    </form>:<p className="muted">{t('请先在材料与证据中导入授权原文或研究记录。')}</p>}
  </details>
}
