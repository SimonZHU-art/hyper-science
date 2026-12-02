import {Badge,Icon} from '../components'
import {conditionLabels} from '../applicability'
import {t} from '../locale'
import type {ApplicabilityCondition} from '../types'

type Check = {key:string; status:'met'|'not_met'|'unknown'; required:ApplicabilityCondition['value']; available:ApplicabilityCondition['value'];
  evidence?:{source_id:string;quotes:string[]};target_reason?:string}
type RecordRow = {id:string; title:string; rank?:number; dispatch_rank?:number; status:string; scope?:string; card?:{version:number};
  lanes?:string[]; exact_typed_graph?:boolean; verification_effort:string; requirements:Check[]}
type RecallBatch = {round?:number; target_graph?:string; vector:{status:string; model?:string}; records:RecordRow[]}
type PublicFilter = {id:string;title:string;source_id:string;status:string;requirements:Check[];representative_source_id?:string}
type Recall = {library?:RecallBatch|null; mapping_batches:RecallBatch[];public_filters?:Record<string,PublicFilter>;
  deduplicated_sources?:Record<string,{title:string;same_abstract_as:string}>}
type Link = {id:string;title:string;url?:string}

const statuses:Record<string,string> = {
  reused:'已进入机制池', blocked_precondition:'必要前提冲突', duplicate_origin:'同源机制已优先处理',
  outside_reuse_budget:'本轮复用名额已满', source_budget_reached:'达到文献记录上限',
  source_or_domain_not_eligible:'资料或领域暂不满足迁移要求',
  duplicate_public_mechanism:'同一工作的重复机制',
  outside_native_budget:'已达本轮机制池上限',
}
const scopes:Record<string,string> = {local_only:'只在本机参考', revision_local_only:'修订内容仅在本机参考',
  revision_outside_discovery_contract:'修订内容需调整后才能进入自动映射', public_basis_missing:'原始公开来源待补'}
const lanes:Record<string,string> = {lexical:'关键词', structure:'结构角色与关系', semantic:'语义向量'}
const values = {unknown:'待明确', present:'具备', absent:'不具备'} as const
const efforts:Record<string,string> = {standard:'常规资源可验证', specialized:'需要专用资源'}

function Conditions({checks}:{checks:Check[]}) {
  if(!checks.length)return null
  return <ul>{checks.map(check=><li key={check.key+(check.evidence?.source_id||'')}>
    {t(conditionLabels[check.key]||check.key)} · {t('要求 {0}，当前 {1}',[t(values[check.required]),t(values[check.available])])}
    {check.evidence&&<><small>{t('明确前提的原文')} · {check.evidence.source_id}</small>
      {check.evidence.quotes.map(quote=><blockquote key={quote}>{quote}</blockquote>)}</>}
    {check.target_reason&&<small>{t('已登记的课题条件')} · {check.target_reason}</small>}
  </li>)}</ul>
}

export function RecallReport({recall,sources=[]}:{recall:Recall;sources?:Link[]}) {
  const groups=[...(recall.library?[recall.library]:[]),...recall.mapping_batches]
  const filters=Object.values(recall.public_filters||{})
  const versions=Object.entries(recall.deduplicated_sources||{})
  if (!groups.length&&!filters.length&&!versions.length) return null
  const blocked=[...(recall.library?.records||[]),...filters].filter(row=>row.status==='blocked_precondition').length
  function sourceLink(id:string) {
    const item=sources.find(source=>source.id===id)
    return item?.url?<a href={item.url} target="_blank" rel="noreferrer">[{id}] {item.title}</a>:id
  }
  return <details className="utility-disclosure">
    <summary><Icon name="network" size={18}/>{t('机制召回与筛查')}{blocked>0&&<span>{t('{0} 条前提冲突',[blocked])}</span>}
      <Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
    <div className="disclosure-content">
    {(filters.length>0||versions.length>0)&&<details className="utility-disclosure">
      <summary>{t('公开来源筛查记录')} <span>{filters.length+versions.length}{t('条')}</span></summary>
      <ul className="recall-records">
        {filters.map(row=><li key={row.id}><strong>{row.title}</strong> <Badge tone={row.status==='blocked_precondition'?'amber':'blue'}>{t(statuses[row.status]||row.status)}</Badge>
          <small>{sourceLink(row.source_id)}</small>{row.representative_source_id&&<small>{t('已保留的来源')} · {sourceLink(row.representative_source_id)}</small>}
          <Conditions checks={row.requirements}/>
        </li>)}
        {versions.map(([id,row])=><li key={id}><strong>{row.title}</strong> <Badge>{t('同一工作且摘要相同')}</Badge>
          <small>{sourceLink(id)} · {t('已保留的来源')} · {sourceLink(row.same_abstract_as)}</small></li>)}
      </ul>
    </details>}
    {groups.map((batch,index)=><details className="utility-disclosure" key={index} open={index===0||undefined}>
      <summary>{batch.round?t('第 {0} 批映射排序',[batch.round]):t('已核验机制卡')}<span>{batch.records.length}{t('条')}</span></summary>
      <p className="muted">{batch.vector.status==='completed'?t('本机语义模型 {0}',[batch.vector.model||'']):t('本批语义向量不可用，关键词和结构检索仍可继续。')}</p>
      {batch.target_graph==='researcher_reviewed'&&<p className="muted">{t('本批按研究者确认的角色与关系比较结构。')}</p>}
      <ul className="recall-records">{[...batch.records].sort((a,b)=>(a.dispatch_rank??a.rank??0)-(b.dispatch_rank??b.rank??0)).map(row=><li key={row.id}>
        <strong>{row.dispatch_rank||row.rank?`${row.dispatch_rank||row.rank}. `:''}{row.title}</strong>{row.card&&<small> · v{row.card.version}</small>}
        {!!statuses[row.status]&&<Badge tone={row.status==='blocked_precondition'?'amber':'blue'}>{t(statuses[row.status])}</Badge>}
        <div className="muted">{[...(row.lanes||[]).map(lane=>t(lanes[lane]||lane)),
          ...(row.exact_typed_graph?[t('角色与关系图同构')]:[]),...(efforts[row.verification_effort]?[t(efforts[row.verification_effort])]:[]),
          ...(row.scope&&scopes[row.scope]?[t(scopes[row.scope])]:[])].join(' · ')}</div>
        <Conditions checks={row.requirements}/>
      </li>)}</ul>
    </details>)}</div>
  </details>
}
