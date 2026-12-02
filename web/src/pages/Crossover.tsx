import {BoundaryResults} from './BoundaryConditions'
import {t} from '../locale'
import {useEffect,useState} from 'react'
import type {Candidate,Detail} from '../types'
import {request} from '../api'
import {Badge,Empty,Icon,Notice,SectionTitle} from '../components'
import {ActiveCandidateView,DiscoveryPanel} from './ActiveCrossover'
import type {DiscoveryBudget} from '../discoveryBudget'
import {DecisionBoard} from './DecisionBoard'
import {RevisitBoard} from './RevisitBoard'
import type {BranchLaunch} from './RevisitBoard'

interface CrossoverProps{detail:Detail;candidate?:Candidate;busy:boolean;model:any;defaults?:DiscoveryBudget;onSettings?:()=>void;onStart:(budget:Record<string,number>,taskId?:string)=>Promise<boolean>;onCancel:(id:string)=>void;onSaveDiscovery:(id:string)=>void;onSelect:(id:string)=>void;onDecision:(id:string,action:string,reason:string,revisitWhen?:string)=>void;onBack:()=>void;onAssist:()=>void
  selectedRound: string
  onRoundChange: (id: string) => void
  historicalCandidateId?: string
  onSelectHistoricalCandidate: (candidate: Candidate) => void
  onOpenHistoricalExperiment: (candidate: Candidate) => void
  onTransferChanged: () => Promise<unknown>
}
export function CrossoverPage(props:CrossoverProps){
  const [archive, setArchive] = useState<{id: string; round?: any; candidates?: Candidate[]; error?: string}>()
  const [branch, setBranch] = useState<BranchLaunch>()
  const {detail, selectedRound} = props
  const activeBranch=branch?.frameId===detail.frame.id?branch:undefined
  const projectId = detail.project.id
  const summary = detail.discovery_history?.find(item => item.id === selectedRound)
  const recent = detail.discoveries?.find(item => item.id === selectedRound)
    || (summary ? undefined : detail.discoveries?.[0])
  const viewed = summary || recent
  const historical = !!viewed && viewed.frame_id !== detail.frame.id
  const fetchRound = !!summary && !recent
  const fetchCandidates = historical && (fetchRound || !!recent?.result?.published_candidate_ids?.length)
  const archiveId = fetchRound || fetchCandidates ? viewed.id : ''

  useEffect(() => {
    if (!archiveId) return
    const controller = new AbortController()
    const path = `/projects/${projectId}/discoveries/${archiveId}`
    const options = {signal: controller.signal}
    Promise.all([
      fetchRound ? request(path, options) : undefined,
      fetchCandidates ? request<Candidate[]>(path + '/candidates', options) : undefined,
    ]).then(([round, candidates]) => {
        if (!controller.signal.aborted) setArchive({id: archiveId, round, candidates})
      }, error => {
        if (!controller.signal.aborted) setArchive({id: archiveId, error: error.message})
      })
    return () => controller.abort()
  }, [projectId, archiveId, fetchRound, fetchCandidates])

  const activeArchive = archiveId && archive?.id === archiveId ? archive : undefined
  const round = recent || activeArchive?.round
  const roundCandidates = fetchCandidates ? activeArchive?.candidates
    : round ? detail.candidates.filter(item => item.discovery_id === round.id) : []
  const preferredId = historical ? props.historicalCandidateId : props.candidate?.id
  const roundCandidate = roundCandidates?.find(item => item.id === preferredId) || roundCandidates?.[0]
  const legacyCandidate = !props.candidate?.discovery_id ? props.candidate : undefined
  const selectMapping = (id: string) => {
    if (historical) {
      const selected = roundCandidates?.find(item => item.id === id)
      if (selected) props.onSelectHistoricalCandidate(selected)
    } else props.onSelect(id)
    requestAnimationFrame(() => {
      const comparison = document.getElementById('migration-comparison')
      comparison?.focus({preventScroll: true})
      comparison?.scrollIntoView({block: 'start'})
    })
  }
  const active = historical || !!roundCandidate || (!legacyCandidate && detail.frame.kind === 'open_problem')
  const archiveLoading = !!archiveId && !activeArchive
  return <>
    <DiscoveryPanel key={activeBranch?.taskId||'default'} detail={detail} busy={props.busy} model={props.model}
      defaults={props.defaults} onSettings={props.onSettings} branch={activeBranch}
      onClearBranch={()=>setBranch(undefined)} onStart={async (budget,taskId)=>{
        const launched=await props.onStart(budget,taskId)
        if(launched&&taskId)setBranch(current=>current?.taskId===taskId?undefined:current)
        return launched
      }}
      onCancel={props.onCancel} onSave={props.onSaveDiscovery} onSelect={selectMapping}
      run={round} selectedRound={viewed?.id} roundCandidates={roundCandidates} roundError={activeArchive?.error}
      onRoundChange={props.onRoundChange}/>
    {(round?.result||!active&&detail.candidates.length>0)&&<DecisionBoard
      key={(round?.id||projectId)+String(round?.result?.published_candidate_ids?.length??detail.candidates.length)}
      project={projectId} round={round?.id} editable={!historical} onSelect={selectMapping}/>}
    <RevisitBoard key={detail.frame.id} project={projectId} candidate={roundCandidate||legacyCandidate} sources={detail.sources}
      currentFrame={detail.frame.id||''} rounds={detail.discovery_history||[]}
      onBranch={entry=>{setBranch(entry);requestAnimationFrame(()=>{
        const panel=document.getElementById('discovery-panel')
        panel?.focus({preventScroll:true})
        panel?.scrollIntoView({block:'start'})
      })}}
      onRound={id=>{props.onRoundChange(id);document.getElementById('discovery-panel')?.scrollIntoView({block:'start'})}}
      onChange={props.onTransferChanged} onOpen={async item=>{
      if(item.discovery_id&&item.frame_id!==detail.frame.id) {
        const records=await request<Candidate[]>(`/projects/${projectId}/discoveries/${item.discovery_id}/candidates`)
        const original=records.find(entry=>entry.id===item.candidate_id)
        if(original){props.onRoundChange(item.discovery_id);props.onSelectHistoricalCandidate(original)}
      } else {
        if(item.discovery_id)props.onRoundChange(item.discovery_id)
        props.onSelect(item.candidate_id)
      }
      requestAnimationFrame(()=>document.getElementById('migration-comparison')?.scrollIntoView({block:'start'}))
    }}/>
    <section id="migration-comparison" tabIndex={-1} aria-label={t("迁移映射比较")}>
      {historical && <Notice>{t("历史轮次 · 问题结构 v{0} · 只读", [summary?.frame_version ?? recent?.input.frame.version])}</Notice>}
      {archiveLoading && !fetchRound && <div role="status"><Notice>{t("正在读取历史候选…")}</Notice></div>}
      {activeArchive?.error && <Notice tone="warning">{activeArchive.error}</Notice>}
      {!archiveLoading && !activeArchive?.error && (active
        ? <ActiveCandidateView key={roundCandidate?.id || 'empty'} run={round} project={projectId} materials={detail.sources}
            allCandidates={detail.candidates} onTransferChanged={historical?undefined:props.onTransferChanged}
            candidate={roundCandidate} candidates={roundCandidates || []} onSelect={selectMapping}
            onDecision={!historical && roundCandidate ? (action, reason, revisitWhen) => props.onDecision(roundCandidate.id, action, reason, revisitWhen) : undefined}
            onOpenExperiment={historical && roundCandidate ? () => props.onOpenHistoricalExperiment(roundCandidate) : undefined}
            busy={props.busy}/>
        : <LegacyCrossoverPage {...props} candidate={legacyCandidate}
            onDecision={(action, reason) => {if (legacyCandidate) props.onDecision(legacyCandidate.id, action, reason)}}/>)}
    </section>
  </>
}

function Gate({title,body,state}:{title:string;body:string;state:string}){return <div className="gate"><span className={'gate-icon '+state}><Icon name={state==='met'?'check':state==='not_met'?'close':'clock'} size={15}/></span><div><strong>{title}</strong><small>{body}</small></div><Badge tone={state==='met'?'teal':'amber'}>{state==='met'?t("形式满足"):state==='not_met'?t("不满足"):t("待补证")}</Badge></div>}
function LegacyCrossoverPage({detail,candidate,onSelect,onDecision,onBack,busy,model,onAssist}:{detail:Detail;candidate?:Candidate;onSelect:(id:string)=>void;onDecision:(a:string,r:string)=>void;onBack:()=>void;busy:boolean;model:any;onAssist:()=>void}){
  const[reason,setReason]=useState(t("先用现有数据检验这一建模思路，保留专业有效性与真实增量的待评议状态。"))
  const[consent,setConsent]=useState(false)
  const latest=detail.events.find(e=>e.kind==='mapping.proposed'),gaps=latest?JSON.parse(latest.detail).gaps||[]:[]
  if(!candidate)return <><SectionTitle eyebrow="03 / CROSSOVER" title={t("比较值得验证的机制")} description={t("候选以结构对应和适用条件为依据；没有可靠候选时允许返回零个。")}/><div className="panel"><Empty title={detail.frame.confirmed?t("暂未找到当前规则包覆盖的候选"):t("先确认问题结构")} icon="layers"><p>{gaps[0]||t("请先完成问题结构，或补充领域、变量与关系。")}</p><button className="button primary" onClick={onBack}>{t("返回问题结构")}<Icon name="arrow" size={16}/></button></Empty></div></>
  const m=candidate.mechanism
  return <><SectionTitle eyebrow="03 / CROSSOVER" title={t("比较机制，决定值得验证的方向")} description={t("检查来源、逐项映射和失效条件。形式对应与科学有效性分开判断。")} action={<Badge>{detail.candidates.length}{t("个候选")}</Badge>}/>{model?.configured&&<div className="panel model-crossover-control"><div><strong>{t("让模型帮助质疑这些映射")}</strong><p>{t("只讨论已登记的机制与课题结构，不授予科学通过或执行权限。")}</p></div><div><label className="checkbox-label"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/><span>{t("同意发送课题结构与公开机制摘要；不包含上传材料。")}</span></label><button className="button secondary small" disabled={!consent||busy} onClick={onAssist}><Icon name="network" size={15}/>{t("用模型讨论映射")}</button></div></div>}<div className="candidate-tabs">{detail.candidates.map(c=><button className={c.id===candidate.id?'active':''} onClick={()=>onSelect(c.id)} key={c.id}><span>{c.source_relation==='cross_domain_candidate'?t("跨领域候选"):t("同领域参照")}</span><strong>{c.mechanism.title}</strong><small>{t(stateLabel[c.decision] || c.decision)}</small></button>)}</div><div className="crossover-layout"><div><div className="panel mechanism-card"><div className="mechanism-heading"><div><span className="eyebrow">MECHANISM / {m.domain.toUpperCase()}</span><h3>{m.title}</h3></div><Badge tone={candidate.gates.formal_status==='not_met'?'amber':'blue'}>{t(stateLabel[candidate.gates.formal_status] || candidate.gates.formal_status)}</Badge></div><div className="equation">{m.equation}</div><p>{m.summary}</p>{candidate.model_advice&&<div className="model-advice"><div><Badge tone="blue">{t("模型讨论 · 非独立专家证据")}</Badge><small>{candidate.model_advice.model}</small></div><h4>{t("为什么可能值得尝试")}</h4><p>{candidate.model_advice.mapping_rationale}</p><h4>{t("待检验假设")}</h4><p>{candidate.model_advice.hypothesis}</p><h4>{t("必须警惕的风险")}</h4><ul>{candidate.model_advice.key_risks.map(r=><li key={r}>{r}</li>)}</ul><Notice>{candidate.model_advice.novelty_caveat}</Notice></div>}<div className="mapping-title"><Icon name="network" size={18}/><strong>{t("来源机制如何对应到你的问题")}</strong></div><div className="mapping-table"><div className="mapping-header"><span>{t("来源变量")}</span><span/><span>{t("课题变量")}</span></div>{candidate.mapping.map(r=><div key={r.role}><span>{r.source_name}<small>{r.source_unit}</small></span><Icon name="arrow" size={17}/><span>{r.target_name}<small>{r.target_unit}</small></span></div>)}</div><div className="boundary-columns"><div><h4><span className="tiny-dot teal"/>{t("成立所需条件")}</h4><ul>{m.conditions.map((s:string)=><li key={s}>{s}</li>)}</ul></div><div><h4><span className="tiny-dot amber"/>{t("可能失效的情况")}</h4><ul>{m.failures.map((s:string)=><li key={s}>{s}</li>)}</ul></div></div><a className="source-reference" href={m.url} target="_blank" rel="noreferrer"><Icon name="file" size={17}/><span>{m.source_title}<small>{m.locator}{t("· 来源链接，非目标课题实证")}</small></span><Icon name="external" size={15}/></a></div>{candidate.condition_state&&<BoundaryResults version={candidate.condition_state.version} rules={candidate.condition_state.rules}/>}<div className="panel decision-card"><h3>{t("记录你的研究决定")}</h3><label className="field"><span>{t("为什么选择或暂存这个方向？")}</span><textarea rows={3} value={reason} onChange={e=>setReason(e.target.value)} minLength={2}/></label><div className="decision-actions"><button className="button ghost" disabled={busy||reason.length<2} onClick={()=>onDecision('reject',reason)}>{t("否决")}</button><button className="button ghost" disabled={busy||reason.length<2} onClick={()=>onDecision('park',reason)}>{t("暂存")}</button><button className="button primary" disabled={busy||reason.length<2||candidate.condition_state?.status==='not_met'} onClick={()=>onDecision('adopt',reason)}>{t("选择并设计验证")}<Icon name="arrow" size={17}/></button></div></div></div><aside><div className="panel gate-card"><span className="eyebrow">THREE FILTERS</span><h3>{t("先过门槛，再做取舍")}</h3><Gate title={t("结构对应")} body={t("角色、作用方向与单位形式")} state={candidate.gates.results.DN02==='met'&&candidate.gates.results.DN03==='met'?'met':'not_met'}/><Gate title={t("能够验证")} body={t("可用数据、对照与明确失败线")} state="unknown"/><Gate title={t("相对已有工作的增量")} body={t("与同领域方法、最近工作比较")} state="unknown"/><Notice>{t("当前候选仍待专业评议。后续运行仅检查当前数据与模型的一致性。")}</Notice></div><div className="side-note"><Icon name="repeat" size={18}/><p>{candidate.increment.statement}</p></div></aside></div></>
}

import {stateLabel} from '../shared'
