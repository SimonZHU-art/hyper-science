import {useState} from 'react'
import {request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import {stateLabel} from '../shared'

const axes={structure:'结构对应',increment:'增量',testability:'可验证性',cost:'代价适配'} as const
type Axis=keyof typeof axes
const keys=Object.keys(axes) as Axis[]
const gates:Record<string,string>={blocked:'门槛未满足',needs_evidence:'待补证',needs_review:'待专业评议',manual_authorized:'已授权人工验证'}
const checks:Record<string,string>={met:'满足',not_met:'不满足',unknown:'待核'}
const basis:Record<string,string>={mapped_roles_and_edges:'角色和关系已列',mapping_only:'仅有角色映射',anchored_difference:'有定位的拟议差异',
  reviewed_structural_correspondence:'关键映射已获独立领域评议',
  decisive_pilot:'试次能区分预测',measured_trial_resources:'已有试次资源记录',
  repeated_resource_limits_under_pressure:'多批次含压力试次，资源在限额内',
  tested_anchored_increment:'试次支持已有工作对照中的差异',
  signed_independent_repetition:'独立操作者签署了可重复的结果',
  signed_support_in_new_target_context:'独立目标条件下重复支持',
  independent_increment_and_boundary_trial:'独立重复和反例支持适用范围',
  proposed_difference:'初步增量说明',observable_contrast_and_resources:'有区分预测、观测路径和资源',experiment_outline:'实验提纲',
  declared_resources_and_stop_rule:'已登记资源与停止线',resource_category:'仅列资源类别',missing:'暂无评分依据'}
const suggestions:Record<string,string>={adopt:'选择探索',park:'暂存',reject:'否决',needs_evidence:'补证'}
type Weight={version:number;weights:Record<Axis,number>;reason:string}
type Assessment={gate:string;advice:string;rules:Record<string,string>;weight_version:number;weighted_score:number|null;weighted_coverage:number;
  negative_match?:{reason:string};linked_negative_repeat?:{reason:string};anchors:Record<Axis,{level:number|null;basis:string;trial_ids?:string[]}>}
type Comparison={ranking:Weight;history:Weight[];items:{id:string;title:string;decision:string;assessment:Assessment}[];rubric_anchors:Record<Axis,string[]>}

export function DecisionBoard({project,round,editable,onSelect}:{project:string;round?:string;editable:boolean;onSelect:(id:string)=>void}) {
  const path=`/projects/${project}/comparison`
  const url=round?`${path}?discovery_id=${encodeURIComponent(round)}`:path
  const [data,setData]=useState<Comparison>()
  const [weights,setWeights]=useState<Weight['weights']>()
  const [reason,setReason]=useState('')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  async function load(save=false) {
    setBusy(true);setError('')
    try {
      if(save&&data&&weights)await request(path+'/weights',{method:'PUT',body:JSON.stringify({...weights,expected_version:data.ranking.version,reason})})
      const next=await request<Comparison>(url);setData(next);setWeights(next.ranking.weights);setReason('')
    } catch(failure) {setError(failure instanceof Error?failure.message:t('无法读取候选比较'))}
    finally {setBusy(false)}
  }
  return <details className="panel comparison-board" onToggle={event=>{if(event.currentTarget.open&&!data&&!busy)void load()}}>
    <summary><Icon name="layers" size={18}/>{t('候选比较与排序')}</summary>
    {error&&<Notice tone="warning">{error}</Notice>}
    {data&&weights&&<>
      <p className="muted">{t('先看门槛，再比较同组候选的分项。缺少依据的分项保留为空。')}</p>
      <div className="prior-table-wrap"><table className="prior-table"><thead><tr><th>{t('候选')}</th><th>{t('研究门槛')}</th>
        {keys.map(key=><th key={key}>{t(axes[key])}</th>)}<th>{t('组内加权分')}</th></tr></thead><tbody>
        {data.items.map(row=><tr key={row.id}><td><button type="button" className="text-button" onClick={()=>onSelect(row.id)}>{row.title}</button>
          <small>{t('建议')} · {t(suggestions[row.assessment.advice])}</small></td>
          <td><Badge tone={['needs_review','manual_authorized'].includes(row.assessment.gate)?'blue':'amber'}>{t(gates[row.assessment.gate])}</Badge>
            {row.assessment.negative_match&&<small>{t('同一条件下已有负例')} · {row.assessment.negative_match.reason}</small>}
            {row.assessment.linked_negative_repeat&&<small>{t('关联文献有同范围的负例待复核')}</small>}
            <details><summary>{t('查看逐项门槛')}</summary><ul>{Object.entries(row.assessment.rules).map(([code,value])=><li key={code}>{code} · {t(checks[value])}</li>)}</ul></details></td>
          {keys.map(key=>{
            const item=row.assessment.anchors[key]
            return <td key={key}>{item.level??'—'}<small>{t(basis[item.basis])}</small>
              {!!item.trial_ids?.length&&<small title={item.trial_ids.join(', ')}>{t('关联 {0} 个试次',[item.trial_ids.length])}</small>}
            </td>
          })}
          <td>{row.assessment.weighted_score??'—'}<small>{t('权重覆盖 {0}',[row.assessment.weighted_coverage])}</small></td>
        </tr>)}
      </tbody></table></div>
      <details className="utility-disclosure"><summary>{t('排序权重')} · v{data.ranking.version}</summary>
        <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();void load(true)}}>
          <div className="form-grid">{keys.map(key=><label className="field" key={key}><span>{t(axes[key])}</span><input type="number" min={0} max={10} step={1}
            disabled={!editable} value={weights[key]} onChange={event=>setWeights({...weights,[key]:Number(event.target.value)})}/></label>)}</div>
          {editable&&<><label className="field"><span>{t('调整理由')}</span><input value={reason} onChange={event=>setReason(event.target.value)}/></label>
            <button className="button secondary small" disabled={busy||reason.trim().length<2}>{t('保存排序权重')}</button></>}
        </form>
        <ul>{data.history.map(version=><li key={version.version}>v{version.version} · {keys.map(key=>`${t(axes[key])} ${version.weights[key]}`).join(' · ')}{version.reason&&<small> · {version.reason}</small>}</li>)}</ul>
      </details>
      <details className="utility-disclosure"><summary>{t('查看四级评分依据')}</summary>
        {keys.map(key=><div className="mapping-detail" key={key}><strong>{t(axes[key])}</strong><ol>{data.rubric_anchors[key].map(anchor=><li key={anchor}>{t(anchor)}</li>)}</ol></div>)}
      </details>
      <button type="button" className="button ghost small" disabled={busy} onClick={()=>void load()}>{t('刷新比较')}</button>
    </>}
  </details>
}

export function DecisionReceipt({project,candidate}:{project:string;candidate:string}) {
  const [receipt,setReceipt]=useState<any>()
  const [error,setError]=useState('')
  return <details className="utility-disclosure" onToggle={event=>{
    if(event.currentTarget.open)void request(`/projects/${project}/candidates/${candidate}/decision`).then(setReceipt,e=>setError(e.message))
  }}><summary>{t('研究决定回执')}</summary>
    {error&&<Notice tone="warning">{error}</Notice>}
    {receipt?<div className="disclosure-content"><p>{t(stateLabel[receipt.action]||receipt.action)} · {receipt.reason}</p>
      {receipt.assessment&&<p>{t('排序权重')} v{receipt.assessment.weight_version} · {t(gates[receipt.assessment.gate])}</p>}
      {receipt.disagrees&&<Badge>{t('研究者选择与系统建议不同')}</Badge>}
      {receipt.revisit_when&&<p>{t('重看条件')} · {receipt.revisit_when}</p>}
    </div>:receipt===null?<p className="muted">{t('尚无研究决定')}</p>:null}
  </details>
}
