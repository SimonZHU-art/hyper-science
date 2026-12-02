import {t} from '../locale'
import {useState} from 'react'
import type {ReactNode} from 'react'
import type {Candidate,Detail,Source} from '../types'
import {Badge,Icon,Notice,SectionTitle} from '../components'
import {date,retryMessage,stateLabel} from '../shared'
import {NativeMechanisms} from './NativeMechanisms'
import {fieldName} from '../discipline'
import {defaultBudget, validBudget} from '../discoveryBudget'
import type {DiscoveryBudget} from '../discoveryBudget'
import {BudgetFields} from './BudgetFields'
import {EvidenceReview} from './EvidenceReview'
import {RecallReport} from './RecallReport'
import {TransferWorkspace} from './TransferWorkspace'
import {PriorWork} from './PriorWork'
import {StudyPlan} from './StudyPlan'
import {TrialPanel} from './TrialPanel'
import {AuthorityReview} from './AuthorityReview'
import {DecisionReceipt} from './DecisionBoard'
import {BranchContext,RecordedConditions} from './RevisitBoard'
import type {BranchLaunch} from './RevisitBoard'

const stages:Record<string,string>={discipline_catalog:'读取学科目录',discipline_catalog_recorded:'学科目录已保存',extract_native_mechanisms:'独立提取外学科原生机制',extract_native_mechanisms_recorded:'原生机制已保存',source_query_blocked:'已阻止混入目标词的来源检索',queued:'等待执行',running:'进行中',abstract_and_route:'抽象问题与规划检索',abstract_and_route_recorded:'检索路线已保存',retrieving:'检索公开来源',retrieval_recorded:'来源已保存',extract_and_map:'提取机制与建立映射',extract_and_map_recorded:'迁移提案已保存',challenge_and_overlap:'复查已有工作与反向质疑',challenge_and_overlap_recorded:'质疑记录已保存',judgment_review:'检查证据与判断边界',completed:'发现已完成',failed:'本次未完成',cancelled:'已取消',stale:'问题已更新，保留历史发现',interrupted:'服务中断，未重复调用'}

const stopLabels:Record<string,string>={model_call_budget_reached:'达到模型调用上限',mapping_budget_reached:'达到深入评估方向上限',mechanism_pool_budget_reached:'达到机制池上限',query_budget_reached:'达到检索次数上限',source_budget_reached:'达到文献记录上限',exploration_round_budget_reached:'达到探索轮数上限',comparison_set_ready:'当前映射已有供比较的材料，科学有效性仍待核查',no_new_search_plan:'本轮未提出新的检索路线',external_or_contract_failure:'后续外部调用或输出格式未完成'}
stopLabels.evidence_or_decision_changed = '已按证据与研究决定更新候选'
stopLabels.local_materials_only = '外部服务不可达，已定位本机材料'
Object.assign(stages,{mechanism_pool_updated:'机制池已更新',mapping_batch_recorded:'本批映射评估已保存',repair_native_graph:'修复来源机制引用完整性',repair_started:'修复格式与引用完整性',repair_mapping:'补全实体映射',repair_json:'修复输出格式',repair_recorded:'修复记录已保存',plan_expansion:'根据缺口规划追加探索',expansion_planned:'追加检索路线已保存',exploration_round_recorded:'本阶段探索已保存'})
stages.mapping_skeletons_recorded='来源图骨架已生成'
stages.mapping_batch_recovered='本批有效映射已恢复'
stages.mechanism_recall_recorded='已检查核验机制卡'
stages.mapping_recall_ranked='已完成跨领域机制排序'
stages.local_materials_retrieved='已定位本机材料'

const explorationMilestones: Record<string, number> = {
  abstract_and_route_recorded: 1,
  retrieving: 1,
  retrieval_recorded: 1,
  mapping_skeletons_recorded: 2,
  extract_and_map: 2,
  mapping_batch_recorded: 2,
  judgment_review: 3,
}
const explorationMilestoneCount = 4

function explorationProgress(run: {state: string; stage: string; checkpoints?: {stage: string}[]}) {
  if (run.state === 'completed' || run.state === 'stale') return explorationMilestoneCount
  // Follow-up searches revisit earlier stages. Keep the furthest saved milestone.
  return (run.checkpoints ?? []).reduce(
    (furthest, step) => Math.max(furthest, explorationMilestones[step.stage] ?? 0),
    explorationMilestones[run.stage] ?? 0,
  )
}

const roleLabels: Record<string,string> = {structure:'结构',component:'组成部分',process:'过程',state:'状态',parameter:'参数',observable:'观测量',unknown:'待辨别'}
const typeLabels: Record<string,string> = {compatible:'角色类型兼容',unresolved:'角色类型待核',bridge_required:'跨类型对应待解释',bridge_proposed:'跨类型假设待验证'}

const routeLabels: Record<string, string> = {
  baseline: '已有方法', challenge: '竞争解释', source: '外学科来源', prior_art: '已有工作复查',
}
type DiscoveryProps = {
  detail: Detail; busy: boolean; model?: {configured?: boolean}; defaults?: DiscoveryBudget;
  onSettings?: () => void;
  run?: any; selectedRound?: string; roundCandidates?: Candidate[]; roundError?: string; onRoundChange: (id: string) => void;
  branch?:BranchLaunch;onClearBranch:()=>void;
  onStart: (budget: Record<string, number>,taskId?:string) => Promise<boolean>;
  onCancel: (id: string) => void; onSave: (id: string) => void; onSelect: (id: string) => void;
}

export function DiscoveryPanel({detail, busy, model, defaults, onSettings, run, selectedRound, roundCandidates, roundError,
  branch,onClearBranch,onRoundChange,onStart,onCancel,onSave,onSelect}: DiscoveryProps) {
  const [consent, setConsent] = useState(false)
  const [setupOpen, setSetupOpen] = useState(!!branch)
  const [budget, setBudget] = useState({...defaultBudget,...defaults})
  const runs = detail.discoveries || []
  const roundChoices = detail.discovery_history ?? runs
  const pendingRun = runs.find(item => ['queued', 'running'].includes(item.state))
  const result = run?.result
  const repeated = (result?.rejected||[]).filter((draft:{error_kind?:string})=>draft.error_kind==='previously_rejected').length
  const publicationVersions=new Map<string,string[]>()
  for(const group of result?.literature_groups||[]) {
    if(group.length>1)for(const id of group)publicationVersions.set(id,group.filter((version:string)=>version!==id))
  }
  const stageLabel = run ? t(stages[run.stage] || stages[run.state] || "进行中") : ''
  const counts = result?.counts
  const published = roundCandidates?.[0]?.id
  const recommended = (roundCandidates||[]).filter(item=>!item.linked_negative_repeat&&result?.recommendations?.candidate_ids?.includes(item.id))
  const inheritedCalls = run?.input?.continuation?.result?.model_calls?.length || 0
  const metrics = [
    {icon: 'book', value: counts?.sources ?? 0, label: t("来源记录")},
    {icon: 'network', value: result?.native_mechanisms?.length ?? counts?.mechanisms ?? 0, label: t("来源机制")},
    {icon: 'layers', value: counts?.mapping_attempts ?? result?.proposals?.length ?? 0, label: t("尝试方向")},
    {icon: 'fork', value: counts?.candidates ?? 0, label: t("保留提案")},
  ]
  const showSetup = !runs.length || setupOpen
  const disabledReason = !detail.frame.confirmed ? t("请先确认问题结构") : !model?.configured ? t("请先配置模型连接")
    : pendingRun ? t("已有发现任务正在运行") : !consent ? t("请确认资料发送范围")
    : !validBudget(budget) ? t("请展开探索预算，核对各项输入范围。") : t("模型用量按实际调用记录")
  async function start() {
    if(await onStart(budget,branch?.taskId)){
      setSetupOpen(false)
      setConsent(false)
    }
  }
  return <>
    <section className="panel discovery-panel" id="discovery-panel" tabIndex={-1} aria-label={t('主动发现')}>
      <div className="discovery-heading">
        <div className="discovery-title">
          <span className="feature-icon"><Icon name="fork" size={24}/></span>
          <div><h2>{t("主动发现")}</h2><p>{t("从其他学科寻找可迁移的机制，比较来源、假设和实验方向。")}</p></div>
        </div>
        {runs.length > 0 && <button className="button secondary" aria-expanded={setupOpen} aria-controls="discovery-setup"
          onClick={() => setSetupOpen(!setupOpen)}><Icon name={setupOpen ? 'close' : 'plus'} size={18}/>
          {setupOpen ? t("收起设置") : t("新一轮探索")}
        </button>}
      </div>
      {showSetup && <div className="discovery-setup" id="discovery-setup">
        {branch&&<div className="mapping-detail">
          <strong>{t('从复核分支探索')}</strong><p>{branch.title} · {t('结构版本 v{0}',[detail.frame.version])}</p>
          <button className="text-button" type="button" disabled={busy} onClick={onClearBranch}>{t('改为普通探索')}</button>
        </div>}
        <details className="utility-disclosure">
          <summary><Icon name="settings" size={17}/>{t("探索预算")}<span>{t("{0} 个机制 · {1} 个方向 · {2} 次模型调用",
            [budget.native_budget, budget.candidate_budget, budget.model_call_budget])}</span>
            <Icon name="chevron" size={16} className="disclosure-chevron"/>
          </summary>
          <BudgetFields value={budget} onChange={setBudget} disabled={!!pendingRun || busy}/>
        </details>
        <label className="checkbox-label">
          <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)}/>
          <span>{t("同意将课题、已确认结构及既往迁移决定发送给模型。检索词发送至 OpenAlex、Crossref，以及适用时的 arXiv。公开检索结果供模型分析。上传材料留在本机。")}</span>
        </label>
        <div className="run-actions">
          <button className="button primary" disabled={busy || !!pendingRun || !consent || !model?.configured ||
            !detail.frame.confirmed || !validBudget(budget)}
            onClick={()=>void start()}><Icon name="search" size={18}/>{t(branch?"开始分支探索":"开始主动发现")}</button>
          <small>{disabledReason}</small>
          {!model?.configured && onSettings && <button className="button ghost small" onClick={onSettings}>{t("打开模型设置")}</button>}
        </div>
      </div>}
      {selectedRound && <div className="discovery-status">
        <div className="run-toolbar">
          <div className="run-state" role="status"><Icon name={run?.state === 'completed' ? 'check' : run?.error || roundError ? 'alert' : 'clock'} size={17}/>
            {run ? stageLabel : t(roundError ? "历史轮次读取失败" : "正在读取历史轮次…")}
          </div>
          <div className="run-actions">
            {roundChoices.length > 1 && <select aria-label={t("查看发现轮次")} value={selectedRound} onChange={event => onRoundChange(event.target.value === roundChoices[0]?.id ? '' : event.target.value)}>
              {roundChoices.map((item, index) => <option value={item.id} key={item.id}>{t("第 {0} 轮 · {1} · {2}",
                [roundChoices.length - index, date(item.created), t(stages[item.state] || item.state)])}</option>)}
            </select>}
            {pendingRun && <button className="button ghost small" disabled={busy} onClick={() => onCancel(pendingRun.id)}>
              <Icon name="stop" size={15}/>{t("取消后续调用")}</button>}
          </div>
        </div>
        {run?.input?.revisit_branch&&<BranchContext branch={run.input.revisit_branch} onOriginalRound={onRoundChange}/>}
        {run && <div className="discovery-progress">
          <div className="discovery-progress-header">
            <span>{t("探索进度")}</span>
            {!result && <p className="run-meta">{run.checkpoints?.length || 0}{t("个已保存步骤")}
              {run.progress?.pool_counts && t(" · {0} 条来源机制", [run.progress.pool_counts.mechanisms])}
            </p>}
          </div>
          <progress className="discovery-progress-bar" data-state={run.state}
            aria-label={t("探索进度")} aria-valuetext={stageLabel}
            max={explorationMilestoneCount} value={explorationProgress(run)}/>
        </div>}
        {run?.error && <Notice tone="warning">{run.error}</Notice>}
        {result ? <>
          <dl className="discovery-metrics">{metrics.map(metric => <div key={metric.label}>
            <dt><Icon name={metric.icon} size={17}/>{metric.label}</dt><dd>{metric.value}</dd>
          </div>)}</dl>
          {repeated>0&&<Notice tone="warning">
            {t('本轮有 {0} 条草案与同一条件下的历史负例或否决记录匹配。',[repeated])}
          </Notice>}
          {result.mapping_comparison && <p className="run-meta">
            {t("{0} / {1} 个编译草案引用闭合 · {2} 个填齐映射 · {3} 个跨类型假设待验证 · {4} 个跨类型对应待解释",
              [result.mapping_comparison.id_closed_drafts, result.mapping_comparison.compiled_drafts,
                result.mapping_comparison.all_slots_mapped, result.mapping_comparison.role_type_bridge_proposed,
                result.mapping_comparison.role_type_bridge_required])}
          </p>}
          <div className="run-toolbar result-toolbar">
            <div className="run-meta">
              {result.stop_reason && <span>{t(stopLabels[result.stop_reason] || "已保留部分结果")}</span>}
              <small>{counts.queries}{t("组检索 ·")}{counts.model_calls}{t("次模型调用")}{inheritedCalls > 0 && t("（含前序 {0} 次）", [inheritedCalls])}</small>
            </div>
            <div className="run-actions">
              <button className="button ghost small" disabled={busy} onClick={() => onSave(run.id)}><Icon name="archive" size={17}/>{t("保存本轮研究包")}</button>
              {published && <button className="button primary small" onClick={() => onSelect(published)}>{t("查看本轮候选")}<Icon name="arrow" size={17}/></button>}
            </div>
          </div>
        </> : null}
      </div>}
    </section>
    {!!recommended.length&&<section className="panel recall-recommendations" aria-label={t('优先比较的候选')}>
      <h2>{t('优先比较的候选')}</h2><div className="run-actions">{recommended.map(item=><button type="button" className="button secondary small" key={item.id} onClick={()=>onSelect(item.id)}>{item.mechanism.title}</button>)}</div>
    </section>}
    <NativeMechanisms key={run?.id || 'empty'} project={detail.project.id} run={run} candidates={roundCandidates} onSelect={onSelect}/>
    {result && <section className="panel run-records" aria-label={t("本轮研究记录")}>
      <h2>{t("本轮研究记录")}</h2>
      {result.field_catalog_receipt&&<details className="utility-disclosure">
        <summary><Icon name="network" size={18}/>{t('学科目录')}
          <span>{t(result.field_catalog_receipt.mode==='snapshot'?'本机目录快照':'OpenAlex 实时目录')}</span>
          <Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <div className="disclosure-content">
          {result.field_catalog_receipt.mode==='snapshot'&&<p>{t('实时目录不可用，本轮使用经校验的本机快照。')}</p>}
          <p><a href={result.field_catalog_receipt.source_url} target="_blank" rel="noreferrer">OpenAlex</a>
            {' · '}{t('{0} 个学科',[result.field_catalog.length])}{' · '}{result.field_catalog_receipt.license}</p>
          {result.field_catalog_receipt.version&&<p>{t('目录版本')} · {result.field_catalog_receipt.version}</p>}
        </div>
      </details>}
      {result.recall&&<RecallReport recall={result.recall} sources={result.sources}/>}
      <details className="utility-disclosure">
        <summary><Icon name="info" size={18}/>{t("问题摘要与研究缺口")}<span>{result.gaps.length}{t("条")}</span><Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <div className="disclosure-content">{result.agenda?.abstraction&&<p>{result.agenda.abstraction}</p>}
          {!!result.gaps.length && <ul>{result.gaps.map((gap: string) => <li key={gap}>{gap}</li>)}</ul>}
        </div>
      </details>
      {!!result.repairs?.length && <details className="utility-disclosure">
        <summary><Icon name="settings" size={18}/>{t("映射与格式修复")}<span>{result.repairs.length}{t("次")}</span><Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <div className="disclosure-content">{result.repairs.map((repair: any, index: number) => <div className="mapping-detail" key={index}>
          <strong>{repair.kind === 'extra_mapping_slots' ? t('映射槽位核对') : repair.kind === 'mapping_closure' ? t("映射完整性") : t("输出格式")} · {repair.outcome === 'repaired' ? t("形式检查通过") : repair.outcome === 'rejected' ? t("未通过") : t("未完成")}</strong>
          {!!repair.errors?.length && <ul>{repair.errors.map((error: string) => <li key={error}>{t(error)}</li>)}</ul>}
          {repair.kind==='extra_mapping_slots'&&<small>{t('已隔离的槽位')} · {Object.values(repair.discarded).flatMap(group=>Object.keys(group as object)).join('、')}</small>}
        </div>)}</div>
      </details>}
      <details className="utility-disclosure">
        <summary><Icon name="search" size={18}/>{t("检索路线与文献来源")}<span>{counts.sources}{t("条")}</span><Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <div className="disclosure-content">
          {result.search_log.map((entry: any, index: number) => <div className="search-record" key={index}>
            <Badge>{t(routeLabels[entry.route] || entry.route)}</Badge><strong>{entry.domain}</strong>
            <p>{entry.query}</p><small>{entry.returned_count}{t("条返回 ·")}{entry.new_sources}{t("条新增 ·")}{entry.attempts.map((attempt: any) => {
              if (attempt.status === 'rate_limited' && attempt.will_retry) return t('{0} 限流，{1} 秒后重试', [attempt.provider, attempt.retry_after_seconds])
              if (['rate_limited','deferred'].includes(attempt.status)) return [t('{0} 限流，本次已跳过', [attempt.provider]),retryMessage(attempt.retry_at)].filter(Boolean).join(' ')
              if (attempt.status === 'unavailable') return t('{0} 暂不可用', [attempt.provider])
              return attempt.provider
            }).join(' / ')}</small>
            {entry.screening?.backend?.status==='completed'&&<small>{t('本机语义重排覆盖 {0} 条',[entry.screening.backend.count])}</small>}
            {entry.local_fallback&&<div className="local-retrieval-summary">
              <small>{t('公开检索未取得材料。本机定位 {0} 条。',[entry.local_fallback.results.length])}</small>
              {entry.local_fallback.results.map((hit: {source_id:string;source_name:string;locator:string})=><div key={hit.source_id+hit.locator}>{hit.source_name} · {hit.locator}</div>)}
            </div>}
          </div>)}
          <ul className="source-records">{result.sources.map((source: any) => <li key={source.id}>
            <a href={source.url} target="_blank" rel="noreferrer">[{source.id}] {source.title}<Icon name="external" size={13}/></a>
            <small>{source.provider} · {source.retrieval_scope === 'abstract_only' ? t("摘要") : t("书目元数据")}</small>
            {source.provider==='arXiv'&&source.source_category&&<small>{t('arXiv 主分类')} · {source.source_category}</small>}
            {publicationVersions.has(source.id)&&<small>{t('同一工作的其他书目版本')} · {publicationVersions.get(source.id)?.join(', ')}</small>}
            <EvidenceReview path={`/projects/${detail.project.id}/discoveries/${run.id}/sources/${source.id}/review`} abstract={source.abstract}/>
          </li>)}</ul>
        </div>
      </details>
      {!!result.rejected.length && <details className="utility-disclosure">
        <summary><Icon name="alert" size={18}/>{t("未通过的映射草案")}<span>{result.rejected.length}{t("个")}</span><Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <div className="disclosure-content">{result.rejected.map((draft: any) => <div className="mapping-detail" key={draft.draft_id}>
          <strong>{draft.title}</strong><ul>{draft.reasons.map((reason: string) => <li key={reason}>{reason}</li>)}</ul>
          {draft.prior_decision?.revisit_when && <p>{t("重看条件")} · {draft.prior_decision.revisit_when}</p>}
        </div>)}</div>
      </details>}
    </section>}
  </>
}

export function ActiveCandidateView({run,candidate,candidates,onSelect,onDecision,onOpenExperiment,busy,project,materials,allCandidates,onTransferChanged}:{run?:any;candidate?:Candidate;candidates:Candidate[];onSelect:(id:string)=>void;onDecision?:(action:string,reason:string,revisitWhen:string)=>void;onOpenExperiment?:()=>void;busy:boolean;
  project:string;materials:Source[];allCandidates:Candidate[];onTransferChanged?:()=>Promise<unknown>}){
  const[reason,setReason]=useState(candidate?.decision_reason||t("基于来源与映射选择继续探索；科学有效性、增量及实验结果仍待核验。"))
  const [revisitWhen, setRevisitWhen] = useState(candidate?.revisit_when || '')
  if(!candidate)return <Notice>{t("在机制池中查看来源与评估进度。映射尚未完成时会保留缺口，不将其当作科学反证。")}</Notice>
  const p=candidate.proposal,j=candidate.judgment
  const sourceLabels = new Map(candidate.native_mechanism?.entities?.filter((entity: any) => typeof entity === 'object')
    .map((entity: any) => [entity.entity_id, entity.label]) || [])
  const sources=run?.result?.sources||[]
  return <><SectionTitle eyebrow="03 / MIGRATION PROPOSALS" title={t("比较机制，决定值得验证的方向")} description={t("本候选来自 {0} 的发现；引文定位、结构假设与科学有效性分别记录。", [date(run?.created||0)])}
    action={onOpenExperiment && <button className="button primary" onClick={onOpenExperiment}>
      <Icon name="flask" size={17}/>{t("进入验证工作台")}</button>}/>
    <div className="candidate-tabs">{candidates.map(c=><button className={c.id===candidate.id?'active':''} onClick={()=>onSelect(c.id)} key={c.id}><span>{c.native_mechanism?fieldName(c.judgment.cross_domain.source_field):t("旧版来源待核")}</span><strong>{c.mechanism.title}</strong><small>{t(stateLabel[c.decision] || c.decision)}</small></button>)}</div>
    <div className="crossover-layout"><div><div className="panel mechanism-card"><div className="mechanism-heading"><div><span className="eyebrow">{t("来源学科 ·")}{candidate.native_mechanism?fieldName(j.cross_domain.source_field):p.source_domain}</span><h3>{candidate.native_mechanism?.title||p.title}</h3></div><Badge tone="amber">{t("迁移待核")}</Badge></div>{candidate.native_mechanism?<><div className="transfer-direction"><strong>{fieldName(j.cross_domain.source_field)}</strong><Icon name="arrow" size={17}/><strong>{fieldName(j.cross_domain.target_field)}</strong></div><h4>{t("来源领域的原始问题")}</h4><p>{candidate.native_mechanism.original_problem}</p><small>{t("来源术语：")}{candidate.native_mechanism.source_object}</small><h4>{t("原生机制")}</h4><p>{candidate.native_mechanism.mechanism}</p><h4>{t("为什么考虑迁移到你的课题")}</h4><p>{p.mechanism}</p></>:<><Notice tone="warning">{t("此为旧版提案，来源学科与原生对象尚未核查。")}</Notice><p>{p.mechanism}</p></>}<h4>{t("待检验假设")}</h4><p>{p.hypothesis}</p>
      {candidate.negative_match&&<Notice tone="warning">
        <strong>{t('同一条件下已有负例')}</strong><p>{candidate.negative_match.reason}</p>
        {candidate.negative_match.revisit_when&&<p>{t('重看条件')} · {candidate.negative_match.revisit_when}</p>}
      </Notice>}
      {!candidate.negative_match&&candidate.possible_negative_repeat&&<Notice tone="warning">
        {t(candidate.possible_negative_repeat.source_relation==='linked_publication_versions'
          ?'发现同一工作的另一版本中有相关负例，请比较当时的条件。'
          :candidate.possible_negative_repeat.match==='semantic_review'
          ?'发现同源、结构相近的负例，请比较两次实验的条件。'
          :'同一研究范围内有结构相近的负例，请核对适用条件。')} {candidate.possible_negative_repeat.reason}
        {candidate.possible_negative_repeat.revisit_when&&<p>{t('重看条件')} · {candidate.possible_negative_repeat.revisit_when}</p>}
      </Notice>}
      {candidate.linked_negative_repeat&&<Notice tone="warning">
        <div><strong>{t('关联文献有同范围的负例待复核')}</strong>
          {candidate.linked_negative_repeat.scope_kind==='composition'&&<p>{t('对应组件改变来源，其余组件、接口与组合条件一致。')}</p>}
          {candidate.linked_negative_repeat.scope_kind==='calibration'&&<p>{t('校准点、换算关系与适用区间一致。')}</p>}
          <p>{candidate.linked_negative_repeat.prior_card} · {candidate.linked_negative_repeat.prior_source_key}</p>
          <p>{t('登记的共通条件')} · {candidate.linked_negative_repeat.scope}</p>
          <p>{t(candidate.linked_negative_repeat.reason)}</p>
          <RecordedConditions value={candidate.linked_negative_repeat.conditions}/>
          {candidate.linked_negative_repeat.revisit_when&&<p>{t('重看条件')} · {candidate.linked_negative_repeat.revisit_when}</p>}
        </div>
      </Notice>}
      <h4>{t("逐项映射与额外假设")}</h4>
      {j.mapping_closure && <Notice>
        <p>{t("引用闭合。{0} 个实体、{1} 条关系未对应。",
          [j.mapping_closure.unmapped_entities, j.mapping_closure.unmapped_relations])}</p>
        <p>{j.semantic_types && <>{t(typeLabels[j.semantic_types.status] || j.semantic_types.status)} · </>}
          {t("迁移效果需实验验证。")}</p>
      </Notice>}
      {p.mapping.map((m:any,i:number)=>{
        const types = j.semantic_types?.checks.find((check: any) => check.source_entity_id === m.source_entity_id)
        return <div className="mapping-detail" key={i}><strong>{m.source_element||candidate.mapping[i]?.source_name} → {m.target_element||candidate.mapping[i]?.target_name}</strong>
          {types && <small>{t(roleLabels[types.source_type] || types.source_type)} → {t(roleLabels[types.target_type] || types.target_type)} · {t(typeLabels[types.status] || types.status)}</small>}
          <p>{m.preserved_relation}</p><small>{t("额外假设：")}{m.extra_assumption}</small>
          {types?.bridge && <ul>
            <li>{t("转换关系")} · {types.bridge.transformation}</li>
            <li>{t("成立条件")} · {types.bridge.condition}</li>
            <li>{t("反驳方式")} · {types.bridge.falsifier}</li>
          </ul>}</div>
      })}
      {p.mapping_compilation && (!!p.unmapped_entities.length || !!p.unmapped_relations.length) && <details className="utility-disclosure">
        <summary><Icon name="info" size={17}/>{t("查看未对应的来源角色与关系")}<Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
        <ul className="disclosure-content">{p.unmapped_entities.map((role: any) => <li key={role.source_entity_id}>{String(sourceLabels.get(role.source_entity_id) || role.source_entity_id)} · {role.reason}</li>)}
          {p.unmapped_relations.map((edge: any) => <li key={edge.source_relation_id}>{edge.source_relation_id} · {edge.reason}</li>)}</ul>
      </details>}
      <div className="boundary-columns"><div><h4>{t("成立条件")}</h4><ul>{p.conditions.map((s:string)=><li key={s}>{s}</li>)}</ul></div><div><h4>{t("失效条件与无法对应项")}</h4><ul>{[...p.failures,...p.unmapped].map((s:string)=><li key={s}>{s}</li>)}</ul></div></div>
      <h4>{t("来源证据与主张")}</h4>{j.anchors.map((a:any,i:number)=>{const source=sources.find((s:any)=>s.id===a.source_id);return <div className="evidence-anchor" key={i}><Badge>{a.role}</Badge><p>{a.claim}</p><blockquote>{a.quote}</blockquote>{source&&<a href={source.url} target="_blank" rel="noreferrer">[{a.source_id}] {source.title}</a>}<small>{a.locator==='abstract'?t("摘要定位"):t("标题定位")}{t("· 引文已定位，主张是否被支持仍待核查")}</small></div>})}
      <h4>{t("已有工作与拟议增量（本轮检索，待核）")}</h4><PriorWork report={candidate.prior_work}/><p>{p.overlap}</p><p>{p.proposed_increment}</p>{candidate.challenge&&<div className="model-advice"><Badge tone="blue">{t("同一模型的反向质疑 · 非独立评议")}</Badge><p>{candidate.challenge.objection}</p><p>{t("竞争解释：")}{candidate.challenge.alternative}</p><p>{t("区分实验：")}{candidate.challenge.discriminating_test}</p><p>{t("已有工作复查：")}{candidate.challenge.overlap_assessment}</p></div>}
    </div><TransferWorkspace project={project} candidate={candidate} options={allCandidates} sources={materials} onUpdate={onTransferChanged}/>
    <StudyPlan key={candidate.transfer_sha256||candidate.id} candidate={candidate} project={project} materials={materials} onChange={onTransferChanged}/>
    {onDecision && <div className="panel decision-card">
      <h3>{t("记录研究决定")}</h3>
      {candidate.study?.increment_comparison?.state==='documented_overlap'&&<Notice tone="warning">
        {t('已记录同题同方法重合')}
      </Notice>}
      <label className="field"><span>{t("选择、暂存或否决的依据")}</span><textarea rows={3} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      <label className="field"><span>{t("重看条件")}</span><textarea rows={2} maxLength={2000} value={revisitWhen}
        placeholder={t("例如出现新对照数据或适用条件改变")} onChange={e => setRevisitWhen(e.target.value)}/></label>
      <div className="decision-actions">{[['reject',t("否决")],['park',t("暂存")],['needs_evidence',t("标记需补证")],['adopt',t("选择探索，查看实验方案")]].map(([action,label])=>
        <button key={action} className={'button '+(action==='adopt'?'primary':'ghost')}
          disabled={busy||reason.trim().length<2||(action==='adopt'&&(!!candidate.negative_match||candidate.transfer_assessment?.action==='blocked'||
            candidate.study?.increment_comparison?.state==='documented_overlap'))} onClick={()=>onDecision(action,reason,revisitWhen)}>{label}</button>)}</div>
      <DecisionReceipt key={candidate.id+candidate.decision+candidate.decision_reason} project={project} candidate={candidate.id}/>
    </div>}
    <AuthorityReview key={[candidate.id,candidate.transfer_sha256,candidate.study?.plan?.sha256,candidate.decision,candidate.decision_reason,
      candidate.negative_match?.finding_id].join('/')}
      candidate={candidate} project={project} materials={materials} editable={!!onTransferChanged}/>
    </div>
    <aside><div className="panel gate-card"><span className="eyebrow">RESEARCH CHECKS</span><h3>{t("证据与待核项")}</h3><p>{t("来源引文定位：已完成")}</p><p>{t("相对已有工作的增量：待核")}</p><p>{t("实验：方案已提出，尚未执行")}</p><Notice>{t("检索与分析完成后，仍需要验证迁移假设是否成立。")}</Notice><h4>{t("最小补证")}</h4><ul>{[...p.missing_evidence,...(j.errors||[])].map((s:string)=><li key={s}>{s}</li>)}</ul></div></aside></div>
  </>
}

export function ProposedExperiment({candidate,action,project,materials,onStudyChange}:{candidate:Candidate;action?:ReactNode;
  project?:string;materials?:Source[];onStudyChange?:()=>Promise<unknown>}){
  const experiment = candidate.proposal.experiment
  const sections = [
    [t("待检验预测"), experiment.prediction],
    [t("竞争解释的不同预测"), experiment.competing_prediction],
    [t("比较基线与对照"), experiment.baseline],
    [t("初始实验步骤"), experiment.protocol],
    [t("指标"), experiment.metric],
    [t("反驳条件"), experiment.refutation],
    [t("资源要求"), experiment.resources],
  ]
  const initialProposal=<>
    {candidate.challenge && <div className="mapping-detail">
      <Badge tone="amber">{t("反向质疑后的待修订项")}</Badge>
      <p>{candidate.challenge.objection}</p>
      <h3>{t("需要增加的区分实验")}</h3>
      <p>{candidate.challenge.discriminating_test}</p>
    </div>}
    {sections.map(([title, text]) => <div className="mapping-detail" key={title}><h3>{title}</h3><p>{text}</p></div>)}
  </>
  return <>
    <SectionTitle eyebrow="04 / PROPOSED EXPERIMENT" title={t("用实验区分迁移解释")}
      description={candidate.mechanism.title} action={action}/>
    <Notice>{t(candidate.trial_counts?.completed?"本候选已有试次观测，可查看记录和复算结果。":"这是待执行方案，当前没有匹配的自动执行适配器。")}</Notice>
    <StudyPlan key={candidate.id+candidate.transfer_sha256} candidate={candidate} project={project} materials={materials} onChange={onStudyChange}/>
    {project&&<AuthorityReview key={[candidate.id,candidate.transfer_sha256,candidate.study?.plan?.sha256,candidate.decision,candidate.decision_reason].join('/')}
      candidate={candidate} project={project} materials={materials||[]} editable={!!onStudyChange}/>}
    {project&&<TrialPanel key={candidate.id+'/'+candidate.transfer_sha256} project={project} candidate={candidate.id}
      editable={!!onStudyChange} onChange={onStudyChange}/>}
    {candidate.composition&&<div className="panel mechanism-card">
      <h3>{t('组合接口与假设')}</h3>
      <ul>{candidate.composition.interfaces.map((link:any,index:number)=><li key={index}>{link.source_label} → {link.target_label} · {link.relationship}</li>)}</ul>
      <ul>{candidate.composition.assumptions.map((item:string,index:number)=><li key={index}>{item}</li>)}</ul>
    </div>}
    <div className="panel mechanism-card">
      {candidate.composition||candidate.study?.plan?<details className="utility-disclosure">
        <summary>{t(candidate.composition?'初始单机制提案':'初始实验提案')}</summary>{initialProposal}</details>
        :initialProposal}
      <Notice>{t(candidate.trial_counts?.completed?"方案、试次与研究决定一起保存于研究包。"
        :"方案与来源、边界和研究决定一起保存于迁移包。实际执行需要后续适配或由研究者完成。")}</Notice>
    </div>
  </>
}
