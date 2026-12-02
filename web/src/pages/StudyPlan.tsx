import {useState} from 'react'
import {post,request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {Candidate,Source} from '../types'
import {JointExperimentForm,JointExperimentSummary} from './JointExperiment'
import type {JointDraft,JointTemplate} from './JointExperiment'
import {PriorContrastEditor,PriorContrastSummary} from './PriorContrast'
import type {PriorContrastDraft,PriorPublication} from './PriorContrast'

const directionLabels:Record<string,string>={higher:'上升',lower:'下降',unchanged:'无变化'}
const evidenceState:Record<string,string>={met:'具备',not_met:'不具备',unknown:'待确认'}
const issues:Record<string,string>={unbound_measurement:'观测量或映射角色未绑定',missing_evidence_anchor:'需定位支持材料',
  indistinguishable_outcomes:'主假设和竞争解释给出相同结果，或干预与对照相同',invalid_falsifier:'反驳条件与原预测相同',duplicate_prediction:'已有相同的预测'}

type Anchor={source_id:string;locator:string;quote:string}
type Prediction={target_id:string;observable:string;measurement:string;intervention:string;control:string;expected:string;
  competing:string;falsifier:string;rationale:string;source_scope:'project_material'|'discovery_source';anchor:Anchor;
  magnitude?:{low:number|null;high:number|null;unit:string}|null}
type Effort={hours:number|null;compute:string;equipment:string;opportunity_cost:string;stop_rule:string}
type TrialSpec={prediction_index:number;unit:string;minimum_effect:number|null;minimum_samples:number|null;
  max_compute_hours:number|null;max_equipment_hours:number|null}
type ResearchDraft={hypothesis:string;competing_hypothesis:string;minimum_experiment:string;resources:string;purpose:string;reconstruction_source_id:string;predictions:Prediction[];effort:Effort|null;
  joint_design:JointDraft|null;trial_specification:TrialSpec|null;prior_contrasts:PriorContrastDraft[]}
type StudyData={study?:any;editable:boolean;mapping_sha256:string;history:any[];targets:{entity_id:string;label:string}[];observables:string[];
  sources:{id:string;title:string;abstract:string}[];joint_template?:JointTemplate|null;prior_publications:PriorPublication[]}
const newPrediction=():Prediction=>({target_id:'',observable:'',measurement:'',intervention:'',control:'',expected:'higher',competing:'unchanged',
  falsifier:'unchanged',rationale:'',source_scope:'discovery_source',anchor:{source_id:'',locator:'',quote:''},magnitude:null})

export function StudyPlan({candidate,project,materials,onChange}:{candidate:Candidate;project?:string;materials?:Source[];onChange?:()=>Promise<unknown>}) {
  const [details,setDetails]=useState<StudyData>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const study=candidate.study||details?.study
  const path=`/projects/${project}/candidates/${candidate.id}/study`
  async function load(body?:unknown) {
    setBusy(true);setError('')
    try {
      setDetails(body?await post(path+'/versions',body):await request(path))
      if(body)await onChange?.()
    } catch(failure) {setError(failure instanceof Error?failure.message:t('无法读取验证方案'))}
    finally {setBusy(false)}
  }
  if(!study&&!candidate.transfer_sha256)return null
  return <section className="panel study-plan">
    <div className="drawer-section-title"><h3>{t('可区分预测')}</h3>{study&&<Badge tone={study.state==='ready_for_comparison'?'teal':'amber'}>
      {t(study.state==='ready_for_comparison'?'可比较的验证方案':'待探索')}
    </Badge>}</div>
    {study?.purpose==='known_reconstruction'&&<Badge>{t('已知案例重建')}</Badge>}
    {study?.reason==='mapping_changed'&&<Notice>{t('映射已变更，请为当前版本重新确认预测。')}</Notice>}
    {study?.reason==='joint_component_changed'&&<Notice tone="warning">{t('组件或其证据已变更，请先更新组合。')}</Notice>}
    {study?.joint_plan&&<JointExperimentSummary plan={study.joint_plan}/>}
    <PriorContrastSummary study={study} reviewed={study?.increment_comparison?.state==='documented_difference'&&
      candidate.transfer_assessment?.methods?.increment_review?.study_sha256===study.plan.sha256}/>
    {study&&<><p>{t('测量')}: {t(evidenceState[study.availability.measurement])} · {t('验证资源')}: {t(evidenceState[study.availability.resources])}</p>
      {study.plan&&<div className="mapping-detail"><strong>{t('最小区分实验')}</strong><p>{study.plan.minimum_experiment}</p>
        <small>{t('竞争解释')} · {study.plan.competing_hypothesis}</small></div>}
      {!study.predictions.length&&<p>{t('为预测绑定观测量、依据和反驳条件。')}</p>}
      {study.predictions.map((item:any,index:number)=><div className="mapping-detail" key={index}>
        <h4>{item.target_label||item.target_id} · {item.observable}</h4><p>{item.measurement}</p>
        <p>{t('干预和对照')} · {item.intervention} / {item.control}</p>
        <p>{t('主预测')} {t(directionLabels[item.expected])} · {t('竞争预测')} {t(directionLabels[item.competing])} · {t('反驳方向')} {t(directionLabels[item.falsifier])}</p>
        {item.anchor&&<blockquote>{item.anchor.quote}<small>{item.anchor.source_id} · {item.anchor.locator}</small></blockquote>}
        {item.anchor&&item.magnitude&&<small>{t('来源报告的量级，迁移待核')} · {item.magnitude.low}–{item.magnitude.high} {item.magnitude.unit}</small>}
        {item.issues.length>0&&<ul>{item.issues.map((issue:string)=><li key={issue}>{t(issues[issue])}</li>)}</ul>}
      </div>)}
    </>}
    {error&&<Notice tone="warning">{error}</Notice>}
    {project&&candidate.transfer_sha256&&!details&&<button type="button" className="button secondary small" disabled={busy} onClick={()=>void load()}>
      <Icon name="flask" size={16}/>{t('打开预测方案')}</button>}
    {details?.history.length? <details className="utility-disclosure"><summary>{t('预测方案历史')}</summary>
      <ul>{details.history.map(item=><li key={item.sha256}>v{item.version} · {item.hypothesis} · {item.minimum_experiment}</li>)}</ul>
    </details>:null}
    {details?.editable&&onChange&&<StudyEditor key={details.history[0]?.sha256||details.mapping_sha256} data={details} candidate={candidate}
      materials={materials||[]} busy={busy} save={load}/>}
  </section>
}

function StudyEditor({data,candidate,materials,busy,save}:{data:StudyData;candidate:Candidate;materials:Source[];busy:boolean;save:(value:unknown)=>void}) {
  const directions=Object.entries(directionLabels).map(([key,label])=><option key={key} value={key}>{t(label)}</option>)
  const saved=data.study?.plan
  const initial=saved?.predictions||data.study?.predictions?.filter((row:any)=>row.anchor)||[]
  const [draft,setDraft]=useState<ResearchDraft>({hypothesis:saved?.hypothesis||candidate.proposal.hypothesis,
    competing_hypothesis:saved?.competing_hypothesis||candidate.challenge?.alternative||'',minimum_experiment:saved?.minimum_experiment||'',
    resources:saved?.resources||candidate.proposal.experiment.resources,purpose:saved?.purpose||'new_exploration',effort:saved?.effort||null,
    joint_design:saved?.joint_design||null,
    trial_specification:saved?.trial_specification||null,
    prior_contrasts:saved?.prior_contrasts?.map((item:any)=>({prior_source_id:item.prior_source_id,relation:item.relation,
      increment:item.increment,prior_method:item.prior_method,research_difference:item.research_difference,remaining_question:item.remaining_question,
      prediction_index:item.prediction_index,version_note:item.version_note||'',evidence:{source_id:item.evidence.source_id,locator:item.evidence.locator,quote:item.evidence.quote,scope:'project_material'}}))||[],
    reconstruction_source_id:saved?.reconstruction_source_id||'',predictions:initial.length?initial.map((item:any)=>({
      ...Object.fromEntries(Object.keys(newPrediction()).filter(key=>key!=='anchor'&&key!=='source_scope').map(key=>[key,item[key]])),
      source_scope:item.source_scope||'discovery_source',anchor:{source_id:item.anchor.source_id,locator:item.anchor.locator,quote:item.anchor.quote}})):[newPrediction()]})
  const change=(index:number,next:Partial<Prediction>)=>setDraft({...draft,predictions:draft.predictions.map((item,i)=>index===i?{...item,...next}:item)})
  const components=data.joint_template?.components.map(item=>item.id)||[]
  return <details className="utility-disclosure"><summary>{t('编写与冻结预测方案')}</summary>
    <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();save({
      ...draft,expected_mapping_sha256:data.mapping_sha256,expected_version:data.history[0]?.version||0,
      reconstruction_source_id:draft.reconstruction_source_id||null,joint_component_ids:components,
      prior_contrasts:draft.purpose==='new_exploration'?draft.prior_contrasts:[]})}}>
      <label className="field"><span>{t('研究性质')}</span><select value={draft.purpose} onChange={event=>setDraft({...draft,purpose:event.target.value,reconstruction_source_id:''})}>
        <option value="new_exploration">{t('未知问题探索')}</option><option value="known_reconstruction">{t('已知案例重建')}</option></select></label>
      {draft.purpose==='known_reconstruction'&&<label className="field"><span>{t('重建所依据的公开工作')}</span><select value={draft.reconstruction_source_id} onChange={event=>setDraft({...draft,reconstruction_source_id:event.target.value})}>
        <option value="">{t('选择材料')}</option>{data.sources.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}</select></label>}
      {([['hypothesis','主假设'],['competing_hypothesis','竞争解释'],['minimum_experiment','最小区分实验'],['resources','验证资源']] as const).map(([key,label])=><label className="field" key={key}><span>{t(label)}</span><textarea rows={2} value={draft[key]} onChange={event=>setDraft({...draft,[key]:event.target.value})}/></label>)}
      <details className="utility-disclosure"><summary>{t('验证代价与停止线')}</summary>
        <label className="checkbox-label"><input type="checkbox" checked={!!draft.effort} onChange={event=>setDraft({...draft,effort:event.target.checked?
          {hours:null,compute:'',equipment:'',opportunity_cost:'',stop_rule:''}:null})}/><span>{t('登记验证代价')}</span></label>
        {draft.effort&&<div className="form-grid"><label className="field"><span>{t('预计小时')}</span><input type="number" min="0.01" step="any"
          value={draft.effort.hours??''} onChange={event=>setDraft({...draft,effort:{...draft.effort!,hours:event.target.value?Number(event.target.value):null}})}/></label>
          {([['compute','计算资源'],['equipment','设备资源'],['opportunity_cost','机会成本'],['stop_rule','停止线']] as const).map(([key,label])=><label className="field" key={key}><span>{t(label)}</span><input value={draft.effort?.[key]||''}
            onChange={event=>setDraft({...draft,effort:{...draft.effort!,[key]:event.target.value}})}/></label>)}
        </div>}
      </details>
      {draft.predictions.map((item,index)=>{
        const file=materials.find(source=>item.source_scope==='project_material'&&source.id===item.anchor.source_id)
        const publication=data.sources.find(source=>item.source_scope==='discovery_source'&&source.id===item.anchor.source_id)
        const anchorText=file?.pages.find(page=>page.locator===item.anchor.locator)?.text||publication?.abstract
        return <fieldset key={index}><legend>{t('预测 {0}',[index+1])}</legend>
          <div className="form-grid"><label className="field"><span>{t('目标角色')}</span><select value={item.target_id} onChange={event=>change(index,{target_id:event.target.value})}>
            <option value="">{t('选择角色')}</option>{data.targets.map(row=><option key={row.entity_id} value={row.entity_id}>{row.label}</option>)}</select></label>
            <label className="field"><span>{t('观测量')}</span><select value={item.observable} onChange={event=>change(index,{observable:event.target.value})}>
              <option value="">{t('选择观测量')}</option>{data.observables.map(label=><option key={label}>{label}</option>)}</select></label></div>
          {([['measurement','测量方法'],['intervention','干预条件'],['control','对照条件'],['rationale','预测依据']] as const).map(([key,label])=><label className="field" key={key}><span>{t(label)}</span><input value={item[key]} onChange={event=>change(index,{[key]:event.target.value})}/></label>)}
          <div className="form-grid">{([['expected','主预测'],['competing','竞争预测'],['falsifier','反驳方向']] as const).map(([key,label])=><label className="field" key={key}>
            <span>{t(label)}</span><select value={item[key]} onChange={event=>change(index,{[key]:event.target.value})}>{directions}</select></label>)}</div>
          <label className="field"><span>{t('来源材料')}</span><select value={item.anchor.source_id?`${item.source_scope}:${item.anchor.source_id}`:''} onChange={event=>{
            const [scope,id]=event.target.value.split(':');const source_scope=scope==='project_material'?'project_material':'discovery_source'
            change(index,{source_scope,anchor:{source_id:id||'',locator:id&&source_scope==='discovery_source'?'abstract':'',quote:''}})
          }}><option value="">{t('选择材料')}</option>{materials.map(file=><option key={file.id} value={'project_material:'+file.id}>{file.name}</option>)}
            {data.sources.map(source=><option key={source.id} value={'discovery_source:'+source.id}>{source.title}</option>)}</select></label>
          {file&&<label className="field"><span>{t('原文位置')}</span><select value={item.anchor.locator} onChange={event=>change(index,{anchor:{...item.anchor,locator:event.target.value,quote:''}})}>
            <option value="">{t('选择位置')}</option>{file.pages.map(page=><option key={page.locator}>{page.locator}</option>)}</select></label>}
          {anchorText&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{anchorText}</blockquote></details>}
          <label className="field"><span>{t('原文引文')}</span><textarea rows={2} value={item.anchor.quote} onChange={event=>change(index,{anchor:{...item.anchor,quote:event.target.value}})}/></label>
          <label className="checkbox-label"><input type="checkbox" checked={!!item.magnitude} onChange={event=>change(index,{magnitude:event.target.checked?{low:null,high:null,unit:''}:null})}/>
            <span>{t('记录来源中的数量级')}</span></label>
          {item.magnitude&&<div className="form-grid">
            {(['low','high'] as const).map((key,i)=><label className="field" key={key}><span>{t(i?'上限':'下限')}</span><input type="number" step="any" value={item.magnitude?.[key]??''}
              onChange={event=>change(index,{magnitude:{...item.magnitude!,[key]:event.target.value===''?null:Number(event.target.value)}})}/></label>)}
            <label className="field"><span>{t('单位')}</span><input value={item.magnitude.unit} onChange={event=>change(index,{magnitude:{...item.magnitude!,unit:event.target.value}})}/></label>
          </div>}
          <button type="button" className="button ghost small" disabled={draft.predictions.length===1||draft.joint_design?.prediction_index===index
            ||draft.trial_specification?.prediction_index===index||draft.prior_contrasts.some(row=>row.prediction_index===index)}
            onClick={()=>setDraft({...draft,predictions:draft.predictions.filter((_,i)=>i!==index),
              joint_design:draft.joint_design&&{...draft.joint_design,prediction_index:draft.joint_design.prediction_index-(draft.joint_design.prediction_index>index?1:0)},
              trial_specification:draft.trial_specification&&{...draft.trial_specification,
                prediction_index:draft.trial_specification.prediction_index-(draft.trial_specification.prediction_index>index?1:0)},
              prior_contrasts:draft.prior_contrasts.map(row=>row.prediction_index!==null&&row.prediction_index>index
                ?{...row,prediction_index:row.prediction_index-1}:row)})}>
            {t('移除')}</button>
        </fieldset>
      })}
      {draft.purpose==='new_exploration'&&<PriorContrastEditor rows={draft.prior_contrasts} publications={data.prior_publications||[]}
        materials={materials} predictions={draft.predictions} onChange={prior_contrasts=>setDraft({...draft,prior_contrasts})}/>}
      {data.joint_template&&<JointExperimentForm template={data.joint_template} draft={draft.joint_design}
        predictions={draft.predictions} onChange={joint_design=>setDraft({...draft,joint_design})}/>}
      <TrialSpecificationForm spec={draft.trial_specification} predictions={draft.predictions} joint={draft.joint_design}
        onChange={trial_specification=>setDraft({...draft,trial_specification})}/>
      <div className="run-actions"><button type="button" className="button secondary small" disabled={draft.predictions.length>=4} onClick={()=>setDraft({...draft,predictions:[...draft.predictions,newPrediction()]})}>{t('添加预测')}</button>
        <button className="button primary small" disabled={busy||draft.predictions.some(item=>!item.target_id||!item.observable||!item.anchor.quote.trim())}>{t('保存预测方案版本')}</button></div>
    </form>
  </details>
}

function TrialSpecificationForm({spec,predictions,joint,onChange}:{spec:TrialSpec|null;predictions:Prediction[];joint:JointDraft|null;
  onChange:(spec:TrialSpec|null)=>void}) {
  const numericFields=[
    ['minimum_effect','有意义的最小差异',0,'any'],
    ['minimum_samples','每组最低观测数',2,'1'],
    ['max_compute_hours','计算用时上限（小时）',0,'any'],
    ['max_equipment_hours','设备用时上限（小时）',0,'any'],
  ] as const
  return <fieldset>
    <legend>{t('定量试次规格')}</legend>
    <label className="checkbox-label"><input type="checkbox" checked={!!spec} onChange={e=>onChange(e.target.checked?{
      prediction_index:joint?.prediction_index??0,unit:'',minimum_effect:null,minimum_samples:null,max_compute_hours:null,max_equipment_hours:null,
    }:null)}/><span>{t('登记可复核的测量规则')}</span></label>
    {spec&&<>
      <p className="muted">{t('先冻结有意义的差异、测量单位、最低观测数和资源上限。试次按实验组均值与这一下限比较。')}</p>
      <label className="field"><span>{t('试次测量使用的预测')}</span><select value={spec.prediction_index}
        onChange={e=>onChange({...spec,prediction_index:Number(e.target.value)})}>
        {predictions.map((item,index)=><option key={index} value={index} disabled={!!joint&&joint.prediction_index!==index}>
          {t('预测 {0}',[index+1])} · {item.observable}</option>)}</select></label>
      <div className="form-grid">
        <label className="field"><span>{t('测量单位')}</span><input required value={spec.unit} maxLength={80}
          onChange={e=>onChange({...spec,unit:e.target.value})}/></label>
        {numericFields.map(([key,label,min,step])=><label className="field" key={key}><span>{t(label)}</span>
          <input type="number" required min={min} max={key==='minimum_samples'?512:undefined} step={step} value={spec[key]??''}
            onChange={e=>onChange({...spec,[key]:e.target.value===''?null:Number(e.target.value)})}/></label>)}
      </div>
    </>}
  </fieldset>
}
