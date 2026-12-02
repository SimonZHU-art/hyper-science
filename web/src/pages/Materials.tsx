import {t} from '../locale'
import {useEffect,useRef,useState} from 'react'
import type {Detail,Source} from '../types'
import {post} from '../api'
import {Badge,Icon,Notice} from '../components'
import {EvidenceReview} from './EvidenceReview'
import {MechanismLibrary} from './MechanismLibrary'
import {FulltextProvenance,OpenFulltextButton,PaperResult} from './OpenFulltext'
import type {Paper} from './OpenFulltext'
import {ReferenceHistory} from './ReferenceHistory'
import {retryMessage} from '../shared'
import {ScanReview} from './ScanReview'
import {PdfTableReview,StructuredEvidence} from './StructuredEvidence'

interface Props{detail:Detail;onClose:()=>void;onUpload:(f:File,r:string,onSaved:()=>void)=>void;onAction:(label:string,fn:()=>Promise<unknown>)=>Promise<void>;onRefresh:()=>Promise<unknown>;busy:boolean}
type SearchHit={source_id:string;source_name:string;locator:string;text:string;kind:string}
export function MaterialsDrawer({detail,onClose,onUpload,onAction,onRefresh,busy}:Props){
  const[tab,setTab]=useState('files'),[file,setFile]=useState<File|null>(null),[rights,setRights]=useState(''),[confirmed,setConfirmed]=useState(false)
  const[query,setQuery]=useState(''),[hits,setHits]=useState<SearchHit[]>([]),[papers,setPapers]=useState<Paper[]>([]),[scope,setScope]=useState(''),[source,setSource]=useState<Source|null>(null)
  const[located,setLocated]=useState(''),[sourceNotice,setSourceNotice]=useState('')
  const pid=detail.project.id
  const drawer=useRef<HTMLElement|null>(null)
  const preview=useRef<HTMLDivElement|null>(null)
  const fileInput=useRef<HTMLInputElement>(null)
  const closeRef=useRef(onClose)
  useEffect(()=>{closeRef.current=onClose},[onClose])
  useEffect(()=>{if(source?.id)preview.current?.scrollIntoView({block:'start'})},[source?.id,located])
  useEffect(()=>{
    const before=document.activeElement as HTMLElement|null,oldOverflow=document.body.style.overflow
    document.body.style.overflow='hidden';drawer.current?.querySelector<HTMLButtonElement>('.drawer-heading button')?.focus()
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();closeRef.current()}if(e.key==='Tab'){
      const nodes=Array.from(drawer.current?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),textarea:not(:disabled),select:not(:disabled),summary')||[]).filter(n=>n.getClientRects().length>0)
      const first=nodes[0],last=nodes.at(-1)
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}
      else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
    }}
    document.addEventListener('keydown',key)
    return()=>{document.removeEventListener('keydown',key);document.body.style.overflow=oldOverflow;before?.focus()}
  },[])
  function changeTab(tab:string){setTab(tab);setHits([]);setPapers([]);setScope('');setSourceNotice('')}
  function openSource(item:Source|null, locator=''){
    setSource(item)
    setLocated(locator)
    setSourceNotice('')
  }
  async function storeReference(item:Source|null,message:string){
    if(item)openSource(item)
    setSourceNotice(message)
    if(item)await onRefresh()
  }
  function searchLocal(){
    void onAction(t('正在定位课题材料…'),async()=>{
      const result=await post(`/projects/${pid}/search/hybrid`,{query})
      setHits(result.results);setPapers([]);setSourceNotice('')
      setScope(result.vector.status==='completed'
        ?t('已使用关键词和本机语义模型检索材料。向量覆盖 {0}/{1} 段。',[result.scope.vector_segments,result.scope.eligible_segments])
        :t('本机语义模型不可用，本次使用关键词检索。'))
    })
  }
  function searchPublic(){
    void onAction(t('正在检索Crossref书目资料…'),async()=>{
      const result=await post(`/projects/${pid}/references/search`,{query})
      setPapers(result.results);setHits(result.local_results||[]);setSourceNotice('')
      if(result.fallback==='local_search'){
        const message=t(result.status==='rate_limited'
          ?'Crossref 限流，本次已转查本课题材料。':'Crossref 暂不可用，本次已转查本课题材料。')
        setScope([message,retryMessage(result.retry_at)].filter(Boolean).join(' '))
      }else{
        setScope(result.screening?.backend?.status==='completed'
          ?t('Crossref 书目结果已使用本机语义模型重排，未获取正文。'):t(result.scope))
      }
    })
  }
  async function refreshSource(next:Source){
    setSource(current=>current?.id===next.id?next:current)
    await onRefresh()
  }
  const previewPages=source?.pages.filter(item=>!item.table_row&&
    !['fulltext_formula','fulltext_table_note','pdf_table_note'].includes(item.reading_scope||''))||[]
  const excerpt=source?.pages.find(item=>item.locator===located)
  return <div className="drawer-overlay"><button className="drawer-scrim" aria-label={t("关闭材料面板")} onClick={onClose}/><section ref={drawer} className="materials-drawer" role="dialog" aria-modal="true" aria-labelledby="materials-title"><div className="drawer-heading"><div><span className="eyebrow">EVIDENCE & SOURCES</span><h2 id="materials-title">{t("材料与证据")}</h2></div><button className="icon-button" aria-label={t("关闭材料面板")} onClick={onClose}><Icon name="close"/></button></div><div className="drawer-tabs"><button className={tab==='files'?'active':''} onClick={()=>changeTab('files')}>{t("课题材料 (")}{detail.sources.length})</button><button className={tab==='search'?'active':''} onClick={()=>changeTab('search')}>{t("检索与定位")}</button><button className={tab==='mechanisms'?'active':''} onClick={()=>changeTab('mechanisms')}>{t("机制卡库")}</button></div><div className="drawer-body">{tab==='files'?<><form className="upload-card" onSubmit={e=>{e.preventDefault();if(file)onUpload(file,rights,()=>{
    setFile(null)
    if(fileInput.current)fileInput.current.value=''
  })}}><label className="upload-target"><Icon name="upload" size={27}/><strong>{file?file.name:t("选择要导入的材料")}</strong><span>{t("PDF / TXT / Markdown / CSV · 最大8MB")}</span><input ref={fileInput} type="file" disabled={busy} accept=".pdf,.txt,.md,.csv" aria-label={t("选择上传材料")} onChange={e=>setFile(e.target.files?.[0]||null)}/></label><label className="field"><span>{t("材料权利与使用范围")}</span><input value={rights} onChange={e=>setRights(e.target.value)} placeholder={t("例如：课题组自有，仅限本机研究分析")} required/></label><label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/><span>{t("我有权导入和分析该材料；不授权自动外发给模型。")}</span></label><button className="button primary full" disabled={!file||!confirmed||!rights.trim()||busy} type="submit">{t("解析并保存材料")}</button></form><div className="drawer-section-title"><h3>{t("已保存材料")}</h3><span>{detail.sources.length}{t("份")}</span></div>{detail.sources.length?detail.sources.map(s=><button className={'source-item '+(source?.id===s.id?'selected':'')} key={s.id} onClick={()=>openSource(s)}><Icon name="file" size={20}/><span><strong>{s.name}</strong><small>{s.dataset?t("{0} 个观测点", [s.dataset.count]):t("{0} 个定位片段", [s.pages.length])} · {s.nature==='synthetic_demo'?t("合成演示"):s.nature==='bibliographic_metadata'?t("书目元数据"):s.nature==='open_access_fulltext'?t("开放正文已解析"):t("用户材料")}</small></span><Icon name="arrow" size={16}/></button>):<p className="muted">{t("还没有材料。可以先定义课题，再补充证据。")}</p>}</>:tab==='mechanisms'?<MechanismLibrary key={pid} project={pid} sources={detail.sources} onOpenSource={openSource} onChanged={onRefresh}/>:<>
  <label className="field"><span>{t('检索词')}</span><input value={query} onChange={e=>setQuery(e.target.value)}
    placeholder={t('机制、变量、论文题名或关键词')} minLength={2}/></label>
  <div className="search-actions">
    <button className="button secondary" disabled={query.trim().length<2||busy} onClick={searchLocal}>
      <Icon name="search" size={16}/>{t('搜索本课题材料')}</button>
    <button className="button ghost" disabled={query.trim().length<2||busy} onClick={searchPublic}>
      <Icon name="external" size={16}/>{t('查找公开文献')}</button>
  </div>
  <p className="method-note">{t('公开检索会把当前检索词发送给Crossref；不发送上传材料。元数据不表示已阅读全文。')}</p>
  {scope&&<div role="status"><Notice>{scope}</Notice></div>}
  <ReferenceHistory project={pid} busy={busy}/>
  {scope&&!hits.length&&!papers.length&&<p className="muted">{t('本轮范围内未找到匹配条目。可修改检索词或补充材料。')}</p>}
  {hits.map(hit=>{
    const item=detail.sources.find(row=>row.id===hit.source_id)
    return <div className="search-hit" key={hit.source_id+hit.locator}>
      <strong>{hit.source_name}</strong><Badge>{hit.locator}</Badge>
      {hit.kind==='bibliographic_metadata'&&<Badge>{t('书目元数据')}</Badge>}
      <p>{hit.text}</p>
      {item&&<button type="button" className="text-button" onClick={()=>openSource(item,hit.locator)}>{t('查看材料位置')}</button>}
    </div>
  })}
  {papers.map(p=><PaperResult key={p.doi} paper={p} project={pid} busy={busy} onAction={onAction} onStored={storeReference}/>)}
  </>}
  {!source&&sourceNotice&&<div role="status"><Notice tone="warning">{sourceNotice}</Notice></div>}
  {source&&<div key={source.id} ref={preview} className="source-preview">
    <div className="drawer-section-title"><h3>{source.name}</h3>
      <button className="icon-button" aria-label={t('关闭材料预览')} onClick={()=>openSource(null)}><Icon name="close" size={15}/></button>
    </div>
    {sourceNotice&&<div role="status"><Notice>{sourceNotice}</Notice></div>}
    {source.gaps.map(g=><Notice key={g} tone="warning">{g}</Notice>)}
    <small>{source.rights}</small><FulltextProvenance source={source}/>
    {source.nature==='bibliographic_metadata'&&source.metadata.doi&&<div className="run-actions">
      <OpenFulltextButton doi={source.metadata.doi} project={pid} busy={busy} onAction={onAction} onStored={storeReference}/>
    </div>}
    {excerpt&&<div className="preview-page">
      <Badge>{excerpt.locator}</Badge><pre>{excerpt.text}</pre>
    </div>}
  <ScanReview source={source} project={pid} busy={busy} onAction={onAction} onStored={refreshSource}/>
  <PdfTableReview source={source} project={pid} busy={busy} onAction={onAction} onStored={refreshSource}/>
  <StructuredEvidence source={source} project={pid} busy={busy} onAction={onAction} onStored={refreshSource}/>
  <EvidenceReview path={`/projects/${pid}/sources/${source.id}/review`} locatorCount={source.pages.length} onChange={onRefresh}/>
  {previewPages.slice(0,20).map(p=><div className="preview-page" key={p.locator}><Badge>{p.locator}</Badge><pre>{p.text||t("本页没有可提取文本，未推定已阅读。")}</pre></div>)}
  {previewPages.length>20&&<p className="muted">{t("预览前20段，完整材料保存在原件中。")}</p>}<a className="button ghost small" href={`/api/projects/${pid}/sources/${source.id}/content`}><Icon name="download" size={15}/>{t("下载原始材料")}</a></div>}</div></section></div>
}
