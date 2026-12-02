import {t} from '../locale'
import {useState} from 'react'
import type {Frame,FrameDirection,FrameReviewItem,FrameRole,Source} from '../types'
import {Icon,Notice} from '../components'
import {frameRoleLabels,frameDirections} from '../shared'

const kinds: Record<FrameReviewItem['kind'], string> = {
  entity:'研究对象', variable:'变量', relation:'关系', resource:'资源', feedback:'反馈',
  time_scale:'时间尺度', space_scale:'空间尺度', constraint:'约束', goal:'目标', baseline:'对照基线', observable:'观测量',
}
const bases: Record<FrameReviewItem['basis'], string> = {
  unknown:'待明确', assumption:'待验证假设', question:'来自原问题或课题定义', material:'有材料定位',
}
const quantified = new Set(['variable','observable','resource','time_scale','space_scale'])
const constrained = new Set(['goal','constraint'])
const roleItems = new Set(['entity','variable','observable','resource'])
const relationItems = new Set(['relation','feedback'])
const MAX_REVIEW_ITEMS=80

export function FrameReview({frame,sources,onChange}:{frame:Frame;sources:Source[];onChange:(items:FrameReviewItem[])=>void}) {
  const items=frame.review_items || []
  const terms=[...new Set([...(frame.entities||[]),...(frame.observables||[]),...frame.variables.map(item=>item.name)]
    .map(term=>term.trim()).filter(term=>term.length>0&&term.length<=250))]
  const bound=items.filter(item=>item.target_term)
  const removed=bound.filter(item=>!terms.includes(item.target_term!))
  function add(kind:FrameReviewItem['kind'],label=''):FrameReviewItem {
    return {id:crypto.randomUUID(),kind,label,basis:'unknown',unit:''}
  }
  function update(item:FrameReviewItem,change:Partial<FrameReviewItem>) {
    onChange(items.map(row=>row.id===item.id?{...row,...change}:row))
  }
  function clearReferences(rows:FrameReviewItem[],id:string) {
    return rows.map(row=>({...row,
      conflict_with:row.conflict_with===id?null:row.conflict_with,
      target_relation:row.target_relation?.from_item===id||row.target_relation?.to_item===id?null:row.target_relation,
    }))
  }
  function detachRemovedTerms() {
    const ids=new Set(removed.map(item=>item.id))
    onChange(items.map(item=>{
      if(ids.has(item.id))return {...item,target_term:null,target_type:null,target_aliases:[]}
      const link=item.target_relation
      return link&&(ids.has(link.from_item)||ids.has(link.to_item))?{...item,target_relation:null}:item
    }))
  }
  function scaffold() {
    const suggested: [FrameReviewItem['kind'],string[]][]=[
      ['entity',frame.entities||[]],['relation',frame.relations||[]],['observable',frame.observables||[]],
      ['variable',frame.variables.map(variable=>variable.name)],
    ]
    const existing=new Set(items.flatMap(item=>[item.label.trim(),item.target_term||''].map(label=>item.kind+'\u0000'+label)))
    const next=[...items]
    for (const [kind, labels] of suggested) for (const label of labels) {
      const term=label.trim()
      const key=kind+'\u0000'+term
      if (!term || existing.has(key) || next.length>=MAX_REVIEW_ITEMS) continue
      existing.add(key)
      next.push(add(kind,term))
    }
    onChange(next)
  }
  return <>
  {removed.length>0&&<Notice tone="warning">{t('部分复核项仍绑定已移除的结构项。请重新绑定，或解除这些绑定后再确认。')}
    <button type="button" className="button ghost small" onClick={detachRemovedTerms}>{t('解除已移除项的绑定')}</button>
  </Notice>}
  <details className="frame-review">
    <summary>{t('逐项复核结构')}{items.length>0&&<small>{items.length}</small>}</summary>
    <p className="muted">{t('给变量、关系和约束标记依据。材料引文仅保存在本地。')}</p>
    <div className="frame-review-actions">
      <button className="button secondary small" type="button" disabled={items.length>=MAX_REVIEW_ITEMS} onClick={scaffold}>{t('从上方结构添加')}</button>
      <button className="button ghost small" type="button" disabled={items.length>=MAX_REVIEW_ITEMS} onClick={()=>onChange([...items,add('variable')])}><Icon name="plus" size={15}/>{t('添加复核项')}</button>
    </div>
    {items.some(item=>item.conflict_with)&&<Notice tone="warning">{t('已标注目标或约束冲突。解决冲突后才能采用候选。')}</Notice>}
    {items.map((item,index)=>{
      const source=sources.find(entry=>entry.id===item.evidence?.source_id)
      const conflictOptions=items.filter(entry=>entry.id!==item.id&&constrained.has(entry.kind))
      return <div className="frame-review-row" key={item.id}>
        <div className="form-grid">
          <label className="field"><span>{t('复核项类型')}</span><select value={item.kind} onChange={e=>{
            const kind=e.target.value as FrameReviewItem['kind']
            const next=items.map(row=>row.id===item.id?{...row,kind,unit:quantified.has(kind)?row.unit:'',
              conflict_with:constrained.has(kind)?row.conflict_with:null,target_term:roleItems.has(kind)?row.target_term:null,
              target_type:roleItems.has(kind)?row.target_type:null,target_aliases:roleItems.has(kind)?row.target_aliases:[],
              target_relation:relationItems.has(kind)?row.target_relation:null}
              :!constrained.has(kind)&&row.conflict_with===item.id?{...row,conflict_with:null}:row)
            onChange(item.target_term&&!roleItems.has(kind)?clearReferences(next,item.id):next)
          }}>{Object.entries(kinds).map(([kind,label])=><option value={kind} key={kind}>{t(label)}</option>)}</select></label>
          <label className="field"><span>{t('内容')}</span><input maxLength={500} value={item.label} onChange={e=>{
            const label=e.target.value
            const editedBeyondQuote=item.question_quote&&!item.question_quote.includes(label.trim())
            update(item,{label,basis:item.basis==='question'&&editedBeyondQuote?'assumption':item.basis})
          }}/></label>
          <label className="field"><span>{t('依据')}</span><select value={item.basis} onChange={e=>{
            const basis=e.target.value as FrameReviewItem['basis']
            update(item,{basis,evidence:basis==='material'?{source_id:'',locator:'',quote:''}:null})
          }}>{Object.entries(bases).map(([basis,label])=><option value={basis} key={basis}>{t(label)}</option>)}</select></label>
          {(item.question_quote||item.basis==='question')&&<label className="field">
            <span>{t('问句摘录')}</span>
            <textarea rows={2} maxLength={500} value={item.question_quote||''}
              onChange={e=>update(item,{question_quote:e.target.value||null})}/>
            {item.basis!=='question'&&<small>{t('摘录仅提供研究背景。请另行核查推断。')}</small>}
          </label>}
          {quantified.has(item.kind)&&<label className="field"><span>{t('单位')}</span><input maxLength={100} value={item.unit} onChange={e=>update(item,{unit:e.target.value})}/>{!item.unit.trim()&&<small>{t('单位未明确。涉及此项的定量映射待补证。')}</small>}</label>}
          {roleItems.has(item.kind)&&terms.length>0&&<label className="field"><span>{t('绑定到已登记的目标角色')}</span>
            <select aria-label={t('绑定第 {0} 个复核项',[index+1])} value={item.target_term||''} onChange={e=>{
              const target_term=e.target.value||null
              const next=items.map(row=>row.id===item.id?{...row,target_term,target_type:target_term?row.target_type:null,target_aliases:[]}:row)
              onChange(target_term?next:clearReferences(next,item.id))
            }}><option value="">{t('暂不绑定')}</option>
              {item.target_term&&!terms.includes(item.target_term)&&<option value={item.target_term}>{item.target_term} · {t('已从结构移除')}</option>}
              {terms.map(term=><option value={term} disabled={bound.some(row=>row.id!==item.id&&row.target_term===term)} key={term}>{term}</option>)}
            </select></label>}
          {item.target_term&&<label className="field"><span>{t('角色类型')}</span>
            <select value={item.target_type||'unknown'} onChange={e=>update(item,{target_type:e.target.value as FrameRole})}>
              {Object.entries(frameRoleLabels).map(([value,label])=><option value={value} key={value}>{t(label)}</option>)}</select></label>}
          {item.target_term&&<TargetAliases key={item.target_term} value={item.target_aliases||[]}
            onChange={target_aliases=>update(item,{target_aliases})}/>}
          {relationItems.has(item.kind)&&bound.length>1&&<label className="checkbox-label"><input type="checkbox" checked={!!item.target_relation}
            onChange={e=>update(item,{target_relation:e.target.checked?{from_item:'',to_item:'',direction:'unknown'}:null})}/>
              <span>{t('登记这条关系的端点和方向')}</span></label>}
          {item.target_relation&&<>
            {(['from_item','to_item'] as const).map((endpoint,i)=><label className="field" key={endpoint}><span>{t(i===0?'起点角色':'终点角色')}</span>
              <select required value={item.target_relation?.[endpoint]} onChange={e=>update(item,{target_relation:{...item.target_relation!,[endpoint]:e.target.value}})}>
                <option value="">{t('选择已绑定的角色')}</option>
                {bound.map(role=><option value={role.id} key={role.id}
                  disabled={item.kind!=='feedback'&&role.id===item.target_relation?.[i===0?'to_item':'from_item']}>{role.target_term}</option>)}
              </select></label>)}
            <label className="field"><span>{t('目标作用方向')}</span><select value={item.target_relation.direction}
              onChange={e=>update(item,{target_relation:{...item.target_relation!,direction:e.target.value as FrameDirection}})}>
              {Object.entries(frameDirections).map(([value,label])=><option value={value} key={value}>{t(label)}</option>)}</select></label>
          </>}
          {constrained.has(item.kind)&&conflictOptions.length>0&&<label className="field"><span>{t('与哪一条冲突')}</span><select value={item.conflict_with||''} onChange={e=>update(item,{conflict_with:e.target.value||null})}><option value="">{t('未标注冲突')}</option>{conflictOptions.map(row=><option key={row.id} value={row.id}>{row.label||t(kinds[row.kind])}</option>)}</select></label>}
          {item.basis==='material'&&<>
            <label className="field"><span>{t('来源材料')}</span><select value={item.evidence?.source_id||''} onChange={e=>update(item,{evidence:{source_id:e.target.value,locator:'',quote:''}})}><option value="">{t('选择材料')}</option>{sources.map(entry=><option value={entry.id} key={entry.id}>{entry.name}</option>)}</select></label>
            <label className="field"><span>{t('原文位置')}</span><select value={item.evidence?.locator||''} onChange={e=>update(item,{evidence:{...item.evidence!,locator:e.target.value}})}><option value="">{t('选择位置')}</option>{source?.pages.map(page=><option key={page.locator}>{page.locator}</option>)}</select></label>
            <label className="field"><span>{t('原文引文')}</span><textarea rows={2} maxLength={4000} value={item.evidence?.quote||''} onChange={e=>update(item,{evidence:{...item.evidence!,quote:e.target.value}})}/></label>
          </>}
        </div>
        <button className="button ghost small" aria-label={t('移除第 {0} 项', [index+1])} type="button" onClick={()=>onChange(clearReferences(items.filter(row=>row.id!==item.id),item.id))}>{t('移除')}</button>
      </div>
    })}
  </details></>
}

function TargetAliases({value,onChange}:{value:string[];onChange:(value:string[])=>void}) {
  const [text,setText]=useState(value.join('\n'))
  return <label className="field"><span>{t('同义术语，每行一项')}</span>
    <textarea rows={2} maxLength={3012} value={text} onChange={event=>{
      const draft=event.target.value
      setText(draft)
      onChange(draft.split('\n').map(value=>value.trim()).filter(Boolean))
    }}/>
    <small>{t('仅登记在本课题中指向同一对象或观测量的术语。最多 12 项。')}</small>
  </label>
}
