import {useState} from 'react'
import {post} from '../api'
import {Badge,Icon} from '../components'
import {t} from '../locale'
import type {Source} from '../types'

type Props={project:string;source:Source;busy:boolean;onAction:(label:string,fn:()=>Promise<void>)=>Promise<void>;
  onStored:(source:Source)=>Promise<void>}

export function ScanReview({project,source,busy,onAction,onStored}:Props) {
  const [selected,setSelected]=useState(0)
  const [edited,setEdited]=useState<string>()
  const [confirmed,setConfirmed]=useState(false)
  const originals=source.pages.filter(page=>['pdf_text','text_unavailable'].includes(page.reading_scope||''))
  const empty=originals.flatMap((page,index)=>page.text.trim()?[]:[index+1])
  if(source.mime!=='application/pdf'||!empty.length)return null
  const page=selected||empty[0]
  const current=source.ocr_pages?.find(row=>row.page===page)
  const result=current?.draft
  const text=edited??result?.text??''
  const path=`/projects/${project}/sources/${source.id}`
  return <details className="utility-disclosure">
    <summary><Icon name="file" size={16}/>{t('扫描页 OCR')}</summary>
    <div className="disclosure-content">
      <label className="field"><span>{t('选择扫描页')}</span>
        <select value={page} onChange={e=>{setSelected(Number(e.target.value));setEdited(undefined);setConfirmed(false)}}>
          {empty.map(number=><option value={number} key={number}>{t('第 {0} 页',[number])}</option>)}</select></label>
      <div className="run-actions">
        <a className="text-button" href={`/api${path}/ocr/${page}/image`} target="_blank" rel="noreferrer">
          {t('查看 PDF 原始页面')}<Icon name="external" size={13}/></a>
        {!result&&<button type="button" className="button secondary small" disabled={busy} onClick={()=>void onAction(t('正在本机识别扫描页…'),
          async()=>{await onStored(await post(path+'/ocr',{page}))})}>{t('识别本页')}</button>}
      </div>
      {!!current?.reviewed&&<>
        <p><Badge tone="teal">{t('已校对并加入检索')}</Badge> · {current.reviewed.locator}</p>
        <div className="preview-page"><pre>{current.reviewed.text}</pre></div>
      </>}
      {result&&!current?.reviewed&&<>
        <p className="muted">{t('请按原图校对文字、数字和单位。草稿在校对前无法作为引文或检索结果。')}</p>
        <p><Badge>{t('待校对')}</Badge> · {t('{0} 行识别结果',[result.lines.length])}
          {!!result.lines.length&&<> · {t('最低识别置信度 {0}',[Math.round(100*Math.min(...result.lines.map(line=>line.confidence)))+'%'])}</>}</p>
        <label className="field"><span>{t('校对识别文本')}</span><textarea rows={7} maxLength={60000} value={text}
          onChange={e=>{setEdited(e.target.value);setConfirmed(false)}}/></label>
        <label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>
          <span>{t('我已对照原始页核对文字、数字和单位。')}</span></label>
        <button type="button" className="button primary small" disabled={busy||!confirmed||!text.trim()} onClick={()=>void onAction(t('正在保存校对记录…'),
          async()=>{await onStored(await post(path+`/ocr/${page}/review`,{draft_sha256:result.sha256,text,confirmed_against_page:confirmed}))})}>
          {t('保存校对文本')}
        </button>
      </>}
    </div>
  </details>
}
