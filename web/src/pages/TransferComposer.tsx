import {useState} from 'react'
import {Icon} from '../components'
import {t} from '../locale'
import type {Candidate} from '../types'

type Link = {source:string; target:string; source_role:string; target_role:string; relationship:string}
type Version = {version:number; proposal:any; composition?:{components:{id:string}[];interfaces:Link[];assumptions:string[];conflict_notes:string}}

export function TransferComposer({candidate,options,version,busy,save}:{candidate:Candidate;options:Candidate[];
  version:Version;busy:boolean;save:(value:unknown)=>void}) {
  const [components,setComponents]=useState(version.composition?.components.map(item=>item.id).filter(id=>id!==candidate.id)||[])
  const [interfaces,setInterfaces]=useState<Link[]>(version.composition?.interfaces.map(item=>({source:item.source,target:item.target,
    source_role:item.source_role,target_role:item.target_role,relationship:item.relationship}))||[])
  const [assumptions,setAssumptions]=useState(version.composition?.assumptions.join('\n')||'')
  const [conflict,setConflict]=useState(version.composition?.conflict_notes||'')
  const [reason,setReason]=useState('')
  const eligible=options.filter(item=>item.id!==candidate.id&&item.transfer_version&&!item.composition)
  const participants=[candidate,...eligible.filter(item=>components.includes(item.id))]
  const mapped=(id:string)=>((id===candidate.id?version.proposal:participants.find(item=>item.id===id)?.proposal)?.target_entities||[]) as {entity_id:string;label:string}[]
  const update=(index:number,next:Partial<Link>)=>setInterfaces(items=>items.map((item,i)=>i===index?{...item,...next}:item))
  const emptyLink=()=>({source:candidate.id,target:participants[1]?.id||'',source_role:'',target_role:'',relationship:''})
  return <details className="utility-disclosure"><summary>{t('组合多个机制')}</summary>
    <form className="mechanism-editor" onSubmit={event=>{
      event.preventDefault();save({expected_version:version.version,reason,composition:{components:participants.slice(1).map(item=>
        ({candidate_id:item.id,version:item.transfer_version})),interfaces,assumptions:assumptions.split('\n').map(value=>value.trim()).filter(Boolean),conflict_notes:conflict}})
    }}>
      <p className="muted">{t('从同一个问题结构选机制，写明它们通过哪些目标角色连接。')}</p>
      {eligible.length===0&&<p className="muted">{t('当前问题结构还没有其他可组合的机制。')}</p>}
      {eligible.map(item=><label className="checkbox-label" key={item.id}><input type="checkbox" checked={components.includes(item.id)}
        disabled={components.length>=3&&!components.includes(item.id)} onChange={event=>{
          setComponents(current=>event.target.checked?[...current,item.id]:current.filter(id=>id!==item.id))
          if(!event.target.checked)setInterfaces(current=>current.filter(link=>link.source!==item.id&&link.target!==item.id))
        }}/><span>{item.mechanism.title} · v{item.transfer_version}</span></label>)}
      {interfaces.map((link,index)=><fieldset key={index}><legend>{t('组件接口')}</legend>
        <div className="form-grid">{(['source','target'] as const).map(side=><div key={side}>
          <label className="field"><span>{t(side==='source'?'起点组件':'终点组件')}</span><select value={link[side]} onChange={event=>update(index,{[side]:event.target.value,[side+'_role']:''})}>
            <option value="">{t('选择机制')}</option>{participants.map(item=><option key={item.id} value={item.id}>{item.mechanism.title}</option>)}</select></label>
          <label className="field"><span>{t(side==='source'?'起点角色':'终点角色')}</span><select value={link[`${side}_role`]} onChange={event=>update(index,{[side+'_role']:event.target.value})}>
            <option value="">{t('选择角色')}</option>{mapped(link[side]).map(item=><option key={item.entity_id} value={item.entity_id}>{item.label}</option>)}</select></label>
        </div>)}</div>
        <label className="field"><span>{t('接口如何作用')}</span><textarea rows={2} value={link.relationship} onChange={event=>update(index,{relationship:event.target.value})}/></label>
        <button type="button" className="button ghost small" onClick={()=>setInterfaces(current=>current.filter((_,i)=>i!==index))}>{t('移除')}</button>
      </fieldset>)}
      {participants.length>1&&<>
        <button type="button" className="button secondary small" disabled={interfaces.length>=12} onClick={()=>setInterfaces([...interfaces,emptyLink()])}><Icon name="plus" size={15}/>{t('添加接口')}</button>
        <label className="field"><span>{t('新增假设')}{t('，每行一项')}</span><textarea rows={2} value={assumptions} onChange={event=>setAssumptions(event.target.value)}/></label>
        <label className="field"><span>{t('可能的相互冲突与处理')}</span><textarea rows={2} value={conflict} onChange={event=>setConflict(event.target.value)}/></label>
      </>}
      {(participants.length>1||version.composition)&&<label className="field"><span>{t('修订理由')}</span><input value={reason} onChange={event=>setReason(event.target.value)}/></label>}
      <div className="run-actions">{participants.length>1&&<button className="button secondary small" disabled={busy||reason.trim().length<2||
        conflict.trim().length<5||assumptions.trim().length<2||!interfaces.length||interfaces.some(link=>!link.source_role||!link.target_role||link.relationship.trim().length<5)}>{t('保存机制组合')}</button>}
        {version.composition&&<button type="button" className="button ghost small" disabled={busy||reason.trim().length<2}
          onClick={()=>save({expected_version:version.version,reason,clear_composition:true})}>{t('移除当前组合')}</button>}</div>
    </form></details>
}
