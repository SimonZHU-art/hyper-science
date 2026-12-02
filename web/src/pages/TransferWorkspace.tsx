import {useState} from 'react'
import {post,request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {Candidate,Source} from '../types'
import {frameDirections,frameRoleLabels} from '../shared'
import {TransferComposer} from './TransferComposer'
import {AxisCalibrationEditor} from './AxisCalibrationEditor'
import {BoundaryResults} from './BoundaryConditions'
import type {AxisDraft,FrozenAxis} from './AxisCalibrationEditor'
import type {PriorContrastDraft} from './PriorContrast'

const roles:Record<string,string>=frameRoleLabels
const directions:Record<string,string>=frameDirections
const checks:Record<string,string>={source_support:'来源正文支持',mathematical_form:'数学形式对应',scale:'尺度适配',boundary:'边界条件',
  conservation_or_identification:'守恒或识别条件',measurement:'测量可得性',necessary_conditions:'必要前提',mechanism_conflict:'机制兼容性',empirical_equivalence:'实证支持的机制等价',resources:'验证资源可得性',increment_review:'已有工作与增量评议'}
const status:Record<string,string>={met:'满足',not_met:'不满足',unknown:'待补证'}
const unitReasons:Record<string,string>={unit_missing:'缺单位',quantitative_transformation_missing:'定量变换待说明',compatible_units:'单位可换算',
  incompatible_dimensions:'直接代换的量纲冲突',invalid_normalizer:'特征尺度的量纲或数值不合法',normalizer_missing:'缺正特征尺度',
  valid_normalizers:'两侧可分别归一化',unrecognized_unit:'无法识别单位',frame_unit_missing:'课题结构尚未登记单位',
  frame_unit_mismatch:'目标单位与课题结构不一致',unrecognized_frame_unit:'无法识别课题结构登记的单位'}
const modes:Record<string,string>={qualitative:'定性对应',same_dimension:'同量纲换算',nondimensional:'两侧分别归一化'}
const option=(key:string,label:string)=> <option key={key} value={key}>{t(label)}</option>

type Version = {version:number;sha256:string;reason:string;proposal:any;methods:Record<string,any>;composition?:any}
type AxisVersion=Version&{calibrations?:Record<string,FrozenAxis>}
type Review = {id:string;version:number;kind:string;subject:string;verdict:string;reason:string;minimum_evidence:string;evidence?:{locator:string;quote:string}}
type Workspace = {editable:boolean;current:AxisVersion;history:AxisVersion[];reviews:Review[];active_review_ids:string[];assessment:any;
  public_sources:{id:string;title:string;abstract?:string}[];target_roles?:TargetRole[]}
type Point = {id:string;label:string}
type TargetRole={id:string;label:string;term:string;role_type:string|null;unit:string;aliases?:string[]}
type DirectionClaim={component_id:string;relation_id:string;direction:string;target_labels:string[];issues?:string[]}
type CompositionReadout={
  components:{id:string;title:string}[]
  interfaces:{source_label:string;target_label:string;relationship:string}[]
  conflict_notes:string
  assumptions:string[]
  conflicts:{roles:string[];claims?:DirectionClaim[]}[]
  direction_check?:{basis:string;status:string;unresolved:DirectionClaim[]}
}

export function TransferWorkspace({project,candidate,options,sources,onUpdate}:{project:string;candidate:Candidate;
  options:Candidate[];sources:Source[];onUpdate?:()=>Promise<unknown>}) {
  const path=`/projects/${project}/candidates/${candidate.id}/transfer`
  const [workspace,setWorkspace]=useState<Workspace>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function load(endpoint=path,body?:unknown) {
    setBusy(true);setError('')
    try {
      const latest:Workspace=body?await post(endpoint,body):await request(endpoint)
      setWorkspace(latest)
      if(body) await onUpdate?.()
    } catch (failure) {
      setError(failure instanceof Error?failure.message:t('无法读取映射审查'))
    } finally { setBusy(false) }
  }
  const assessment=candidate.transfer_assessment||workspace?.assessment
  if(!candidate.transfer_version||!assessment) return null
  const study=candidate.study
  const reviewedDifference=study?.increment_comparison?.state==='documented_difference'&&
    study.plan.sha256===candidate.transfer_assessment?.methods?.increment_review?.study_sha256
  const entities:Point[]=candidate.native_mechanism.entities.map((item:any)=>({id:item.entity_id,label:item.label}))
  const label=(id:string)=>entities.find(entity=>entity.id===id)?.label||id
  const relations:Point[]=candidate.native_mechanism.relations.map((item:any)=>({id:item.relation_id,
    label:`${label(item.from_entity_id)} → ${label(item.to_entity_id)}`}))
  const revisionKey=workspace?.current.sha256||candidate.transfer_sha256
  const composition:CompositionReadout|undefined=candidate.composition||workspace?.current.composition
  const summary=(code:string,state:string)=><div className="transfer-check" key={code}><span>{t(code)}</span><Badge tone={state==='met'?'teal':'amber'}>{t(status[state])}</Badge></div>
  return <section className="panel transfer-workspace">
    <div className="drawer-section-title"><h3>{t('映射与方法审查')}</h3><Badge>v{workspace?.current.version||candidate.transfer_version}</Badge></div>
    {assessment.action==='blocked'&&<Notice tone="warning">{t('当前映射有明确冲突，请修订或暂存后再选择')}</Notice>}
    {summary('结构对应',assessment.claims.structural_correspondence)}
    {summary('数学形式对应',assessment.claims.mathematical_form)}
    {summary('实证支持的机制等价',assessment.claims.empirical_equivalence)}
    {assessment.relations.map((item:any)=><div className="mapping-detail" key={item.id}><strong>{relations.find(point=>point.id===item.id)?.label||item.id}</strong>
      <small>{t('来源方向 {0} · 目标方向 {1}',[t(directions[item.source]),t(directions[item.target])])} · {t(status[item.status])}</small>
      {item.transformed&&<small>{t('换算后来源方向')} · {t(directions[item.transformed])} · {
        t(item.calibration_review==='met'?'方向转换已审查':'方向转换待审查')}</small>}
      {assessment.frame_binding?.relations[item.id]?.map((reference:{item_id:string;label:string;direction:string})=>
        <small className="muted" key={reference.item_id}>{t('课题结构登记的关系')} · {reference.label} · {t(directions[reference.direction])}</small>)}
    </div>)}
    {!!assessment.frame_binding?.unbound_targets.length&&<p className="muted">{t('以下角色待绑定到课题结构')} · {
      assessment.frame_binding.unbound_targets.map((id:string)=>candidate.proposal.target_entities.find((entry:any)=>entry.entity_id===id)?.label||id).join('、')
    }</p>}
    {!!assessment.frame_role_review?.length&&<p className="muted">{t('候选与课题结构的角色类型待核')} · {
      assessment.frame_role_review.map((id:string)=>assessment.frame_binding.roles[id].label).join('、')
    }</p>}
    {!!assessment.frame_binding?.duplicate_targets.length&&<p className="muted">{t('多个映射端点绑定到同一个结构项，请核对其分工。')}</p>}
    {assessment.frame_binding?.conflicts.map(([id,label,otherId,other]:string[])=><Notice key={id+otherId} tone="warning">
      {t('课题的目标或约束冲突')} · {label} ↔ {other}</Notice>)}
    <details className="utility-disclosure"><summary>{t('单位、尺度与必要条件')}</summary><div className="disclosure-content">
      {assessment.units.map((item:any)=>{
        const role=assessment.frame_binding?.roles[item.target_id]
        return <div key={item.id} className="mapping-detail">
          <div className="transfer-check"><span>{label(item.id)}{role&&` → ${role.term}`} · {t(unitReasons[item.reason])}</span>
            <Badge>{t(status[item.status])}</Badge></div>
          {role?.matched_alias&&<small>{t('经同义术语绑定')} · {role.matched_alias} → {role.term}</small>}
          {role?.affected_relations.length>0&&<small>{t('受影响的关系')} · {
            role.affected_relations.map((id:string)=>relations.find(point=>point.id===id)?.label||id).join('、')}</small>}
        </div>
      })}
      {Object.entries(assessment.methods).map(([key,value])=>{
        const state=(value as {status:string}).status
        return summary(checks[key],key==='increment_review'&&state==='met'&&!reviewedDifference?'unknown':state)
      })}
    </div></details>
    {assessment.condition_rules&&<BoundaryResults version={assessment.condition_profile_version} rules={assessment.condition_rules}/>}
    {assessment.axis_checks&&<details className="utility-disclosure"><summary>{t('坐标变换与依据')}</summary>
      {Object.entries(assessment.axis_checks).map(([id,entry])=>{
        const check=entry as {offset:string;scale:string;status:string;reason:string;source_interval:string[];target_interval:string[]}
        return <div className="mapping-detail" key={id}><strong>{label(id)}</strong> <Badge>{t(status[check.status])}</Badge>
          <p><code>y = ({check.scale}) × x + ({check.offset})</code></p>
          <small>{check.source_interval.join('–')} → {check.target_interval.join('–')} · {t(axisReasons[check.reason]||unitReasons[check.reason])}</small>
        </div>
      })}
    </details>}
    {composition&&<CompositionReadoutView composition={composition}/>}
    {!workspace&&<button className="button secondary small" type="button" disabled={busy} onClick={()=>void load()}>
      <Icon name="settings" size={16}/>{t('打开审查与修订')}</button>}
    {error&&<Notice tone="warning">{error}</Notice>}
    {workspace&&<>
      <details className="utility-disclosure"><summary>{t('历史映射与审查记录')} <span>{workspace.history.length} / {workspace.reviews.length}</span></summary>
        {workspace.history.map(version=><details className="mapping-detail" key={version.sha256}>
          <summary>v{version.version} · {version.reason||t('本轮原始草案')}</summary>
          <ul>{Object.entries(version.proposal.entity_choices).map(([key,choice])=><li key={key}>{label(key)} → {(choice as any).target_label||t('尚无对应')}</li>)}</ul>
          {version.composition&&<p>{version.composition.conflict_notes}</p>}
          {Object.entries(version.calibrations||{}).map(([id,axis])=><div className="mapping-detail" key={id}>
            <strong>{label(id)} · {t('坐标变换与依据')}</strong><p>{axis.application_range}</p>
            {axis.anchors.map((anchor,index)=><blockquote key={index}>{anchor.quote}<small>{anchor.locator}</small></blockquote>)}
          </div>)}
          {workspace.reviews.filter(item=>item.version===version.version).map(item=><div className="mapping-detail" key={item.id}>
            <strong>{t(checks[item.subject]||label(item.subject))} · {t(status[item.verdict])}</strong>
            {workspace.active_review_ids.includes(item.id)&&<Badge>{t('当前适用')}</Badge>}
            <p>{item.reason}</p>{item.minimum_evidence&&<p>{t('最小补证')} · {item.minimum_evidence}</p>}
            {item.evidence&&<blockquote>{item.evidence.quote} <small>{item.evidence.locator}</small></blockquote>}
          </div>)}
        </details>)}
      </details>
      {workspace.editable&&onUpdate&&<div className="transfer-forms" key={revisionKey}>
        <RevisionForm version={workspace.current} entities={entities} relations={relations} targetRoles={workspace.target_roles||[]} sources={sources}
          busy={busy} save={body=>load(path+'/versions',body)}/>
        <ReviewForm key={study?.plan?.sha256} workspace={workspace} entities={entities} relations={relations} sources={sources}
          study={study} busy={busy} save={body=>load(path+'/reviews',body)}/>
        <TransferComposer candidate={candidate} options={options} version={workspace.current} busy={busy} save={body=>load(path+'/versions',body)}/>
      </div>}
    </>}
  </section>
}

const directionIssues:Record<string,string>={unregistered_role:'尚未绑定课题角色',
  duplicate_role_binding:'同一课题角色对应多个端点',role_type_unresolved:'角色类型尚未对齐'}

function CompositionReadoutView({composition}:{composition:CompositionReadout}) {
  const check=composition.direction_check
  const titles=new Map(composition.components.map(row=>[row.id,row.title]))
  const claim=(row:DirectionClaim)=> <li key={row.component_id+row.relation_id}>
    <strong>{titles.get(row.component_id)}</strong> · {row.target_labels.join(' → ')} · {t(directions[row.direction])}
    {row.issues?.map(issue=><span key={issue}> · {t(directionIssues[issue]||issue)}</span>)}
  </li>
  return <details className="utility-disclosure composition-direction" open={composition.conflicts.length>0}>
    <summary>{t('组合接口与冲突')}</summary>
    {check&&<p>{t(check.basis==='reviewed_target_roles'?'依据当前课题已确认的角色比对作用方向。':'按完全相同的术语和角色类型比对作用方向。')}</p>}
    {composition.conflicts.map((item,index)=><div className="mapping-detail" key={index}>
      <strong>{item.roles.join(' → ')} · {t('作用方向冲突')}</strong>
      {item.claims&&<ul>{item.claims.map(claim)}</ul>}
    </div>)}
    {!!check?.unresolved.length&&<div className="mapping-detail">
      <strong>{t('待确认的作用关系')}</strong><ul>{check.unresolved.map(claim)}</ul>
    </div>}
    <ul>{composition.interfaces.map((link,index)=><li key={index}>{link.source_label} → {link.target_label} · {link.relationship}</li>)}</ul>
    <p>{composition.conflict_notes}</p>
    <ul>{composition.assumptions.map((assumption,index)=><li key={index}>{assumption}</li>)}</ul>
  </details>
}

const axisReasons:Record<string,string>={axis_binding_changed:'映射角色已变更，需重新绑定校准点',axis_evidence_excluded:'校准证据已排除',
  axis_units_needed:'请登记来源和目标轴单位',axis_unmatched_units:'校准单位与映射方法不一致'}

function axisDraft(axis?:FrozenAxis):AxisDraft|null {
  return axis?{application_range:axis.application_range,anchors:axis.anchors.map(item=>({
    source_id:item.source_id,locator:item.locator,quote:item.quote,scope:'project_material',
  }))}:null
}

function RevisionForm({version,entities,relations,targetRoles,sources,busy,save}:{version:AxisVersion;entities:Point[];relations:Point[];
  targetRoles:TargetRole[];sources:Source[];busy:boolean;save:(body:unknown)=>void}){
  const [kind,setKind]=useState('entity')
  const [point,setPoint]=useState(entities[0]?.id||'')
  const [choice,setChoice]=useState<any>(version.proposal.entity_choices[entities[0]?.id]||{target_type:'unknown',rationale:''})
  const [method,setMethod]=useState<any>(version.methods[entities[0]?.id]||{mode:'qualitative',explanation:''})
  const [calibration,setCalibration]=useState<AxisDraft|null>(axisDraft(version.calibrations?.[entities[0]?.id]))
  const [reason,setReason]=useState('')
  function select(next:string,id:string) {
    setKind(next);setPoint(id)
    setChoice(next==='entity'?(version.proposal.entity_choices[id]||{target_type:'unknown',rationale:''}):
      (version.proposal.relation_choices[id]||{target_direction:null,rationale:''}))
    setMethod(version.methods[id]||{mode:'qualitative',explanation:''})
    setCalibration(axisDraft(version.calibrations?.[id]))
  }
  return <details className="utility-disclosure"><summary>{t('修订一条映射或量纲变换')}</summary>
    <form className="mechanism-editor" onSubmit={e=>{e.preventDefault();save({expected_version:version.version,reason,
      ...(kind==='entity'?{entity_changes:{[point]:{...choice,target_label:choice.target_label||null}},
        ...(calibration||version.calibrations?.[point]?{calibrations:{[point]:calibration}}:{}),
        methods:method.explanation?.trim()?{[point]:method}:{}}:{relation_changes:{[point]:{...choice,target_direction:choice.target_direction||null}}})})}}>
      <div className="form-grid"><label className="field"><span>{t('映射项')}</span><select value={kind} onChange={e=>select(e.target.value,(e.target.value==='entity'?entities:relations)[0].id)}>
        {option('entity','研究对象')}{option('relation','关系')}</select></label>
        <label className="field"><span>{t('选择映射槽位')}</span><select value={point} onChange={e=>select(kind,e.target.value)}>{(kind==='entity'?entities:relations).map(item=><option key={item.id} value={item.id}>{item.label}</option>)}</select></label></div>
      {kind==='entity'?<>
        {!!targetRoles.length&&<label className="field"><span>{t('选用课题结构中的角色')}</span>
          <select value={targetRoles.find(role=>role.term===choice.target_label||role.aliases?.includes(choice.target_label))?.id||''} onChange={e=>{
            const role=targetRoles.find(item=>item.id===e.target.value)
            if(role){
              setChoice({...choice,target_label:role.term,target_type:role.role_type||choice.target_type})
              setMethod({...method,target_unit:role.unit})
            }
          }}><option value="">{t('选择已绑定的角色')}</option>{targetRoles.map(role=><option key={role.id} value={role.id}>{role.term}</option>)}</select>
        </label>}
        <div className="form-grid"><label className="field"><span>{t('目标角色')}</span><input value={choice.target_label||''} onChange={e=>setChoice({...choice,target_label:e.target.value})}/></label>
          <label className="field"><span>{t('角色类型')}</span><select value={choice.target_type} onChange={e=>setChoice({...choice,target_type:e.target.value})}>{Object.entries(roles).map(([key,value])=>option(key,value))}</select></label></div>
        <label className="field"><span>{t('新增假设')}</span><textarea rows={2} value={choice.assumption||''} onChange={e=>setChoice({...choice,assumption:e.target.value})}/></label>
        <details className="utility-disclosure"><summary>{t('跨类型转换与反驳')}</summary>
          <label className="checkbox-label"><input type="checkbox" checked={!!choice.bridge} onChange={e=>setChoice({...choice,bridge:e.target.checked?{transformation:'',condition:'',falsifier:''}:null})}/><span>{t('记录跨类型转换')}</span></label>
          {choice.bridge&&(['transformation','condition','falsifier'] as const).map((key,index)=><label key={key} className="field"><span>{t(['转换关系','成立条件','反驳方式'][index])}</span><input value={choice.bridge[key]} onChange={e=>setChoice({...choice,bridge:{...choice.bridge,[key]:e.target.value}})}/></label>)}
        </details>
        <AxisCalibrationEditor draft={calibration} sources={sources} onChange={setCalibration}/>
        <details className="utility-disclosure"><summary>{t('量纲与变换')}</summary>
          <label className="field"><span>{t('变换方式')}</span><select value={method.mode} onChange={e=>setMethod({...method,mode:e.target.value})}>{Object.entries(modes).map(([key,value])=>option(key,value))}</select></label>
          {method.mode!=='qualitative'&&<div className="form-grid">{(['source','target'] as const).map(side=><label className="field" key={side}><span>{t(side==='source'?'来源单位':'目标单位')}</span><input value={method[side+'_unit']||''} onChange={e=>setMethod({...method,[side+'_unit']:e.target.value})}/></label>)}</div>}
          {method.mode==='nondimensional'&&(['source','target'] as const).map(side=><fieldset key={side}><legend>{t(side==='source'?'来源特征尺度':'目标特征尺度')}</legend><div className="form-grid">
            <label className="field"><span>{t('数值')}</span><input type="number" step="any" value={method[side+'_scale']?.value??''} onChange={e=>setMethod({...method,[side+'_scale']:{unit:method[side+'_scale']?.unit||method[side+'_unit']||'',value:e.target.value===''?null:Number(e.target.value)}})}/></label>
            <label className="field"><span>{t('单位')}</span><input value={method[side+'_scale']?.unit||''} onChange={e=>setMethod({...method,[side+'_scale']:{value:method[side+'_scale']?.value??null,unit:e.target.value}})}/></label></div></fieldset>)}
          <label className="field"><span>{t('变换依据')}</span><textarea rows={2} value={method.explanation} onChange={e=>setMethod({...method,explanation:e.target.value})}/></label>
        </details>
      </>:<label className="field"><span>{t('目标作用方向')}</span><select value={choice.target_direction||''} onChange={e=>setChoice({...choice,target_direction:e.target.value})}>
        {option('','尚无对应')}{Object.entries(directions).map(([key,value])=>option(key,value))}</select></label>}
      <label className="field"><span>{t('映射依据')}</span><textarea rows={2} value={choice.rationale||''} onChange={e=>setChoice({...choice,rationale:e.target.value})}/></label>
      <label className="field"><span>{t('修订理由')}</span><input value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <button className="button secondary small" disabled={busy||reason.trim().length<2||choice.rationale?.trim().length<5}>{t('保存新映射版本')}</button>
    </form></details>
}

function ReviewForm({workspace,entities,relations,sources,study,busy,save}:{workspace:Workspace;entities:Point[];relations:Point[];
  sources:Source[];study:any;busy:boolean;save:(body:unknown)=>void}) {
  const [kind,setKind]=useState('method'),[subject,setSubject]=useState('boundary'),[verdict,setVerdict]=useState('unknown')
  const [reason,setReason]=useState(''),[minimum,setMinimum]=useState(''),[quote,setQuote]=useState(''),[locator,setLocator]=useState('')
  const [anchor,setAnchor]=useState('')
  const [comparisonId,setComparisonId]=useState('')
  const subjects=kind==='method'?Object.entries(checks).map(([id,label])=>({id,label:t(label)})):kind==='entity'?entities:relations
  const prior=[...workspace.reviews].reverse().find(item=>item.kind===kind&&item.subject===subject&&workspace.active_review_ids.includes(item.id))
  const local=sources.find(source=>anchor==='local:'+source.id)
  const online=workspace.public_sources.find(source=>anchor==='public:'+source.id)
  const pages=local?.pages||(online?[{locator:'title',text:online.title},...(online.abstract?[{locator:'abstract',text:online.abstract}]:[])]:[])
  const incrementReview=kind==='method'&&subject==='increment_review'&&verdict==='met'
  const result=study?.increment_comparison
  const checked=new Set(result?.rows.filter((row:{status:string})=>row.status==='testable_difference')
    .map((row:{source_id:string})=>row.source_id)||[])
  const comparisons:PriorContrastDraft[]=result?.state==='documented_difference'
    ? study.plan.prior_contrasts.filter((row:PriorContrastDraft)=>checked.has(row.prior_source_id)) : []
  const selected=comparisons.find(row=>row.prior_source_id===comparisonId)?.evidence
  const evidence=incrementReview?(selected?{source_id:selected.source_id,locator:selected.locator,quote:selected.quote,scope:selected.scope}:null)
    :anchor&&locator&&quote.trim()?{source_id:anchor.split(':')[1],locator,quote,scope:local?'project_material':'discovery_source'}:null
  return <details className="utility-disclosure"><summary>{t('提出质疑或记录方法审查')}</summary>
    <form className="mechanism-editor" onSubmit={e=>{e.preventDefault();save({expected_version:workspace.current.version,
      kind,subject,verdict,reason,minimum_evidence:minimum,evidence,supersedes:prior?.verdict==='not_met'?prior.id:null,
      expected_study_sha256:incrementReview?study?.plan?.sha256:null})}}>
      <div className="form-grid"><label className="field"><span>{t('审查对象')}</span><select value={kind} onChange={e=>{setKind(e.target.value);setSubject(e.target.value==='method'?'boundary':(e.target.value==='entity'?entities:relations)[0].id)}}>
        {option('method','方法和边界')}{option('entity','研究对象')}{option('relation','关系')}</select></label>
        <label className="field"><span>{t('审查项')}</span><select value={subject} onChange={e=>setSubject(e.target.value)}>{subjects.map(item=><option value={item.id} key={item.id}>{item.label}</option>)}</select></label>
        <label className="field"><span>{t('判定')}</span><select value={verdict} onChange={e=>setVerdict(e.target.value)}>{Object.entries(status).map(([key,value])=>option(key,value))}</select></label></div>
      <label className="field"><span>{t('理由')}</span><textarea rows={2} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <label className="field"><span>{t('最小补证')}</span><textarea rows={2} value={minimum} onChange={e=>setMinimum(e.target.value)}/></label>
      {incrementReview?(comparisons.length?<><label className="field"><span>{t('已登记的差异证据')}</span>
        <select value={comparisonId} onChange={e=>setComparisonId(e.target.value)}>{option('','选择差异证据')}
          {comparisons.map(row=><option key={row.prior_source_id} value={row.prior_source_id}>{row.prior_source_id} · {row.prior_method}</option>)}
        </select></label>{selected&&<blockquote>{selected.quote}<small> · {selected.locator}</small></blockquote>}</>
        :<Notice>{t('请先为当前验证方案完成有原文依据的已有工作对照')}</Notice>):<>
      <label className="field"><span>{t('来源材料')}</span><select value={anchor} onChange={e=>{setAnchor(e.target.value);setLocator('');setQuote('')}}>
        {option('','选择材料')}{sources.map(item=><option key={item.id} value={'local:'+item.id}>{item.name}</option>)}
        {workspace.public_sources.map(item=><option key={item.id} value={'public:'+item.id}>{item.title}</option>)}</select></label>
      {anchor&&<><label className="field"><span>{t('原文位置')}</span><select value={locator} onChange={e=>setLocator(e.target.value)}>{option('','选择位置')}{pages.map(item=><option key={item.locator}>{item.locator}</option>)}</select></label>
        {locator&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{pages.find(item=>item.locator===locator)?.text}</blockquote></details>}
        <label className="field"><span>{t('原文引文')}</span><textarea rows={2} value={quote} onChange={e=>setQuote(e.target.value)}/></label></>}
      </>}
      <button className="button secondary small" disabled={busy||reason.trim().length<4||(verdict==='unknown'?!minimum.trim():!evidence)}>{t('保存审查记录')}</button>
    </form></details>
}
