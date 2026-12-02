import {useEffect,useState} from 'react'
import {request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import {date,retryMessage} from '../shared'

export type RetrievalReceipt={
  seq:number;created:number;kind:string;status:string;query?:string;doi?:string;
  count?:number;local_count?:number;fallback?:string|null;reading_scope?:string;
  retry_at?:number;attempts?:{
    provider:string;operation:string;status:string;will_retry?:boolean;http_status?:number;retry_at?:number;
  }[];
}

const states:Record<string,string>={
  completed:'检索完成',fulltext_parsed:'开放正文已解析',rate_limited:'服务限流',
  provider_unavailable:'公开文献服务暂不可用',deferred:'等待限流解除',http_error:'服务返回错误',
  unavailable:'服务连接失败',invalid_response:'服务返回不可读记录',
  access_restricted:'访问受限',not_indexed:'未收录开放全文',body_missing:'缺少正文',
  identity_mismatch:'文献标识不匹配',license_unverified:'许可未核实',
  unsupported_document:'正文格式无法处理',doi_not_verified:'未核实 DOI',
}
const scopes:Record<string,string>={
  bibliographic_metadata_only:'书目元数据',fulltext_parsed:'已解析开放正文',
  local_materials:'课题本机材料',none:'无可用来源',
}
const operations:Record<string,string>={
  metadata_search:'书目检索',doi_verification:'核对 DOI',
  open_text_lookup:'查找开放正文',open_text_download:'下载开放正文',
}

export function ReferenceHistory({project,busy}:{project:string;busy:boolean}) {
  const[open,setOpen]=useState(false)
  const[records,setRecords]=useState<RetrievalReceipt[]>()
  const[error,setError]=useState('')
  const[reload,setReload]=useState(0)
  useEffect(()=>{
    if(!open||busy)return
    const controller=new AbortController()
    request<RetrievalReceipt[]>(`/projects/${project}/references/history`,{signal:controller.signal}).then(rows=>{
      if(!controller.signal.aborted){setRecords(rows);setError('')}
    },failure=>{
      if(!controller.signal.aborted)setError(failure.message)
    })
    return ()=>controller.abort()
  },[project,open,busy,reload])
  return <details className="utility-disclosure" onToggle={event=>setOpen(event.currentTarget.open)}>
    <summary><Icon name="clock" size={16}/>{t('公开文献检索记录')}</summary>
    <div className="disclosure-content">
      {error&&<Notice tone="warning">{error}{' '}
        <button className="text-button" type="button" onClick={()=>setReload(n=>n+1)}>{t('重试')}</button></Notice>}
      {!records&&!error&&<p role="status">{t('正在读取检索记录…')}</p>}
      {records?.length===0&&<p className="muted">{t('暂无公开文献检索记录。')}</p>}
      {records?.map(row=><div className="mapping-detail" key={row.seq}>
        <strong>{row.query||row.doi}</strong>
        <p><Badge>{t(states[row.status]||row.status)}</Badge> <small>{date(row.created)}</small></p>
        {row.reading_scope&&<p>{t('读取范围')} · {t(scopes[row.reading_scope]||row.reading_scope)}</p>}
        {row.kind==='evidence.reference_search'&&<p>{t('{0} 条公开结果 · {1} 条本机结果',[row.count??0,row.local_count??0])}</p>}
        {row.fallback==='saved_source'&&<p>{t('正在查看此前保存的材料。')}</p>}
        {!!row.attempts?.length&&<ul>{row.attempts.map((attempt,index)=><li key={index}>
          {attempt.provider} · {t(operations[attempt.operation]||attempt.operation)} · {t(states[attempt.status]||attempt.status)}
          {attempt.http_status&&<> · HTTP {attempt.http_status}</>}
          {attempt.will_retry&&<> · {t('已安排短等待重试')}</>}
        </li>)}</ul>}
        {retryMessage(row.retry_at)&&<small>{retryMessage(row.retry_at)}</small>}
      </div>)}
    </div>
  </details>
}
