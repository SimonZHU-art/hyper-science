import {useState} from 'react'
import {request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {Brief,Frame} from '../types'
import {frameDirections,frameRoleLabels} from '../shared'
import {BoundaryConditions} from './BoundaryConditions'

type SavedFrame=Frame&{id:string;version:number;brief_id:string|null}
type SavedBrief=Brief&{id:string;version:number}
type History={original_brief:SavedBrief|null;briefs:SavedBrief[];frames:SavedFrame[]}

function VersionSummary({version,brief}:{version:SavedFrame;brief?:SavedBrief}) {
  const terms=new Map(version.review_items?.map(item=>[item.id,item.target_term]))
  const fields=[
    ['研究对象',version.entities||[]],
    ['关系',version.relations||[]],
    ['观测量',version.observables||[]],
    ['变量',version.variables.map(item=>`${item.name} (${item.unit})`)],
    ['假设、资源与边界',version.assumptions?[version.assumptions]:[]],
    ['未知项',version.unknowns||[]],
  ] as const
  return <article className="mapping-detail">
    <h3>{t('结构 v')}{version.version} <Badge>{t(version.confirmed?'已确认':'草案')}</Badge></h3>
    {brief&&<div><strong>{t('当时的研究问题')} · v{brief.version}</strong><p>{brief.question}</p></div>}
    {version.relationship&&<p>{version.relationship}</p>}
    {fields.filter(([,items])=>items.length>0).map(([label,items])=><div key={label}>
      <strong>{t(label)}</strong><ul>{items.map((item,index)=><li key={index}>{item}</li>)}</ul>
    </div>)}
    {version.review_items?.map(item=><div key={item.id}>
      <div className="transfer-check"><span>{item.label}{item.unit&&` · ${item.unit}`}
        {item.target_term&&<> · {item.target_term} ({t(frameRoleLabels[item.target_type||'unknown'])})</>}
        {!!item.target_aliases?.length&&<> · {t('同义术语')} {item.target_aliases.join('、')}</>}
        {item.target_relation&&<> · {terms.get(item.target_relation.from_item)} → {terms.get(item.target_relation.to_item)}
          {' · '}{t(frameDirections[item.target_relation.direction])}</>}
      </span>
      <small>{item.evidence?.locator||t({assumption:'待验证假设',unknown:'待明确',question:'来自原问题或课题定义',material:'有材料定位'}[item.basis])}</small></div>
      {item.question_quote&&<blockquote><small>{t('问句摘录')}</small><p>{item.question_quote}</p></blockquote>}
    </div>)}
  </article>
}

export function StructureHistory({project}:{project:string}) {
  const [history,setHistory]=useState<History>()
  const [versions,setVersions]=useState<string[]>([])
  const [busy,setBusy]=useState(false),[failure,setFailure]=useState('')
  async function load() {
    setBusy(true);setFailure('')
    try {
      const data=await request<History>(`/projects/${project}/frames`)
      setHistory(data);setVersions(data.frames.slice(0,2).map(item=>item.id))
    } catch(error) {setFailure(error instanceof Error?error.message:t('无法读取问题结构历史'))}
    finally {setBusy(false)}
  }
  return <details className="panel comparison-board" onToggle={event=>{
    if(event.currentTarget.open&&!history&&!busy)void load()
  }}>
    <summary><Icon name="clock" size={18}/>{t('问题结构版本对照')}</summary>
    {failure&&<Notice tone="warning">{failure}</Notice>}
    {history&&<>
      {history.original_brief&&<div className="mapping-detail"><strong>{t('最初提交的问题')}</strong><p>{history.original_brief.question}</p></div>}
      <div className="form-grid">{versions.map((id,index)=>{
        const frame=history.frames.find(item=>item.id===id)
        return <div key={index}><label className="field">
          <span>{t('对照版本 {0}',[index+1])}</span>
          <select value={id} onChange={event=>setVersions(versions.map((existing,slot)=>slot===index?event.target.value:existing))}>
            {history.frames.map(item=><option key={item.id} value={item.id} disabled={item.id===versions[1-index]}>
              {t('结构 v')}{item.version} · {t(item.confirmed?'已确认':'草案')}</option>)}
          </select></label>
      {frame&&<>
        <VersionSummary version={frame} brief={history.briefs.find(item=>item.id===frame.brief_id)}/>
        {frame.confirmed&&<BoundaryConditions key={frame.id} project={project} frame={frame} readOnly/>}
      </>}
        </div>
      })}</div>
    </>}
  </details>
}
