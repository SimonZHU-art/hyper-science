import {useState} from 'react'
import {post,request,upload} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'

type Setup={study_sha256:string;specification:{unit:string;minimum_effect:number;minimum_samples:number};
  groups:Record<string,string>;observable:string}
type Trial={id:string;cancelled:number|null;validated:boolean;source_eligible:boolean;statement:string|null;
  admission:{scenario:string;batch:string;operator_id?:string;operator_name?:string;reserved_hours:number;setup:Setup};
  result?:{analysis:{outcome:string;comparisons:{group:string;delta:number;direction:string}[]};
    log:{elapsed_hours:number;compute_hours:number;equipment_hours:number;target_context:string};
    within_authorization:boolean;within_resource_limits:boolean;reuses_observations:boolean}|null}
type Workspace={setup:Setup|null;authority:{authorization_id:string|null};remaining_hours:number|null;
  operators:{id:string;name:string}[];records:Trial[]}
const scenarios:Record<string,string>={pilot:'最小试次',pressure:'压力试次',boundary:'边界试次',replication:'独立重复'}
const outcomes:Record<string,string>={supports_main:'观测支持主预测',supports_competing:'观测支持竞争预测',
  refutes_main:'触及主预测反驳条件',inconclusive:'观测尚不足以区分'}
const directions:Record<string,string>={higher:'上升',lower:'下降',unchanged:'无变化'}

function download(name:string,text:string) {
  const url=URL.createObjectURL(new Blob([text],{type:'text/plain'}))
  const link=document.createElement('a')
  link.href=url;link.download=name;link.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),500)
}

export function TrialPanel({project,candidate,editable,onChange}:{project:string;candidate:string;editable:boolean;onChange?:()=>Promise<unknown>}) {
  const [data,setData]=useState<Workspace>()
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const path=`/projects/${project}/candidates/${candidate}/trials`
  async function update(fn?:()=>Promise<Workspace>) {
    setBusy(true);setError('')
    try {
      setData(fn?await fn():await request(path))
      if(fn)await onChange?.()
    } catch(failure){setError(failure instanceof Error?failure.message:t('无法读取试次'))}
    finally{setBusy(false)}
  }
  return <details className="panel comparison-board study-plan" onToggle={e=>{if(e.currentTarget.open&&!data&&!busy)void update()}}>
    <summary><Icon name="flask" size={18}/>{t('试次与独立重复')}</summary>
    {error&&<Notice tone="warning">{error}</Notice>}
    {data&&<>
      {!data.setup&&<p className="muted">{t('先在当前预测方案中冻结定量试次规格。')}</p>}
      {data.setup&&<p>{data.setup.observable} · {t('单位')} {data.setup.specification.unit} ·
        {' '}{t('最小差异 {0}，每组至少 {1} 个观测',[data.setup.specification.minimum_effect,data.setup.specification.minimum_samples])}</p>}
      {editable&&data.setup&&!data.authority.authorization_id&&<p className="muted">{t('登记新试次需要当前方案的人工验证授权。')}</p>}
      {editable&&data.setup&&data.authority.authorization_id&&
        <TrialAdmissionForm key={data.authority.authorization_id} data={data} busy={busy} save={body=>update(()=>post(path,body))}/>}
      {data.records.map(row=><TrialReceipt key={row.id} row={row} busy={busy} editable={editable}
        attach={(file,rights)=>update(async()=>{
          const source=await upload(project,new File([file],`trial-${row.id}.txt`,{type:'text/plain'}),rights)
          return post(`${path}/${row.id}/observations`,{source_id:source.id})
        })} sign={signature=>update(()=>post(`${path}/${row.id}/signature`,{signature}))}
        cancel={reason=>update(()=>post(`${path}/${row.id}/cancel`,{reason}))}/>)}
      <button type="button" className="button ghost small" disabled={busy} onClick={()=>void update()}>{t('刷新试次与授权')}</button>
    </>}
  </details>
}

function TrialAdmissionForm({data,busy,save}:{data:Workspace;busy:boolean;save:(value:unknown)=>void}) {
  const [scenario,setScenario]=useState('pilot'),[operator,setOperator]=useState(''),[reference,setReference]=useState('')
  const [batch,setBatch]=useState(''),[hours,setHours]=useState('')
  const previous=data.records.filter(row=>row.validated&&row.source_eligible&&row.admission.scenario!=='replication')
  return <form className="mechanism-editor" onSubmit={e=>{e.preventDefault();save({authorization_id:data.authority.authorization_id,
    scenario,batch,reserved_hours:Number(hours),operator_id:operator||null,reference_trial_id:scenario==='replication'?reference:null})}}>
    <small>{t('剩余授权 {0} 小时',[Number((data.remaining_hours||0).toFixed(3))])}</small>
    <div className="form-grid">
      <label className="field"><span>{t('试次情景')}</span><select value={scenario} onChange={e=>{setScenario(e.target.value);setReference('')}}>
        {Object.entries(scenarios).map(([key,label])=><option key={key} value={key}>{t(label)}</option>)}</select></label>
      <label className="field"><span>{t('试次批次')}</span><input value={batch} required maxLength={100} onChange={e=>setBatch(e.target.value)}/></label>
      <label className="field"><span>{t('预留用时（小时）')}</span><input type="number" required min="0" max={data.remaining_hours??undefined} step="any"
        value={hours} onChange={e=>setHours(e.target.value)}/></label>
      <label className="field"><span>{t('试次操作者')}</span><select value={operator} onChange={e=>setOperator(e.target.value)} required={scenario==='replication'}>
        <option value="">{t('本机研究者')}</option>{data.operators.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      {scenario==='replication'&&<label className="field"><span>{t('要独立重复的原试次')}</span><select required value={reference} onChange={e=>setReference(e.target.value)}>
        <option value="">{t('选择原试次')}</option>{previous.map(row=><option key={row.id} value={row.id}>{row.admission.batch} · {t(scenarios[row.admission.scenario])}</option>)}</select></label>}
    </div>
    <button className="button secondary small" disabled={busy||Number(hours)<=0||batch.trim().length<2}>{t('预留资源并登记试次')}</button>
  </form>
}

function TrialReceipt({row,busy,editable,attach,sign,cancel}:{row:Trial;busy:boolean;editable:boolean;
  attach:(file:File,rights:string)=>void;sign:(signature:string)=>void;cancel:(reason:string)=>void}) {
  const [file,setFile]=useState<File>(),[rights,setRights]=useState(''),[signature,setSignature]=useState(''),[reason,setReason]=useState('')
  const setup=row.admission.setup
  const status=row.cancelled?'已取消':row.result?row.validated?'已登记观测':'已读取观测，待签署':'已预留，待提交观测'
  return <details className="utility-disclosure">
    <summary>{row.admission.batch} · {t(scenarios[row.admission.scenario])} · {t(status)}</summary>
    <p>{row.admission.operator_name||t('本机研究者')} · {t('预留用时（小时）')} {row.admission.reserved_hours}</p>
    {row.result&&<>
      <Badge>{t(outcomes[row.result.analysis.outcome])}</Badge>
      <p>{t('用时 {0} h · 计算 {1} h · 设备 {2} h',[row.result.log.elapsed_hours,row.result.log.compute_hours,row.result.log.equipment_hours])}</p>
      <ul>{row.result.analysis.comparisons.map((item,index)=><li key={item.group}>
        {t('对照 {0}',[index+1])} · {setup.groups[item.group]} · {t(directions[item.direction])} · Δ {Number(item.delta.toPrecision(6))} {setup.specification.unit}
      </li>)}</ul>
      {!row.source_eligible&&<Notice tone="warning">{t('试次原始记录已排除')}</Notice>}
      {!row.result.within_authorization&&<Notice tone="warning">{t('用时超出试次授权范围')}</Notice>}
      {row.result.within_authorization&&!row.result.within_resource_limits&&<Notice tone="warning">{t('试次超出方案计算或设备上限')}</Notice>}
      {row.result.reuses_observations&&<Notice>{t('观测与另一试次相同，已记录，待核对独立性。')}</Notice>}
      {!!row.admission.operator_id&&!!row.statement&&!row.validated&&editable&&<div className="mechanism-editor">
        <button type="button" className="button secondary small" onClick={()=>download(`trial-statement-${row.id}.json`,row.statement!)}>{t('下载待签试次声明')}</button>
        <label className="field"><span>{t('试次 Ed25519 签名')}</span><input value={signature} maxLength={128} onChange={e=>setSignature(e.target.value)}/></label>
        <button type="button" className="button primary small" disabled={busy||!/^[a-fA-F0-9]{128}$/.test(signature.trim())}
          onClick={()=>sign(signature.trim())}>{t('校验并登记试次签名')}</button>
      </div>}
    </>}
    {!row.cancelled&&!row.result&&editable&&<div className="mechanism-editor">
      <button type="button" className="button secondary small" onClick={()=>download(`trial-${row.id}.txt`,JSON.stringify({
        protocol:'hyper-science-manual-trial-v1',trial_id:row.id,study_sha256:setup.study_sha256,unit:setup.specification.unit,
        groups:Object.fromEntries(Object.keys(setup.groups).map(key=>[key,[]])),
        elapsed_hours:null,compute_hours:null,equipment_hours:null,target_context:'',conditions:'',boundary_or_constraint:'',
      },null,2))}>{t('下载试次记录模板')}</button>
      <ul>{Object.entries(setup.groups).map(([key,value])=><li key={key}><code>{key}</code> · {value}</li>)}</ul>
      <label className="field"><span>{t('选择已填写的试次文件')}</span><input type="file" accept=".txt,.json"
        onChange={e=>setFile(e.target.files?.[0])}/></label>
      <label className="field"><span>{t('材料权利与使用范围')}</span><input value={rights} onChange={e=>setRights(e.target.value)}/></label>
      <button type="button" className="button primary small" disabled={busy||!file||!rights.trim()} onClick={()=>file&&attach(file,rights)}>
        {t('提交原始试次记录')}</button>
      <details className="utility-disclosure"><summary>{t('取消未提交的试次')}</summary>
        <label className="field"><span>{t('取消理由')}</span><input value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <button type="button" className="button ghost small" disabled={busy||reason.trim().length<4} onClick={()=>cancel(reason)}>
          {t('取消试次并释放预留')}</button></details>
    </div>}
  </details>
}
