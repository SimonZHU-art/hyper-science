import {useEffect, useState} from 'react'
import {post, request} from '../api'
import {Badge, Icon, Notice} from '../components'
import {t} from '../locale'
import {date} from '../shared'
import type {ApplicabilityCondition,Source} from '../types'
import {ConditionFields} from './ConditionFields'

const kinds: Record<string, string> = {
  mechanism: '机制', model: '数学模型', empirical_rule: '经验规律', process: '过程模式', heuristic: '启发法',
}
const systems: Record<string, string> = {
  artificial_computation: '人工计算系统', biological_system: '生物系统', ecosystem: '生态系统',
  physical_engineering: '工程系统', chemical_material: '化学与材料', social_organization: '社会组织',
  mathematical_formal: '数学形式系统', other: '其他系统',
}
const roles: Record<string, string> = {
  structure: '结构', component: '组成部分', process: '过程', state: '状态', parameter: '参数', observable: '观测量', unknown: '待辨别',
}
const directions: Record<string,string> = {promotes: '促进', inhibits: '抑制', associates: '关联', unknown: '方向待核'}
const states: Record<string,string> = {draft: '未核验草案', verified: '研究者已核验', withdrawn: '已撤回', merged: '已并入其他机制卡'}

type Entity = {entity_id: string; label: string; role_type: string}
type Relation = {relation_id: string; from_entity_id: string; to_entity_id: string; direction: string}
type MechanismContent = {
  kind: string; title: string; mechanism: string; system_kind: string; entities: Entity[]; relations: Relation[];
  assumptions: string[]; conditions: string[]; failures: string[]; units: Record<string,string>; scale: string
  requirements?: ApplicabilityCondition[]; verification_effort?: 'standard'|'specialized'|'unknown'
}
type Card = {
  id: string; project_id: string; version: number; state: string; shared: boolean; source_excluded?: boolean;
  allow_external_use?: boolean;
  reason: string; created: number; content: MechanismContent;
  sources: {key: string; title?: string; url?: string; kind: string; locator: string; quote: string}[]
}
const defaults: MechanismContent = {
  kind: 'mechanism', title: '', mechanism: '', system_kind: 'other', scale: '',
  entities: [{entity_id: 'E1', label: '', role_type: 'unknown'}, {entity_id: 'E2', label: '', role_type: 'unknown'}],
  relations: [{relation_id: 'R1', from_entity_id: 'E1', to_entity_id: 'E2', direction: 'unknown'}],
  assumptions: [], conditions: [], failures: [], units: {},
}
const listFields = {assumptions: '假设', conditions: '成立条件', failures: '失效条件'} as const
const splitLines = (text: string) => text.split('\n').map(line => line.trim()).filter(Boolean)
const labels = (items: Record<string,string>) => Object.entries(items).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)
const nextId = (prefix: string, ids: string[]) => {
  let number = 1
  while (ids.includes(prefix + number)) number++
  return prefix + number
}

function MechanismEditor({initial, onSave, onCancel, sources, busy}: {
  initial?: MechanismContent; onSave: (content: MechanismContent, source?: {source_id:string; locator:string; quote:string}, reason?: string) => void;
  onCancel: () => void; sources: Source[]; busy: boolean
}) {
  const [draft, setDraft] = useState(initial || defaults)
  const [lineText, setLineText] = useState({
    assumptions: draft.assumptions.join('\n'), conditions: draft.conditions.join('\n'), failures: draft.failures.join('\n'),
  })
  const [sourceId, setSourceId] = useState('')
  const [locator, setLocator] = useState('')
  const [quote, setQuote] = useState('')
  const [reason, setReason] = useState('')
  const source = sources.find(item => item.id === sourceId)
  return <form className="mechanism-editor" onSubmit={event => {
    event.preventDefault()
    onSave({...draft, assumptions: splitLines(lineText.assumptions), conditions: splitLines(lineText.conditions),
      failures: splitLines(lineText.failures)}, initial ? undefined : {source_id: sourceId, quote: quote.trim(), locator}, reason)
  }}>
    <label className="field"><span>{t("机制卡名称")}</span><input value={draft.title} minLength={2} maxLength={180} required
      onChange={event => setDraft({...draft, title:event.target.value})}/></label>
    <div className="form-grid">
      <label className="field"><span>{t("机制卡类型")}</span><select value={draft.kind} onChange={e => setDraft({...draft, kind:e.target.value})}>{labels(kinds)}</select></label>
      <label className="field"><span>{t("来源系统类型")}</span><select value={draft.system_kind} onChange={e => setDraft({...draft, system_kind:e.target.value})}>{labels(systems)}</select></label>
    </div>
    <label className="field"><span>{t("机制说明")}</span><textarea value={draft.mechanism} rows={3} minLength={4} maxLength={2000}
      onChange={e => setDraft({...draft, mechanism:e.target.value})} required/></label>
    <label className="field"><span>{t("适用尺度")}</span><input value={draft.scale} maxLength={280} onChange={e => setDraft({...draft, scale:e.target.value})}/></label>
    <ConditionFields mechanism conditions={draft.requirements||[]} onChange={requirements=>setDraft({...draft,requirements})}/>
    <label className="field"><span>{t('预计验证代价')}</span><select value={draft.verification_effort||'unknown'}
      onChange={e=>setDraft({...draft,verification_effort:e.target.value as MechanismContent['verification_effort']})}>
      <option value="unknown">{t('待明确')}</option><option value="standard">{t('常规资源可验证')}</option><option value="specialized">{t('需要专用资源')}</option>
    </select></label>
    <fieldset><legend>{t("机制实体与单位")}</legend>
      {draft.entities.map((item, index) => <div className="mechanism-editor-row" key={item.entity_id}>
        <label className="field"><span>{item.entity_id} · {t("实体名称")}</span><input value={item.label} minLength={2} maxLength={250} required
          onChange={e => setDraft({...draft, entities:draft.entities.map((x,i) => i === index ? {...x, label:e.target.value} : x)})}/></label>
        <label className="field"><span>{t("角色类型")}</span><select value={item.role_type}
          onChange={e => setDraft({...draft, entities:draft.entities.map((x,i) => i === index ? {...x, role_type:e.target.value} : x)})}>{labels(roles)}</select></label>
        <label className="field"><span>{t("单位")}</span><input value={draft.units[item.entity_id] || ''} onChange={e => {
          const units = {...draft.units}
          if (e.target.value.trim()) units[item.entity_id] = e.target.value
          else delete units[item.entity_id]
          setDraft({...draft,units})
        }}/></label>
        <button type="button" className="button ghost small" disabled={draft.entities.length <= 2 ||
          draft.relations.some(row => row.from_entity_id === item.entity_id || row.to_entity_id === item.entity_id)}
          onClick={() => {
            const units = {...draft.units}
            delete units[item.entity_id]
            setDraft({...draft, units, entities:draft.entities.filter(x => x !== item)})
          }}>{t("移除")}</button>
      </div>)}
      <button type="button" className="button secondary small" disabled={draft.entities.length >= 12}
        onClick={() => setDraft({...draft,entities:[...draft.entities,{entity_id:nextId('E',draft.entities.map(x=>x.entity_id)),label:'',role_type:'unknown'}]})}>{t("添加实体")}</button>
    </fieldset>
    <fieldset><legend>{t("作用关系")}</legend>
      {draft.relations.map(relation => {
        function update(key: 'from_entity_id'|'to_entity_id'|'direction', value: string) {
          setDraft({...draft, relations:draft.relations.map(item => item === relation ? {...item,[key]:value} : item)})
        }
        const endpoints = draft.entities.map(item => <option key={item.entity_id} value={item.entity_id}>{item.label || item.entity_id}</option>)
        return <div className="mechanism-editor-row" key={relation.relation_id}>
          <label className="field"><span>{t("关系起点")}</span><select value={relation.from_entity_id} onChange={e => update('from_entity_id',e.target.value)}>{endpoints}</select></label>
          <label className="field"><span>{t("关系终点")}</span><select value={relation.to_entity_id} onChange={e => update('to_entity_id',e.target.value)}>{endpoints}</select></label>
          <label className="field"><span>{t("作用方向")}</span><select value={relation.direction} onChange={e => update('direction',e.target.value)}>{labels(directions)}</select></label>
          <button type="button" className="button ghost small" disabled={draft.relations.length <= 1}
            onClick={() => setDraft({...draft,relations:draft.relations.filter(item => item !== relation)})}>{t("移除")}</button>
        </div>
      })}
      <button type="button" className="button secondary small" disabled={draft.relations.length >= 12}
        onClick={() => setDraft({...draft, relations:[...draft.relations, {
          relation_id:nextId('R',draft.relations.map(x=>x.relation_id)),from_entity_id:draft.entities[0].entity_id,
          to_entity_id:draft.entities[1].entity_id,direction:'unknown',
        }]})}>{t("添加关系")}</button>
    </fieldset>
    {Object.entries(listFields).map(([field, label]) => <label className="field" key={field}><span>{t(label)} · {t("每行一项")}</span>
      <textarea rows={2} value={lineText[field as keyof typeof listFields]} required={field !== 'assumptions'}
        onChange={e => setLineText({...lineText,[field]:e.target.value})}/></label>)}
    {initial ? <label className="field"><span>{t("修订理由")}</span><textarea rows={2} minLength={2} value={reason}
      onChange={e => setReason(e.target.value)} required/></label>
      : <>
        <label className="field"><span>{t("选择来源材料")}</span><select value={sourceId} onChange={e => {setSourceId(e.target.value); setLocator('')}} required>
          <option value="">{t("请选择材料")}</option>
          {sources.filter(item => item.pages.some(page => page.text.trim())).map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>
        <label className="field"><span>{t("原文位置")}</span><select value={locator} onChange={e => setLocator(e.target.value)} required>
          <option value="">{t("请选择位置")}</option>
          {source?.pages.filter(page => page.text.trim()).map(page => <option key={page.locator}>{page.locator}</option>)}
        </select></label>
        {locator && <details className="utility-disclosure"><summary>{t("查看所选位置原文")}</summary>
          <blockquote>{source?.pages.find(item => item.locator === locator)?.text}</blockquote></details>}
        <label className="field"><span>{t("原文引句")}</span><textarea value={quote} rows={2} required minLength={2} maxLength={4000}
          onChange={event => setQuote(event.target.value)}/></label>
      </>}
    <div className="run-actions">
      <button type="button" className="button ghost small" onClick={onCancel}>{t("取消")}</button>
      <button type="submit" className="button primary small" disabled={busy}>{t("保存机制草案")}</button>
    </div>
  </form>
}

export function CaptureMechanismButton({project, run, id}: {project: string; run: string; id: string}) {
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  async function capture() {
    setBusy(true)
    setError('')
    try {
      await post(`/projects/${project}/discoveries/${run}/mechanisms/${id}/card`)
      setSaved(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : t("机制卡保存失败"))
    } finally {
      setBusy(false)
    }
  }
  return <div className="mechanism-capture">
    {error && <small role="alert">{error}</small>}
    {saved ? <small role="status">{t("已存入机制卡库")}</small> :
      <button className="text-button" disabled={busy} onClick={() => void capture()}>
        <Icon name="archive" size={15}/>{t("存为机制卡")}
      </button>}
  </div>
}

export function MechanismLibrary({project, sources, onOpenSource,onChanged}: {
  project:string;sources:Source[];onOpenSource:(source:Source)=>void;onChanged:()=>Promise<unknown>;
}) {
  const path = `/projects/${project}/mechanism-cards`
  const [cards, setCards] = useState<Card[]>()
  const [selected, setSelected] = useState('')
  const [mode, setMode] = useState<'view'|'new'|'revise'>('view')
  const [reason, setReason] = useState('')
  const [shared, setShared] = useState<boolean>()
  const [external, setExternal] = useState<boolean>()
  const [mergeId, setMergeId] = useState('')
  const [history, setHistory] = useState<Card[]>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const card = cards?.find(item => item.id === selected) || cards?.[0]
  const own = card?.project_id === project
  useEffect(() => {
    const controller = new AbortController()
    request<Card[]>(path, {signal:controller.signal}).then(setCards, e => {
      if (!controller.signal.aborted) setError(e.message)
    })
    return () => controller.abort()
  }, [path])

  async function mutate(url: string, body?: unknown) {
    setBusy(true)
    setError('')
    try {
      const result: Card = await post(url, body)
      setCards(await request(path))
      setSelected(result.id)
      setMode('view')
      setReason('')
      setShared(undefined)
      setExternal(undefined)
      setMergeId('')
      setHistory(undefined)
      await onChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : t("机制卡保存失败"))
    } finally {
      setBusy(false)
    }
  }
  function select(id: string) {
    setSelected(id); setHistory(undefined); setMode('view'); setError(''); setReason(''); setShared(undefined); setExternal(undefined); setMergeId('')
  }
  return <div className="mechanism-library">
    <div className="drawer-section-title">
      <h3>{t("机制卡库")}</h3>
      <button className="button secondary small" onClick={() => setMode('new')}>{t("从本机材料建卡")}</button>
    </div>
    {error && <Notice tone="warning">{error}</Notice>}
    {mode !== 'view' ? <MechanismEditor key={mode === 'new' ? 'new' : card?.id}
      initial={mode === 'revise' ? card?.content : undefined} onCancel={() => setMode('view')} sources={sources} busy={busy}
      onSave={(content, anchor, note) => {
        if (anchor) void mutate(path, {...anchor,content})
        else if (card) void mutate(`${path}/${card.id}/versions`, {action:'revise', expected_version:card.version, reason:note, content})
      }}/> : <>
      {!cards && !error && <p role="status">{t("正在读取机制卡…")}</p>}
      {cards?.length === 0 && <p className="muted">{t("可以从探索结果保存来源机制，或引用本机材料建卡。")}</p>}
      {!!cards?.length && <label className="field"><span>{t("选择机制卡")}</span><select value={card?.id || ''} onChange={e => select(e.target.value)}>
        {cards.map(item => <option key={item.id} value={item.id}>{item.content.title} · {t(states[item.state])}</option>)}
      </select></label>}
      {card && <article className="panel mechanism-library-card">
        <Badge tone={card.state === 'verified' ? 'teal' : 'amber'}>{t(states[card.state])} · v{card.version}</Badge>
        <h4>{card.content.title}</h4>
        <p>{card.content.mechanism}</p>
        <small>{t(kinds[card.content.kind])} · {t(systems[card.content.system_kind])}</small>
        {card.source_excluded && <Notice tone="warning">{t("机制卡关联的证据已排除")}</Notice>}
        <details className="utility-disclosure"><summary>{t("查看来源和关系")}</summary>
          <ul>{card.content.relations.map(item => {
            const label = (id: string) => card.content.entities.find(entity => entity.entity_id === id)?.label || id
            return <li key={item.relation_id}>{label(item.from_entity_id)} → {label(item.to_entity_id)} · {t(directions[item.direction])}</li>
          })}</ul>
          {card.sources.map(source => <blockquote key={source.key + source.locator + source.quote}>
            {source.url && <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>}
            <p>{source.quote}</p>
          </blockquote>)}
        </details>
        <FailedTransfers key={'failures:'+card.id+':'+card.version} path={`${path}/${card.id}/failed-transfers`}
          onOpenSource={id=>{const source=sources.find(item=>item.id===id);if(source)onOpenSource(source)}}/>
        {own&&<MechanismLinksPanel key={'links:'+card.id+':'+card.version} card={card} cards={cards||[]}
          path={`${path}/${card.id}/links`} onChanged={onChanged}/>}
        {own && <div className="mechanism-editor">
          <div className="run-actions">
            {card.state !== 'merged' && <button className="button secondary small" onClick={() => setMode('revise')}>{t("修订机制卡")}</button>}
            <button className="button ghost small" onClick={async () => {
              try {setHistory(await request(`${path}/${card.id}/versions`))}
              catch (e) {setError(e instanceof Error ? e.message : t("机制卡读取失败"))}
            }}>{t("查看机制卡历史")}</button>
          </div>
          {history?.map(version => <details className="utility-disclosure" key={version.version}>
            <summary>v{version.version} · {t(states[version.state])} · {date(version.created)}</summary>
            <p>{version.content.title} · {version.content.mechanism}</p>
            <p>{version.reason}</p>
          </details>)}
          {['draft','verified'].includes(card.state) && <>
            <label className="field"><span>{t("核验、撤回或合并理由")}</span><textarea value={reason} rows={2}
              onChange={e => setReason(e.target.value)}/></label>
            {card.sources.every(item => item.kind === 'public') && <><label className="checkbox-label">
              <input type="checkbox" checked={shared??card.shared} onChange={e => setShared(e.target.checked)}/>
              <span>{t("允许在此本机工作区的其他课题复用已核验公开来源卡")}</span>
            </label><label className="checkbox-label">
              <input type="checkbox" checked={external??!!card.allow_external_use} onChange={e=>setExternal(e.target.checked)}/>
              <span>{t('允许主动发现将修订后的公开机制描述发给所选模型')}</span>
            </label></>}
            <div className="run-actions">
              <button className="button primary small" disabled={busy || reason.trim().length < 2 || card.source_excluded}
                onClick={() => void mutate(`${path}/${card.id}/versions`, {
                  action:'verify', reason, expected_version:card.version, share_workspace:shared??card.shared,
                  allow_external_use:external??!!card.allow_external_use,
                })}>{t("记录研究者核验")}</button>
              <button className="button ghost small" disabled={busy || reason.trim().length < 2}
                onClick={() => void mutate(`${path}/${card.id}/versions`, {
                  action:'withdraw', reason, expected_version:card.version,
                })}>{t("撤回机制卡")}</button>
            </div>
            {card.state === 'verified' && <div className="run-actions">
              <label className="field"><span>{t("并入当前卡的同义机制")}</span><select value={mergeId} onChange={e => setMergeId(e.target.value)}>
                <option value="">{t("选择另一张机制卡")}</option>
                {cards?.filter(item => item.project_id === project && item.state === 'verified' && item.id !== card.id)
                  .map(item => <option value={item.id} key={item.id}>{item.content.title}</option>)}
              </select></label>
              <button className="button secondary small" disabled={busy || !mergeId || reason.trim().length < 2}
                onClick={() => {
                  const duplicate = cards?.find(item => item.id === mergeId)
                  if (duplicate) void mutate(`${path}/${card.id}/merge`, {
                    source_card_id:duplicate.id, source_version:duplicate.version, target_version:card.version, reason,
                  })
                }}>{t("合并机制卡")}</button>
            </div>}
          </>}
        </div>}
      </article>}
    </>}
  </div>
}

type LinkCard={id:string;version:number;graph:MechanismContent;anchors:{title:string;url:string;quote:string;locator:string}[]}
type SavedLink={id:string;left:LinkCard;right:LinkCard;state:string;scope:string;reason:string;
  role_map:Record<string,string>;retire_reason?:string|null};
const linkLabels:Record<string,string>={active:'关联生效',retired:'关联已撤回',card_changed:'卡片换版，关联待复核',
  evidence_excluded:'关联依据已排除'};
const linkable=(card:Card)=>card.state==='verified'&&!card.source_excluded&&card.sources.some(source=>source.kind==='public')

function MechanismLinksPanel({path,card,cards,onChanged}:{
  path:string;card:Card;cards:Card[];onChanged:()=>Promise<unknown>;
}) {
  const [records,setRecords]=useState<SavedLink[]>()
  const [peerId,setPeerId]=useState('')
  const [roleMap,setRoleMap]=useState<Record<string,string>>({})
  const [scope,setScope]=useState(''),[reason,setReason]=useState('')
  const [retire,setRetire]=useState<Record<string,string>>({})
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const peers=cards.filter(item=>item.id!==card.id&&item.project_id===card.project_id&&linkable(item))
  const peer=peers.find(item=>item.id===peerId)
  const choices=Object.values(roleMap).filter(Boolean)
  const complete=!!peer&&choices.length===card.content.entities.length&&choices.length===peer.content.entities.length&&
    new Set(choices).size===choices.length
  async function load(endpoint=path,body?:unknown) {
    setBusy(true);setError('')
    try {
      setRecords(body?await post(endpoint,body):await request(endpoint))
      if(body){
        setPeerId('');setRoleMap({});setReason('');setScope('');setRetire({})
        await onChanged()
      }
    } catch(failure) {
      setError(failure instanceof Error?failure.message:t('无法读取或保存机制关联'))
    } finally {setBusy(false)}
  }
  return <details className="utility-disclosure" onToggle={event=>{
    if(event.currentTarget.open&&!records&&!busy)void load()
  }}>
    <summary>{t('跨文献机制关联')}</summary>
    <div className="disclosure-content">
      {error&&<Notice tone="warning">{error}</Notice>}
      {busy&&!records&&<p role="status">{t('正在读取机制关联…')}</p>}
      {records?.length===0&&<p className="muted">{t('此卡片暂无跨文献关联。')}</p>}
      {records?.map(row=><div className="mapping-detail" key={row.id}>
        <strong>{row.left.graph.title} ↔ {row.right.graph.title}</strong>
        <p><Badge tone={row.state==='active'?'teal':'amber'}>{t(linkLabels[row.state]||row.state)}</Badge></p>
        <p>{t('登记的共通条件')} · {row.scope}</p><p>{row.reason}</p>
        <details className="utility-disclosure">
          <summary>{t('查看关联证据与角色')}</summary>
          <ul>{Object.entries(row.role_map).map(([left,right])=><li key={left}>
            {row.left.graph.entities.find(item=>item.entity_id===left)?.label} ↔ {row.right.graph.entities.find(item=>item.entity_id===right)?.label}
          </li>)}</ul>
          {[row.left,row.right].map(item=><div key={item.id}>
            <small>{item.graph.title} · v{item.version}</small>
            {item.anchors.map(anchor=><blockquote key={anchor.url+anchor.quote}>
              <a href={anchor.url} target="_blank" rel="noreferrer">{anchor.title}</a>
              <p>{anchor.quote}</p><small>{t(anchor.locator==='abstract'?'摘要定位':anchor.locator)}</small>
            </blockquote>)}
          </div>)}
        </details>
        {row.retire_reason&&<p>{row.retire_reason}</p>}
        {row.state!=='retired'&&<>
          <label className="field"><span>{t('撤回关联理由')}</span><input value={retire[row.id]||''}
            maxLength={1200} onChange={e=>setRetire({...retire,[row.id]:e.target.value})}/></label>
          <button type="button" className="button ghost small" disabled={busy||(retire[row.id]||'').trim().length<5}
            onClick={()=>void load(`${path}/${row.id}/retire`,{reason:retire[row.id]})}>{t('撤回关联')}</button>
        </>}
      </div>)}
      {records&&linkable(card)&&peers.length>0&&<form className="mechanism-editor" onSubmit={event=>{
        event.preventDefault()
        if(peer&&complete)void load(path,{card_version:card.version,peer_id:peer.id,peer_version:peer.version,
          role_map:roleMap,scope,reason})
      }}>
        <label className="field"><span>{t('要关联的公开来源卡')}</span><select value={peerId} onChange={e=>{
          setPeerId(e.target.value);setRoleMap({})
        }}>
          <option value="">{t('选择另一张机制卡')}</option>
          {peers.map(item=><option value={item.id} key={item.id}>{item.content.title} · v{item.version}</option>)}
        </select></label>
        {peer&&<>
          {card.content.entities.map(entity=><label className="field" key={entity.entity_id}>
            <span>{t('“{0}”的对应角色',[entity.label])}</span>
            <select required value={roleMap[entity.entity_id]||''} onChange={e=>setRoleMap({...roleMap,[entity.entity_id]:e.target.value})}>
              <option value="">{t('请选择')}</option>
              {peer.content.entities.filter(item=>item.role_type===entity.role_type&&item.role_type!=='unknown')
                .map(item=><option value={item.entity_id} key={item.entity_id}>{item.label} · {t(roles[item.role_type])}</option>)}
            </select></label>)}
          <label className="field"><span>{t('登记的共通条件')}</span><textarea value={scope} rows={2} maxLength={1200}
            onChange={e=>setScope(e.target.value)}/></label>
          <label className="field"><span>{t('两条来源支持关联的理由')}</span><textarea value={reason} rows={2}
            maxLength={1200} onChange={e=>setReason(e.target.value)}/></label>
          <button className="button secondary small" disabled={busy||!complete||scope.trim().length<5||reason.trim().length<5}>
            {t('保存机制关联')}
          </button>
        </>}
      </form>}
    </div>
  </details>
}

type FailedTransfer={id:string;title:string;reason:string;conditions:string|Record<string,unknown>;created:number;
  mapping_version:number|null;card_version:number|null;revisit_when:string;source_excluded:boolean;locator:string|null;source_id:string|null}

function FailedTransfers({path,onOpenSource}:{path:string;onOpenSource:(id:string)=>void}) {
  const [records,setRecords]=useState<FailedTransfer[]>()
  const [error,setError]=useState(''),[busy,setBusy]=useState(false)
  async function load() {
    setBusy(true);setError('')
    try{setRecords(await request(path))}
    catch(failure){setError(failure instanceof Error?failure.message:t('无法读取失败迁移记录'))}
    finally{setBusy(false)}
  }
  return <details className="utility-disclosure" onToggle={event=>{if(event.currentTarget.open&&!records&&!busy)void load()}}>
    <summary>{t('本课题已记录的失败迁移')}{records&&<> · {records.length}</>}</summary>
    {error&&<Notice tone="warning">{error}</Notice>}
    {records?.length===0&&<p className="muted">{t('本课题还没有与此机制相关的实验负结果。')}</p>}
    {records?.map(row=><div className="mapping-detail" key={row.id}>
      <strong>{row.title} · {date(row.created)}</strong>
      <small>{row.mapping_version&&<>{t('映射版本 {0}',[row.mapping_version])} · </>}
        {row.card_version&&<>{t('机制卡版本 {0}',[row.card_version])} · </>}{row.locator}
        {row.source_excluded&&<> · {t('依据已排除，待重看')}</>}
      </small>
      <p>{row.reason}</p>
      {typeof row.conditions==='string'&&<p>{t('成立条件')} · {row.conditions}</p>}
      {row.revisit_when&&<p>{t('重看条件')} · {row.revisit_when}</p>}
      {row.source_id&&<button type="button" className="text-button" onClick={()=>onOpenSource(row.source_id!)}>{t('打开实验记录')}</button>}
    </div>)}
  </details>
}
