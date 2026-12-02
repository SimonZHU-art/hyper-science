import {t} from '../locale'
import {useState} from 'react'
import {Badge,Icon,IconButton,Notice} from '../components'
import {fieldName} from '../discipline'
import {CaptureMechanismButton} from './MechanismLibrary'

const statusLabels:Record<string,string>={unexplored:'尚未评估迁移',ready_for_comparison:'映射闭合，供进一步比较',needs_more_evidence:'映射闭合，仍需补证',format_failed:'映射格式仍有缺口',semantic_mismatch:'角色类型冲突',mapping_incomplete:'对应角色不足',traceability_failed:'证据或结构仍有缺口',not_proposed:'本批未形成迁移草案'}
statusLabels.mechanism_changed='引用的机制卡已修订、撤回或失去访问权限'
statusLabels.source_excluded = '关联证据已排除'
statusLabels.previously_rejected = '相同条件下已否决'

export function NativeMechanisms({project,run,candidates,onSelect}:any){
  const[field,setField]=useState(''),[status,setStatus]=useState(''),[page,setPage]=useState(0)
  const r=run?.result||run?.progress
  if(!r)return null
  const modern=['source_first_v3_batched','source_first_v4_compiled'].includes(run.result?.discovery_version)||!!run.progress
  if(run.result&&!['source_first_v2','source_first_v3_batched','source_first_v4_compiled'].includes(r.discovery_version))return <Notice tone="warning">{t("此轮为旧版提案，未完成来源学科与原生对象检查。原记录保留，可发起新一轮发现。")}</Notice>
  const natives=r.native_mechanisms||[],references=r.reference_mechanisms||[]
  const fields=[...new Set<string>(natives.map((n:any)=>String(n.qualification.source_field.id)))]
  const filtered=natives.filter((n:any)=>(!field||n.qualification.source_field.id===field)&&(!status||(n.exploration_status||'unexplored')===status))
  const last=Math.max(0,Math.ceil(filtered.length/8)-1),current=Math.min(page,last)
  const visible=filtered.slice(current*8,(current+1)*8)
  function changePage(next: number) {
    setPage(next)
    const heading = document.getElementById('mechanisms-title')
    heading?.focus({preventScroll: true})
    heading?.scrollIntoView({block: 'start'})
  }
  const evidenceStatus = (status: string) => status === 'ready_for_comparison' ? 'teal'
    : ['needs_more_evidence','format_failed','traceability_failed','semantic_mismatch','mapping_incomplete',
        'source_excluded','previously_rejected'].includes(status) ? 'amber' : 'neutral'
  return <section className="native-section" aria-labelledby="mechanisms-title">
    <div className="pool-toolbar">
      <div><h2 id="mechanisms-title" tabIndex={-1}>{t("来源机制")}</h2><p>{natives.length}{t("条机制 ·")}{fields.length}{t("个来源学科")}</p></div>
      <div className="pool-filters">
        <label className="pool-filter"><Icon name="filter" size={16}/>
          <select aria-label={t("筛选来源学科")} value={field} onChange={event => {setField(event.target.value); setPage(0)}}>
            <option value="">{t("全部学科")}</option>
            {fields.map(id => <option key={id} value={id}>{fieldName(natives.find((n: any) => n.qualification.source_field.id === id).qualification.source_field)}</option>)}
          </select>
        </label>
        {modern && <select aria-label={t("筛选机制评估状态")} value={status} onChange={event => {setStatus(event.target.value); setPage(0)}}>
          <option value="">{t("全部状态")}</option>
          {Object.entries(statusLabels).map(([id,label]) => <option key={id} value={id}>{t(label)}</option>)}
        </select>}
      </div>
    </div>
    <div className="native-grid">{visible.map((native: any) => {
      const qualification = native.qualification
      const candidate = candidates?.find((item: any) => item.discovery_id === run.id && item.native_mechanism?.native_id === native.native_id)
      const source = r.sources?.find((item: any) => item.id === native.source_id)
      const state = native.exploration_status || 'unexplored'
      return <article className="native-card" key={native.native_id}>
        <div className="native-card-meta"><Badge tone="blue">{fieldName(qualification.source_field)}</Badge>
          {modern && <Badge tone={evidenceStatus(state)}>{t(statusLabels[state] || "状态待核")}</Badge>}
        </div>
        <h3>{native.title}</h3>
        <p className="native-excerpt">{native.original_problem}</p>
        <details className="utility-disclosure native-details">
          <summary><Icon name="book" size={16}/>{t("机制与来源")}<Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
          <div className="disclosure-content">
            <p>{native.mechanism}</p>
            <small>{t("来源术语 ·")}{native.source_object}</small>
            {source && <a className="native-source-link" href={source.url} target="_blank" rel="noreferrer">{source.title}<Icon name="external" size={13}/></a>}
            <div className="transfer-direction"><strong>{fieldName(qualification.source_field)}</strong><Icon name="arrow" size={16}/><strong>{fieldName(qualification.target_field)}</strong></div>
            <p>{qualification.reason}</p>
            {!!native.conditions?.length&&<><strong>{t('来源机制的适用条件待核')}</strong>
              <ul>{native.conditions.map((condition:string,index:number)=><li key={index}>{condition}</li>)}</ul></>}
            {!!native.failures?.length&&<><strong>{t('来源机制的失效条件待核')}</strong>
              <ul>{native.failures.map((condition:string,index:number)=><li key={index}>{condition}</li>)}</ul></>}
            {native.exploration_reason && <p>{native.exploration_reason}</p>}
            {run.result && native.qualification.accepted &&
              <CaptureMechanismButton project={project} run={run.id} id={native.native_id}/>}
          </div>
        </details>
        <div className="native-card-footer">
          {candidate ? <button className="text-button" onClick={() => onSelect(candidate.id)}><Icon name="fork" size={16}/>{t("查看迁移映射")}<Icon name="arrow" size={15}/></button>
             : candidates && <span><Icon name="clock" size={15}/>{t("暂无可查看的映射")}</span>}
          {source && <a className="icon-button" href={source.url} target="_blank" rel="noreferrer" title={t("打开原始文献")}
            aria-label={t("打开原始文献：{0}", [source.title])}><Icon name="external" size={17}/></a>}
        </div>
      </article>
    })}</div>
    {!!filtered.length && <div className="pool-pagination">
      <span>{t("显示")}{current * 8 + 1}–{Math.min((current + 1) * 8, filtered.length)} / {filtered.length}{t("条")}</span>
      {last > 0 && <div><IconButton icon="previous" label={t("上一页机制")} disabled={current === 0} onClick={() => changePage(current - 1)}/>
        <span>{t("第")}{current + 1} / {last + 1}{t("页")}</span>
        <IconButton icon="next" label={t("下一页机制")} disabled={current === last} onClick={() => changePage(current + 1)}/></div>}
    </div>}
    {!natives.length && <Notice>{t("本轮尚无可作为跨学科来源的原生机制。")}</Notice>}
    {!!natives.length && !filtered.length && <Notice>{t("当前筛选下没有机制。")}</Notice>}
    {!!references.length && <details className="panel utility-disclosure reference-list">
      <summary><Icon name="layers" size={17}/>{t("同领域、相邻方法与待核参照")}<span>{references.length}{t("条")}</span><Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
      <div className="disclosure-content">{references.map((native: any) => <div className="mapping-detail" key={native.native_id}>
        <h4>{native.title}</h4><p>{native.original_problem}</p><small>{native.qualification.reason}</small>
      </div>)}</div>
    </details>}
  </section>
}
