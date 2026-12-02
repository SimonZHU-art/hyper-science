import {useState} from 'react'
import {post,request} from '../api'
import {Badge,Icon,Notice} from '../components'
import {t} from '../locale'
import type {Candidate,Source} from '../types'

type Reviewer={id:string;name:string;expertise:string;revoked:number|null}
type Review={id:string;reviewer_name:string;signed:number|null;canonical_payload:string;revoked_reviewer:boolean;current_scope:boolean;
  payload:{verdict:string;reason:string;conflict_free:boolean}}
type Grant={id:string;maximum_hours:number;stop_rule:string;expires:number;revoked:number|null;reason:string}
type Authority={scope?:{formal_rules:Record<string,string>};summary:{DN07:string;DN08:string;manual_validation:boolean;scope_sha256:string|null};
  reviewers:Reviewer[];reviews:Review[];authorizations:Grant[];selected:boolean}
const states:Record<string,string>={met:'满足',not_met:'不满足',unknown:'待核'}

function downloadReview(review:Review) {
  const href=URL.createObjectURL(new Blob([review.canonical_payload],{type:'application/json'}))
  const link=document.createElement('a');link.href=href;link.download=`hyper-science-review-${review.id}.json`
  link.click();window.setTimeout(()=>URL.revokeObjectURL(href),1000)
}

export function AuthorityReview({project,candidate,materials,editable}:{project:string;candidate:Candidate;materials:Source[];editable:boolean}) {
  const [data,setData]=useState<Authority>()
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const path=`/projects/${project}/candidates/${candidate.id}/authority`
  async function update(url=path,body?:unknown) {
    setBusy(true);setError('')
    try {
      if(body)await post(url,body)
      setData(await request(path))
    } catch(failure){setError(failure instanceof Error?failure.message:t('无法读取评议和授权'))}
    finally{setBusy(false)}
  }
  if(!candidate.transfer_sha256)return null
  return <details className="panel comparison-board" onToggle={event=>{if(event.currentTarget.open&&!data&&!busy)void update()}}>
    <summary><Icon name="shield" size={18}/>{t('领域评议与人工验证授权')}</summary>
    {error&&<Notice tone="warning">{error}</Notice>}
    {data&&<>
      <div className="transfer-check"><span>DN07 · {t('领域签署')}</span><Badge>{t(states[data.summary.DN07])}</Badge></div>
      <div className="transfer-check"><span>DN08 · {t('人工验证授权')}</span><Badge>{t(states[data.summary.DN08])}</Badge></div>
      {!data.scope&&<p className="muted">{t('请先冻结可比较的当前验证方案')}</p>}
      {editable&&<ReviewerEditor data={data} busy={busy} project={project} update={update}/>}
      {editable&&data.scope&&data.reviewers.some(item=>!item.revoked)&&<RequestEditor data={data} materials={materials} busy={busy}
        save={body=>update(path+'/review-requests',body)}/>}
      <ReviewHistory reviews={data.reviews} editable={editable&&!!data.scope} busy={busy}
        save={body=>update(path+'/signatures',body)}/>
      <GrantEditor data={data} editable={editable} busy={busy} effort={(candidate.study?.plan||{}).effort?.hours}
        grant={body=>update(path+'/grants',body)} revoke={(id,reason)=>update(path+'/grants/'+id+'/revoke',{reason})}/>
      <button type="button" className="button ghost small" disabled={busy} onClick={()=>void update()}>{t('刷新评议状态')}</button>
    </>}
  </details>
}

type Change=(url:string,body:unknown)=>Promise<void>
function ReviewerEditor({data,busy,project,update}:{data:Authority;busy:boolean;project:string;update:Change}) {
  const [name,setName]=useState(''),[expertise,setExpertise]=useState(''),[key,setKey]=useState(''),[confirmed,setConfirmed]=useState(false)
  const [reason,setReason]=useState('')
  const path=`/projects/${project}/reviewers`
  return <details className="utility-disclosure"><summary>{t('管理本课题签署者')}</summary>
    {data.reviewers.map(item=><div key={item.id} className="mapping-detail"><strong>{item.name}</strong><p>{item.expertise}</p>
      {!item.revoked?<><label className="field"><span>{t('撤销理由')}</span><input value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <button type="button" className="button ghost small" disabled={busy||reason.trim().length<4}
          onClick={()=>void update(path+'/'+item.id+'/revoke',{reason})}>{t('撤销签署资格')}</button></>:<Badge>{t('已撤销')}</Badge>}
    </div>)}
    <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();void update(path,{name,expertise,public_key:key.trim(),verified_identity:confirmed})}}>
      <div className="form-grid"><label className="field"><span>{t('评议者姓名')}</span><input value={name} onChange={e=>setName(e.target.value)}/></label>
        <label className="field"><span>{t('专业范围')}</span><input value={expertise} onChange={e=>setExpertise(e.target.value)}/></label></div>
      <label className="field"><span>{t('Ed25519 公钥')}</span><input maxLength={64} value={key} onChange={e=>setKey(e.target.value)}/></label>
      <label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/><span>{t('我已核对该独立评议者的身份、专业范围和公钥。')}</span></label>
      <button className="button secondary small" disabled={busy||!confirmed||!/^[a-fA-F0-9]{64}$/.test(key.trim())||name.trim().length<2||expertise.trim().length<3}>{t('登记签署者')}</button>
    </form>
  </details>
}

function RequestEditor({data,materials,busy,save}:{data:Authority;materials:Source[];busy:boolean;save:(body:unknown)=>void}) {
  const [reviewer,setReviewer]=useState(''),[source,setSource]=useState(''),[locator,setLocator]=useState(''),[quote,setQuote]=useState('')
  const [verdict,setVerdict]=useState('met'),[reason,setReason]=useState(''),[conflictFree,setConflictFree]=useState(false)
  const material=materials.find(item=>item.id===source)
  return <details className="utility-disclosure"><summary>{t('准备待签领域评议')}</summary>
    <form className="mechanism-editor" onSubmit={event=>{event.preventDefault();save({reviewer_id:reviewer,source_id:source,locator,quote,
      verdict,reason,conflict_free:conflictFree})}}>
      <div className="form-grid"><label className="field"><span>{t('选择签署者')}</span><select value={reviewer} onChange={e=>setReviewer(e.target.value)}>
        <option value="">{t('选择签署者')}</option>{data.reviewers.filter(item=>!item.revoked).map(item=><option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
        <label className="field"><span>{t('判定')}</span><select value={verdict} onChange={e=>setVerdict(e.target.value)}><option value="met">{t('满足')}</option><option value="not_met">{t('不满足')}</option></select></label></div>
      <label className="field"><span>{t('来源材料')}</span><select value={source} onChange={e=>{setSource(e.target.value);setLocator('');setQuote('')}}>
        <option value="">{t('选择材料')}</option>{materials.filter(item=>!['synthetic_demo','bibliographic_metadata'].includes(item.nature)).map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="field"><span>{t('原文位置')}</span><select value={locator} onChange={e=>setLocator(e.target.value)}><option value="">{t('选择位置')}</option>{material?.pages.map(item=><option key={item.locator}>{item.locator}</option>)}</select></label>
      {locator&&<details className="utility-disclosure"><summary>{t('查看所选位置原文')}</summary><blockquote>{material?.pages.find(item=>item.locator===locator)?.text}</blockquote></details>}
      <label className="field"><span>{t('原文引文')}</span><textarea rows={2} value={quote} onChange={e=>setQuote(e.target.value)}/></label>
      <label className="field"><span>{t('领域评议理由')}</span><textarea rows={2} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <label className="checkbox-label"><input type="checkbox" checked={conflictFree} onChange={e=>setConflictFree(e.target.checked)}/><span>{t('评议者在待签文档中声明无相关利益冲突。')}</span></label>
      <button className="button secondary small" disabled={busy||!reviewer||!source||!locator||quote.trim().length<8||reason.trim().length<8}>{t('生成待签文档')}</button>
    </form></details>
}

function ReviewHistory({reviews,editable,busy,save}:{reviews:Review[];editable:boolean;busy:boolean;save:(body:unknown)=>void}) {
  const [signatures,setSignatures]=useState<Record<string,string>>({})
  if(!reviews.length)return null
  return <details className="utility-disclosure"><summary>{t('领域评议记录')} · {reviews.length}</summary>
    {reviews.map(item=><div className="mapping-detail" key={item.id}>
      <strong>{item.reviewer_name} · {t(item.signed?'签名已录入':'待签')}</strong><p>{item.payload.reason}</p>
      <small>{t(states[item.payload.verdict])}{item.revoked_reviewer&&<> · {t('已撤销')}</>}
        {!item.current_scope&&<> · {t('对应旧版或已排除证据')}</>}</small>
      <div className="run-actions"><button type="button" className="button ghost small" onClick={()=>downloadReview(item)}>{t('下载签署文档')}</button></div>
      {editable&&item.current_scope&&!item.signed&&!item.revoked_reviewer&&<>
        <label className="field"><span>{t('Ed25519 签名')}</span><input value={signatures[item.id]||''} onChange={e=>setSignatures({...signatures,[item.id]:e.target.value})}/></label>
        <button type="button" className="button secondary small" disabled={busy||!/^[a-fA-F0-9]{128}$/.test((signatures[item.id]||'').trim())}
          onClick={()=>save({request_id:item.id,signature:signatures[item.id].trim()})}>{t('校验并登记签名')}</button>
      </>}
    </div>)}
  </details>
}

function GrantEditor({data,editable,busy,effort,grant,revoke}:{data:Authority;editable:boolean;busy:boolean;effort?:number;
  grant:(body:unknown)=>void;revoke:(id:string,reason:string)=>void}) {
  const [hours,setHours]=useState(''),[days,setDays]=useState('1'),[reason,setReason]=useState(''),[confirmed,setConfirmed]=useState(false)
  const canGrant=editable&&data.selected&&data.summary.DN07==='met'&&!!effort&&!!data.scope&&Object.values(data.scope.formal_rules).every(value=>value==='met')&&!data.summary.manual_validation
  if(!canGrant&&!data.authorizations.length)return null
  return <details className="utility-disclosure"><summary>{t('人工验证授权记录')}</summary>
    {data.authorizations.map(item=><div className="mapping-detail" key={item.id}><strong>{t('{0} 小时上限',[item.maximum_hours])} · {new Date(item.expires*1000).toLocaleString()}</strong>
      <p>{item.stop_rule}</p><p>{item.reason}</p>
      {editable&&!item.revoked&&<><label className="field"><span>{t('撤销理由')}</span><input value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <button type="button" className="button ghost small" disabled={busy||reason.trim().length<4} onClick={()=>revoke(item.id,reason)}>{t('撤销人工验证授权')}</button></>}
    </div>)}
    {canGrant&&<form className="mechanism-editor" onSubmit={event=>{event.preventDefault();grant({expected_scope:data.summary.scope_sha256,
      maximum_hours:Number(hours),valid_for_days:Number(days),reason,confirm_manual_validation:confirmed})}}>
      <div className="form-grid"><label className="field"><span>{t('授权小时上限')}</span><input type="number" min="0.01" max={effort} step="any" value={hours} onChange={e=>setHours(e.target.value)}/></label>
        <label className="field"><span>{t('授权有效天数')}</span><input type="number" min={1} max={365} step={1} value={days} onChange={e=>setDays(e.target.value)}/></label></div>
      <label className="field"><span>{t('授权理由')}</span><input value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/><span>{t('我授权在冻结方案及停止线内开展人工验证。')}</span></label>
      <button className="button primary small" disabled={busy||!confirmed||reason.trim().length<8||Number(hours)<=0}>{t('发放人工验证授权')}</button>
    </form>}
  </details>
}
