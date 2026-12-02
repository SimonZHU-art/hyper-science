import {post} from '../api'
import {Badge,Icon} from '../components'
import {t} from '../locale'
import type {Source} from '../types'
import {retryMessage} from '../shared'

const savedMetadata:Record<string,string>={
  access_restricted:'全文受访问限制，已保存书目元数据。',
  not_indexed:'Europe PMC 未找到匹配全文，已保存书目元数据。',
  body_missing:'公开记录缺少可提取正文，已保存书目元数据。',
  identity_mismatch:'公开正文的 DOI 与书目记录不一致，已保存书目元数据。',
  license_unverified:'未核实正文的开放许可，已保存书目元数据。',
  unsupported_document:'公开文档格式或大小超出解析范围，已保存书目元数据。',
  provider_unavailable:'全文服务暂不可用，已保存书目元数据。',
  rate_limited:'全文服务限流，已保存书目元数据。可稍后重试。',
}

type Props={project:string;busy:boolean;onAction:(label:string,fn:()=>Promise<void>)=>Promise<void>;
  onStored:(source:Source|null,message:string)=>Promise<void>}
export function OpenFulltextButton({project,doi,busy,onAction,onStored}:Props&{doi:string}) {
  return <button type="button" className="button secondary small" disabled={busy} onClick={()=>void onAction(
    t('正在核对 DOI 和开放全文许可…'),async()=>{
      const result=await post(`/projects/${project}/references/fulltext`,{doi})
      let message=t(savedMetadata[result.status]||savedMetadata.provider_unavailable)
      if(result.status==='fulltext_parsed')message=t('开放正文已保存并按段落定位。')
      else if(result.fallback==='saved_source')message=t(result.status==='rate_limited'
        ?'公开文献服务限流，正在查看此前保存的材料。':'公开文献服务暂不可用，正在查看此前保存的材料。')
      else if(!result.source)message=t(result.status==='rate_limited'
        ?'公开文献服务限流，此 DOI 暂无本机材料。':result.status==='access_restricted'
          ?'文献服务限制访问，此 DOI 暂无本机材料。':'公开文献服务暂不可用，此 DOI 暂无本机材料。')
      await onStored(result.source,[message,retryMessage(result.retry_at)].filter(Boolean).join(' '))
    })}><Icon name="download" size={15}/>{t('尝试获取开放全文')}</button>
}

export type Paper={doi:string;url:string;title:string;authors:string;year:number|null;versions?:Paper[]}

function PaperDetails({paper,project,busy,onAction,onStored}:Props&{paper:Paper}) {
  return <>
    <span className="eyebrow">{paper.year||t('年份未知')} · CROSSREF</span>
    <h4>{paper.title}</h4><p>{paper.authors}</p><small>{paper.doi}</small>
    <div className="run-actions">
      <a className="text-button" href={paper.url} target="_blank" rel="noreferrer">{t('查看来源')}<Icon name="external" size={13}/></a>
      <button type="button" className="button secondary small" disabled={busy} onClick={()=>void onAction(
        t('正在保存核实的书目元数据…'),async()=>{
          const source=await post(`/projects/${project}/references`,{doi:paper.doi})
          await onStored(source,source.reference_receipt
            ?[t('正在查看此前保存的书目条目。'),retryMessage(source.reference_receipt.retry_at)].filter(Boolean).join(' ')
            :t('已保存书目元数据。未获取或解析论文全文。'))
        })}>{t('保存书目条目')}</button>
      <OpenFulltextButton project={project} doi={paper.doi} busy={busy} onAction={onAction} onStored={onStored}/>
    </div>
  </>
}

export function PaperResult({paper,...actions}:Props&{paper:Paper}) {
  return <div className="paper-hit">
    <PaperDetails paper={paper} {...actions}/>
    {!!paper.versions?.length&&<details className="utility-disclosure">
      <summary>{t('同一工作的其他书目版本')} · {paper.versions.length}</summary>
      {paper.versions.map(version=><div key={version.doi} className="mapping-detail"><PaperDetails paper={version} {...actions}/></div>)}
    </details>}
  </div>
}

export function FulltextProvenance({source}:{source:Source}) {
  if(source.metadata.retrieval_scope!=='fulltext_parsed')return null
  const licenses:string[]=source.metadata.license_links||[]
  return <div className="run-actions">
    <Badge tone="blue">{t('开放正文已解析')}</Badge><span>Europe PMC · {source.metadata.pmcid}</span>
    {licenses.map(url=><a key={url} className="text-button" href={url} target="_blank" rel="noreferrer">
      {t('正文使用许可')}<Icon name="external" size={13}/></a>)}
  </div>
}
