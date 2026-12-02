import {useState} from 'react'
import {post} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {Source} from '../types'

type Props={
  project:string;source:Source;busy:boolean;
  onAction:(label:string,fn:()=>Promise<unknown>)=>Promise<void>;
  onStored:(source:Source)=>Promise<void>;
}

export function PdfTableReview({project,source,busy,onAction,onStored}:Props) {
  const [page,setPage]=useState(1)
  const [draftNumber,setDraftNumber]=useState<number|null>(null)
  const [label,setLabel]=useState('')
  const [grid,setGrid]=useState('')
  const [notes,setNotes]=useState('')
  const [confirmed,setConfirmed]=useState(false)
  const [image,setImage]=useState<'hidden'|'visible'|'error'>('hidden')
  const originals=source.pages.filter(item=>['pdf_text','text_unavailable'].includes(item.reading_scope||''))
  if(source.mime!=='application/pdf'||!originals.length)return null

  const path=`/projects/${project}/sources/${source.id}`
  const operation=`${path}/tables/${page}`
  const current=source.pdf_tables?.find(item=>item.page===page)
  const draft=current?.draft
  const [headers,...rows]=grid.split(/\r?\n/).filter(line=>line.trim()).map(line=>line.split(line.includes('\t')?'\t':'|').map(cell=>cell.trim()))
  const valid=!!headers&&headers.length>=2&&headers.length<=16&&headers.every(Boolean)
    && rows.length>0&&rows.length<=64&&rows.every(row=>row.length===headers.length)
    && [headers,...rows].every(row=>row.every(cell=>cell.length<=260))

  function resetForm() {
    setDraftNumber(null)
    setLabel('')
    setGrid('')
    setNotes('')
    setConfirmed(false)
  }

  return <details className="utility-disclosure">
    <summary><Icon name="layers" size={16}/>{t('PDF 表格核对')}</summary>
    <div className="disclosure-content">
      <label className="field"><span>{t('原始 PDF 页码')}</span>
        <select value={page} disabled={busy} onChange={e=>{
          setPage(Number(e.target.value))
          setImage('hidden')
          resetForm()
        }}>
          {originals.map((item,index)=><option key={item.locator} value={index+1}>{t('第 {0} 页',[index+1])}</option>)}
        </select>
      </label>
      <div className="run-actions">
        <button type="button" className="button secondary small" disabled={image==='visible'} onClick={()=>setImage('visible')}>
          {t('查看 PDF 原始页面')}
        </button>
        {!draft&&<button type="button" className="button secondary small" disabled={busy} onClick={()=>void onAction(
          t('正在提取本页表格草稿…'),async()=>{await onStored(await post(operation+'/draft'))}
        )}>{t('提取本页表格草稿')}</button>}
      </div>
      {image==='visible'&&<img key={operation} className="pdf-table-page" src={`/api${operation}/image`}
        alt={t('第 {0} 页',[page])} onError={()=>setImage('error')}/>}
      {image==='error'&&<Notice tone="warning">{t('原始页预览不可用。可下载原件核对页码与单元格。')}
        {' '}<a href={`/api${path}/content`}>{t('下载原始材料')}</a></Notice>}
      {draft&&<label className="field"><span>{t('表格草稿')}</span>
        <select aria-label={t('表格草稿')} value={draftNumber??''} disabled={busy} onChange={e=>{
          const number=Number(e.target.value)
          const selected=draft.tables.find(item=>item.number===number)
          resetForm()
          if(selected){
            setDraftNumber(number)
            setGrid(selected.cells.map(row=>row.map(cell=>(cell??'').replace(/\s+/g,' ').trim()).join('\t')).join('\n'))
          }
        }}>
          <option value="">{t('手工录入')}</option>
          {draft.tables.map(row=><option value={row.number} key={row.number}
            disabled={current?.reviews.some(item=>item.draft_number===row.number)}>{t('表格草稿 {0}',[row.number])}</option>)}
        </select>
      </label>}
      {draft&&!draft.tables.length&&<p className="muted">{t('本页未找到可提取的网格表格。可对照原页手工录入。')}</p>}
      {current?.reviews.map(item=><p key={item.seq}><Badge tone="teal">{t('已核对并加入检索')}</Badge> {item.label}</p>)}
      <label className="field"><span>{t('原文表号或标题')}</span>
        <input value={label} maxLength={160} onChange={e=>{setLabel(e.target.value);setConfirmed(false)}}/>
      </label>
      <label className="field"><span>{t('表头与数据行')}</span>
        <textarea rows={6} value={grid} maxLength={280000} placeholder={t('组别 | 延迟 (ms)\n对照 | 31.75')}
          onChange={e=>{setGrid(e.target.value);setConfirmed(false)}}/>
        <small>{t('首行为列名。每行用制表符或竖线分列，原文单位保留在对应列名或单元格。')}</small>
      </label>
      {!!grid.trim()&&!valid&&<Notice tone="warning">{t('请填写至少两列和一行数据，每行列数须与表头一致。')}</Notice>}
      <label className="field"><span>{t('原文表格脚注（可选）')}</span>
        <textarea rows={2} maxLength={1800} value={notes} onChange={e=>{setNotes(e.target.value);setConfirmed(false)}}/>
      </label>
      <label className="checkbox-label"><input type="checkbox" checked={confirmed}
        onChange={e=>setConfirmed(e.target.checked)}/><span>{t('我已对照原始页核对列名、单元格和单位。')}</span></label>
      <button type="button" className="button primary small" disabled={busy||!valid||!label.trim()||!confirmed}
        onClick={()=>void onAction(t('正在保存表格核对记录…'),async()=>{
          const next=await post(operation+'/review',{label,headers,rows,notes,source_sha256:source.sha256,
            draft_sha256:draftNumber?draft?.sha256:null,draft_number:draftNumber,confirmed_against_page:confirmed})
          await onStored(next)
          resetForm()
        })}>{t('保存已核对表格')}</button>
    </div>
  </details>
}

export function StructuredEvidence({project,source,busy,onAction,onStored}:Props) {
  const [page,setPage]=useState(0)
  const spans=source.pages.filter(item=>item.table_row||['fulltext_formula','fulltext_table_note','pdf_table_note'].includes(item.reading_scope||''))
  const canAdd=source.nature==='open_access_fulltext'&&!source.metadata.structured_spans
  if(!spans.length&&!canAdd)return null
  const pageSize=10
  const start=page*pageSize
  return <details className="utility-disclosure">
    <summary><Icon name="file" size={16}/>{t('表格与公式定位')} {spans.length>0&&<small>{spans.length}</small>}</summary>
    <div className="disclosure-content">
      {canAdd&&<button type="button" className="button secondary small" disabled={busy} onClick={()=>void onAction(
        t('正在读取已保存原件…'),async()=>{await onStored(await post(`/projects/${project}/sources/${source.id}/structured-spans`))}
      )}>{t('从原件补充表格与公式定位')}</button>}
      {spans.slice(start,start+pageSize).map(item=><div className="preview-page" key={item.locator}>
        <Badge>{item.locator}</Badge>
        {item.table_row&&<>
          {(item.table_row.label||item.table_row.caption)&&<p>{[item.table_row.label,item.table_row.caption].filter(Boolean).join(' · ')}</p>}
          <div className="evidence-table-scroll"><table className="evidence-table" aria-label={item.locator}>
            <thead><tr>{item.table_row.columns.map((column,i)=><th scope="col" key={i}>{column}</th>)}</tr></thead>
            <tbody><tr>{item.table_row.values.map((cell,i)=><td key={i}>{cell}</td>)}</tr></tbody>
          </table></div>
          {item.table_row.notes_locator&&<small>{item.table_row.notes_locator}</small>}
        </>}
        {item.reading_scope==='fulltext_formula'&&<p>{[t('TeX 原文'),item.formula_label].filter(Boolean).join(' · ')}</p>}
        <pre>{item.text}</pre>
      </div>)}
      {spans.length>pageSize&&<div className="run-actions">
        <button type="button" className="button secondary small" disabled={!page} onClick={()=>setPage(page-1)}>{t('上一页')}</button>
        <small>{t('第 {0} 页',[page+1])} / {Math.ceil(spans.length/pageSize)}</small>
        <button type="button" className="button secondary small" disabled={start+pageSize>=spans.length}
          onClick={()=>setPage(page+1)}>{t('下一页')}</button>
      </div>}
    </div>
  </details>
}
