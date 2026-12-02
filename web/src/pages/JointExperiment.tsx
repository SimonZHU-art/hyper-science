import {Badge,Notice} from '../components'
import {t} from '../locale'

type Contrast={expected:string;competing:string;falsifier:string}
type Arm={id:string;kind:'baseline'|'combination'|'single'|'omit';component?:string;enabled:string[];
  protocol?:string;contrast?:Contrast|null}
type Interface={id:string;source_label:string;target_label:string;relationship:string;comparators:string[];
  comparator?:string;failure_condition?:string}
export type JointTemplate={components:{id:string;title:string;version:number}[];arms:Arm[];interfaces:Interface[]}
export type JointDraft={prediction_index:number;shared_conditions:string;protocols:Record<string,string>;
  contrasts:Record<string,Contrast>;interface_checks:Record<string,{comparator:string;failure_condition:string}>}
type JointPlan=JointTemplate&{state:string;issues:string[];shared_conditions?:string;
  measurement?:{observable:string;measurement:string}}
const directions:Record<string,string>={higher:'上升',lower:'下降',unchanged:'无变化'}
const checkFields={expected:'主预测',competing:'竞争预测',falsifier:'反驳方向'} as const
const reviewIssues:Record<string,string>={
  joint_design_missing:'为机制组合保存共同验证方案后，再判断它是否可比较。',
  joint_indistinguishable_protocols:'各实验组需要明确且不同的操作。',
  joint_no_component_contrast:'至少一个组件对照需要区分主假设和竞争解释。',
  joint_invalid_falsifier:'组件对照的反驳方向须与主预测不同。',
  joint_conditions_missing:'补充共同保持的实验条件和接口反驳依据。',
}

function armName(arm:Arm,template:JointTemplate) {
  const index=template.components.findIndex(item=>item.id===arm.component)
  const title=template.components[index]?.title||''
  const name=template.components.filter(item=>item.title===title).length>1?t('组件 {0} · {1}',[index+1,title]):title
  if(arm.kind==='single')return t('仅启用 {0}',[name])
  if(arm.kind==='omit')return t('移除 {0}',[name])
  return t(arm.kind==='baseline'?'基线组（全部停用）':'完整组合组')
}

const emptyContrast={expected:'',competing:'',falsifier:''}
const emptyCheck={comparator:'',failure_condition:''}

export function JointExperimentForm({template,draft,predictions,onChange}:{template:JointTemplate;draft:JointDraft|null;
  predictions:{observable:string;intervention:string;control:string}[];onChange:(draft:JointDraft|null)=>void}) {
  const selected=predictions[draft?.prediction_index??0]
  return <fieldset>
    <legend>{t('组合的共同验证')}</legend>
    <label className="checkbox-label"><input type="checkbox" checked={!!draft} onChange={e=>onChange(e.target.checked?
      {prediction_index:0,shared_conditions:'',protocols:{},contrasts:{},interface_checks:{}}:null)}/>
      <span>{t('编写组合对照方案')}</span></label>
    {draft&&<>
      <label className="field"><span>{t('共同验证使用的主预测')}</span><select value={draft.prediction_index}
        onChange={e=>onChange({...draft,prediction_index:Number(e.target.value)})}>
        {predictions.map((item,index)=><option key={index} value={index}>{t('预测 {0}',[index+1])} · {item.observable}</option>)}</select>
      </label>
      <p className="muted">{t('完整组合与主预测的干预对应，基线与主预测的对照对应。其余各组使用同一观测量和测量方法。')}</p>
      <p>{armName(template.arms[1],template)} · {selected?.intervention}</p>
      <p>{armName(template.arms[0],template)} · {selected?.control}</p>
      <label className="field"><span>{t('各组保持相同的实验条件')}</span>
        <textarea rows={2} required maxLength={1200} value={draft.shared_conditions}
          onChange={e=>onChange({...draft,shared_conditions:e.target.value})}/></label>
      <div className="form-grid">{template.arms.filter(arm=>arm.kind==='single'||arm.kind==='omit').map(arm=>{
        const contrast=draft.contrasts[arm.id]||emptyContrast
        return <fieldset key={arm.id}><legend>{armName(arm,template)}</legend>
          <label className="field"><span>{t('该组的操作步骤')}</span><textarea rows={2} required maxLength={800} value={draft.protocols[arm.id]||''}
            onChange={e=>onChange({...draft,protocols:{...draft.protocols,[arm.id]:e.target.value}})}/></label>
          <small>{t('比较完整组合与本组时的预期')}</small>
          <div className="form-grid">{Object.entries(checkFields).map(([key,label])=><label className="field" key={key}>
            <span>{t(label)}</span><select required value={contrast[key as keyof Contrast]} onChange={e=>onChange({...draft,
              contrasts:{...draft.contrasts,[arm.id]:{...contrast,[key]:e.target.value}}})}>
              <option value="">{t('选择预测方向')}</option>
              {Object.entries(directions).map(([value,text])=><option key={value} value={value}>{t(text)}</option>)}</select></label>)}</div>
        </fieldset>
      })}</div>
      {template.interfaces.map(item=>{
        const check=draft.interface_checks[item.id]||emptyCheck
        const update=(change:Partial<typeof check>)=>onChange({...draft,interface_checks:{...draft.interface_checks,[item.id]:{...check,...change}}})
        return <fieldset key={item.id}><legend>{item.source_label} → {item.target_label}</legend>
          <p className="muted">{item.relationship}</p>
          <label className="field"><span>{t('检验这个接口的对照组')}</span><select required value={check.comparator} onChange={e=>update({comparator:e.target.value})}>
            <option value="">{t('选择对照组')}</option>{template.arms.filter(arm=>item.comparators.includes(arm.id))
              .map(arm=><option key={arm.id} value={arm.id}>{armName(arm,template)}</option>)}</select></label>
          <label className="field"><span>{t('什么观测结果会推翻这个接口解释')}</span><textarea rows={2} required maxLength={800}
            value={check.failure_condition} onChange={e=>update({failure_condition:e.target.value})}/></label>
        </fieldset>
      })}
    </>}
  </fieldset>
}

export function JointExperimentSummary({plan}:{plan:JointPlan}) {
  return <details className="utility-disclosure">
    <summary>{t('组合的共同验证')} · {plan.arms.length}{t('组')}</summary>
    {plan.issues.map(issue=><Notice key={issue} tone="warning">{t(reviewIssues[issue]||issue)}</Notice>)}
    {plan.measurement&&<p><strong>{plan.measurement.observable}</strong> · {plan.measurement.measurement}</p>}
    {plan.shared_conditions&&<p>{t('各组保持相同的实验条件')} · {plan.shared_conditions}</p>}
    {plan.measurement&&<p className="muted">{t('每行预测比较完整组合组与该行对照组。')}</p>}
    <div className="prior-table-wrap">
      <table className="prior-table"><thead><tr><th>{t('实验组')}</th><th>{t('操作步骤')}</th>
        {Object.values(checkFields).map(label=><th key={label}>{t(label)}</th>)}
      </tr></thead><tbody>
        {plan.arms.map(arm=><tr key={arm.id}><th scope="row">{armName(arm,plan)}</th><td>{arm.protocol||'—'}</td>
          {Object.keys(checkFields).map(key=><td key={key}>{arm.contrast?t(directions[arm.contrast[key as keyof Contrast]]):'—'}</td>)}
        </tr>)}
      </tbody></table>
    </div>
    {plan.interfaces.filter(item=>item.comparator).map(item=>{
      const arm=plan.arms.find(group=>group.id===item.comparator)
      return <div className="mapping-detail" key={item.id}><strong>{item.source_label} → {item.target_label}</strong>
        {arm&&<> · <Badge>{armName(arm,plan)}</Badge></>}<p>{item.failure_condition}</p></div>
    })}
  </details>
}
