import {t} from '../locale'
import {useEffect,useState} from 'react'
import type {Frame,Source} from '../types'
import {Badge,Icon,Notice,SectionTitle} from '../components'
import {frameBody} from '../shared'
import {FrameReview} from './FrameReview'
import {ConditionFields} from './ConditionFields'

export function OpenStructurePage({frame,sources,model,onConfirm,onAssist,busy}:{frame:Frame;sources:Source[];model:any;onConfirm:(f:any)=>void;onAssist:(c:boolean)=>void;busy:boolean}){
  const[data,setData]=useState<any>(frame.kind==='open_problem'?frameBody(frame):{
    kind:'open_problem',domain:t("待明确的研究领域"),variables:[],relationship:'',entities:[],relations:[],observables:[],
    linearity:'unknown',steady:'unknown',parameter_fixed:'unknown',assumptions:t("尚未建立迁移假设。"),unknowns:[t("来源机制、成立条件和相对已有工作的增量待发现。")]})
  const[consent,setConsent]=useState(false)
  useEffect(()=>{const listener=(event:Event)=>{const f=(event as CustomEvent).detail;if(f.kind==='open_problem')setData((current:Frame)=>({...f,review_items:current.review_items,applicability:current.applicability}))};window.addEventListener('hs-model-frame',listener);return()=>window.removeEventListener('hs-model-frame',listener)},[])
  const list=(key:string,value:string)=>setData({...data,[key]:value.split('\n')})
  return <><SectionTitle eyebrow="02 / OPEN PROBLEM FRAME" title={t("描述问题，让系统寻找来源机制")} description={t("从实体、关系和可观测现象出发；不需要预先指定来源学科或准备机制种子。")} action={<Badge>{t("结构 v")}{frame.version}</Badge>}/>
    <div className="structure-layout"><form className="panel structure-form" onSubmit={e=>{e.preventDefault();onConfirm({...data,entities:data.entities.filter((s:string)=>s.trim()),relations:data.relations.filter((s:string)=>s.trim()),observables:data.observables.filter((s:string)=>s.trim()),unknowns:data.unknowns.filter((s:string)=>s.trim())})}}>
      <label className="field"><span>{t("目标研究领域")}</span><input required value={data.domain} onChange={e=>setData({...data,domain:e.target.value})}/></label>
      {[['entities',t("研究对象与组成部分")],['relations',t("已知或待检验的关系")],['observables',t("能够观察或测量什么")]].map(([key,label])=><label className="field" key={key}><span>{label}{t("，每行一项")}</span><textarea rows={3} required={key!=='observables'} value={data[key].join('\n')} onChange={e=>list(key,e.target.value)}/></label>)}
      <label className="field"><span>{t("问题结构摘要")}</span><textarea rows={3} value={data.relationship} onChange={e=>setData({...data,relationship:e.target.value})}/></label>
      <label className="field"><span>{t("假设、资源与边界")}</span><textarea rows={3} value={data.assumptions} onChange={e=>setData({...data,assumptions:e.target.value})}/></label>
      <label className="field"><span>{t("未知项，每行一项")}</span><textarea rows={3} value={data.unknowns.join('\n')} onChange={e=>list('unknowns',e.target.value)}/></label>
      <FrameReview frame={data} sources={sources} onChange={review_items=>setData({...data,review_items})}/>
      <ConditionFields conditions={data.applicability||[]} onChange={applicability=>setData({...data,applicability})}/>
      <div className="form-bottom"><span>{t("确认形成新版本，后续发现绑定此版本。")}</span><button type="submit" className="button primary" disabled={busy}>{t("确认结构，进入主动发现")}<Icon name="arrow" size={16}/></button></div>
    </form><aside><div className="panel model-card"><h3>{t("辅助抽象问题")}</h3><p>{t("模型帮助区分实体、关系和未知。来源机制将在后续主动检索中寻找。")}</p>{model?.configured?<><label className="checkbox-label"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/><span>{t("同意将课题描述发送给已配置模型；上传材料不随之发送。")}</span></label><button className="button secondary full" disabled={!consent||busy} onClick={()=>onAssist(consent)}>{t("整理开放问题结构")}</button></>:<Notice>{t("也可以直接填写问题结构。")}</Notice>}</div><div className="side-note"><p>{t("保留假设与未知项，让后续证据能改变判断。每次确认都会形成可回看的研究版本。")}</p></div></aside></div>
  </>
}
