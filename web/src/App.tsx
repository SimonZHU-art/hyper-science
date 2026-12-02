import {getLanguage, setLanguage, t} from './locale'
import type {Language} from './locale'
import {useEffect,useRef,useState} from 'react'
import {initialize,post,request,upload} from './api'
import type {Brief,Candidate,Detail,TopicAdoption,TopicDraft} from './types'
import {Badge,Icon,IconButton,Notice} from './components'
import {date,DOMAIN_LABEL,matchesCandidateAsset,STEPS} from './shared'
import {BriefPage,NewTopicPage} from './pages/Brief'
import {StructurePage} from './pages/Structure'
import {BoundaryConditions} from './pages/BoundaryConditions'
import {StructureHistory} from './pages/StructureHistory'
import {CrossoverPage} from './pages/Crossover'
import {ValidationPage} from './pages/Validation'
import {AssetsPage} from './pages/Assets'
import {MaterialsDrawer} from './pages/Materials'
import {SettingsPage} from './pages/Settings'
import './App.css'
import './polish.css'
import './workbench.css'

const stepIcons = ['file', 'network', 'fork', 'flask', 'archive']

export default function App(){
  const[session,setSession]=useState<any>(null),[projects,setProjects]=useState<any[]>([])
  const[selected,setSelected]=useState<string|null>(null),[detail,setDetail]=useState<Detail|null>(null)
  const[page,setPage]=useState(0),[creating,setCreating]=useState(false),[busy,setBusy]=useState('')
  const[showSettings,setShowSettings]=useState(false)
  const[language,setUiLanguage]=useState(getLanguage)
  const[error,setError]=useState(''),[toast,setToast]=useState(''),[materials,setMaterials]=useState(false),[mobileNav,setMobileNav]=useState(false)
  const [connectionFailed, setConnectionFailed] = useState(false)
  const [connectionAttempt, setConnectionAttempt] = useState(0)
  const [projectLoadError, setProjectLoadError] = useState('')
  const [projectAttempt, setProjectAttempt] = useState(0)
  const navTrigger = useRef<HTMLButtonElement>(null)
  const sidebarRef = useRef<HTMLElement>(null)
  const closeNav = () => {
    setMobileNav(false)
    requestAnimationFrame(() => navTrigger.current?.focus())
  }
  useEffect(() => {
    if (!mobileNav) return
    sidebarRef.current?.querySelector<HTMLButtonElement>('.sidebar-close')?.focus()
    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') closeNav()
    }
    window.addEventListener('keydown', handleEscape)
    return () => window.removeEventListener('keydown', handleEscape)
  }, [mobileNav])
  const[compact,setCompact]=useState(()=>window.matchMedia('(max-width:1050px)').matches)
  useEffect(()=>{const m=window.matchMedia('(max-width:1050px)');const change=()=>setCompact(m.matches);m.addEventListener('change',change);return()=>m.removeEventListener('change',change)},[])
  const[selectedCandidate,setSelectedCandidate]=useState(''),[dataset,setDataset]=useState(''),[selectedRun,setSelectedRun]=useState(''),[selectedAsset,setSelectedAsset]=useState('')
  const [selectedDiscoveryRound, setSelectedDiscoveryRound] = useState('')
  const [historicalCandidate, setHistoricalCandidate] = useState<Candidate>()
  useEffect(()=>{window.scrollTo({top:0,behavior:'instant'})},[page,selected,creating,showSettings])
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    async function connect() {
      try {
        const workspace = await initialize()
        if (signal.aborted) return
        const items = await request<any[]>('/projects', {signal, timeoutMs: 10_000})
        if (signal.aborted) return
        const prior = localStorage.getItem('hs-project')
        const projectId = items.some(project => project.id === prior) ? prior : items[0]?.id || null
        setSession(workspace)
        setProjects(items)
        setSelected(projectId)
      } catch {
        if (!signal.aborted) setConnectionFailed(true)
      }
    }
    void connect()
    return () => controller.abort()
  }, [connectionAttempt])
  useEffect(() => {
    if (!selected) return
    const controller = new AbortController()
    const {signal} = controller
    request<Detail>(`/projects/${selected}`, {signal})
      .then(next => {if (!signal.aborted) setDetail(next)})
      .catch(error => {
        if (!signal.aborted) setProjectLoadError(error.message)
      })
    localStorage.setItem('hs-project', selected)
    return () => controller.abort()
  }, [selected, projectAttempt])
  const hasPendingRun = !!detail && detail.project.id === selected &&
    (detail.runs.some(run => ['queued','running'].includes(run.state)) ||
      !!detail.discoveries?.some(run => ['queued','running'].includes(run.state)))
  const discovery=detail?.discoveries?.[0]
  useEffect(() => {
    if (!selected || !hasPendingRun) return
    const controller = new AbortController()
    const {signal} = controller
    async function poll() {
      try {
        const next = await request<Detail>(`/projects/${selected}`, {signal})
        if (!signal.aborted) setDetail(next)
      } catch (error) {
        if (!signal.aborted) setError(error instanceof Error ? error.message : t('服务暂不可用，请重试'))
      } finally {
        if (!signal.aborted) timer = window.setTimeout(poll, 650)
      }
    }
    let timer = window.setTimeout(poll, 650)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [selected, hasPendingRun])
  useEffect(()=>{if(toast){const t=setTimeout(()=>setToast(''),4500);return()=>clearTimeout(t)}},[toast])
  async function refresh(pid=selected){const[items,d]=await Promise.all([request<any[]>('/projects'),pid?request<Detail>(`/projects/${pid}`):Promise.resolve(null)]);setProjects(items);if(pid===selected)setDetail(d);return d}
  async function act(label: string, fn: () => Promise<unknown>) {
    setBusy(label)
    setError('')
    setToast('')
    try { await fn() }
    catch (error) { setError(error instanceof Error ? error.message : t('操作失败，请重试')) }
    finally { setBusy('') }
  }
  async function startDiscovery(budget:Record<string,number>,taskId?:string) {
    if(!detail)return false
    let launched=false
    await act(t("正在启动主动crossover…"),async()=>{
      await post(`/projects/${detail.project.id}/discoveries`,{
        ...budget,consent_to_external_discovery:true,allow_arxiv_search:true,revisit_task_id:taskId,
      },{'Idempotency-Key':crypto.randomUUID()})
      launched=true
      selectDiscoveryRound('')
      await refresh()
      setToast(t("主动发现已启动，步骤与用量会持续保存"))
    })
    return launched
  }
  function saveMigrationAsset(runId: string, item?: Candidate) {
    if (!detail) return
    const existing = item && detail.assets.find(asset => matchesCandidateAsset(asset,item))
    if (existing) {
      setSelectedAsset(existing.id)
      setPage(4)
      return
    }
    void act(t("正在保存研究迁移包…"), async () => {
      const name = item?.mechanism.title || detail.project.title + t(" · 主动迁移研究包")
      const title = Array.from(String(name)).slice(0, 200).join('')
      const asset = await post(`/projects/${detail.project.id}/discoveries/${runId}/assets`, {
        title, candidate_id: item?.id,
        note: t("来源、映射与竞争解释为待核提案；实验尚未执行。"),
      })
      await refresh()
      setSelectedAsset(asset.id)
      setPage(4)
      setToast(t("研究迁移包已保存"))
    })
  }
  function selectDiscoveryRound(id: string) {
    setSelectedDiscoveryRound(id)
    setSelectedCandidate('')
    setHistoricalCandidate(undefined)
  }
  function choose(pid:string){
    if(pid!==selected) setDetail(null)
    else if(projectLoadError) setProjectAttempt(attempt=>attempt+1)
    setProjectLoadError('')
    selectDiscoveryRound('')
    setSelectedRun('');setSelectedAsset('');setDataset('')
    setSelected(pid);setCreating(false);setShowSettings(false);setPage(0);setMobileNav(false);setError('')
  }
  function openSettings(){setShowSettings(true);setMaterials(false);setError('');closeNav()}
  async function saveBrief(brief:Brief,adoption?:TopicAdoption){
    await act(t("正在保存课题与结构草案…"),async()=>{
      const hasAdoption=adoption?.brief_draft_id || adoption?.frame_draft_id
      const detail:Detail=creating||!selected
        ? await post('/projects',hasAdoption?{...brief,draft_adoption:adoption}:brief)
        : await request<Detail>(`/projects/${selected}`,{method:'PATCH',body:JSON.stringify(brief)})
      setProjects(current=>[detail.project,...current.filter(project=>project.id!==detail.project.id)])
      setSelected(detail.project.id)
      setDetail(detail)
      selectDiscoveryRound('')
      setCreating(false)
      setPage(1)
      setToast(t("已保存课题版本，请检查问题结构"))
    })
  }
  async function suggestTopic(question:string) {
    let draft:TopicDraft|undefined
    await act(t("正在生成并检查研究建议…"),async()=>{
      draft=await post('/topic-drafts',{question,language,consent_to_send_question:true})
    })
    return draft
  }
  const pid=selected||''
  const round = selectedDiscoveryRound ? detail?.discoveries?.find(item => item.id === selectedDiscoveryRound) : discovery
  const viewedDiscovery = round || detail?.discovery_history?.find(item => item.id === selectedDiscoveryRound)
  const sourceFirst = !!viewedDiscovery && (detail?.frame.kind === 'open_problem' ||
    round?.input?.policy?.id?.startsWith('active-crossover-judgment-v') || round?.result?.discovery_version?.startsWith('source_first_'))
  const roundCandidates = detail?.candidates.filter(item => sourceFirst
    ? item.discovery_id === viewedDiscovery.id
    : !item.discovery_id) || []
  const candidate = roundCandidates.find(item => item.id === selectedCandidate)
    || (sourceFirst
      ? roundCandidates.find(item => item.id === round?.result?.published_candidate_ids?.[0]) || roundCandidates[0]
      : roundCandidates.find(item => item.decision === 'adopt') || roundCandidates[0])
  const historicalValidation = viewedDiscovery && viewedDiscovery.frame_id !== detail?.frame.id ? {
    frameVersion: viewedDiscovery.frame_version ?? viewedDiscovery.input.frame.version,
    candidate: historicalCandidate?.discovery_id === viewedDiscovery.id ? historicalCandidate : undefined,
  } : undefined
  const run=detail?.runs.find(r=>r.id===selectedRun)||detail?.runs[0]
  const assetCandidate = historicalValidation?.candidate
    || (candidate?.origin === 'active_discovery' && candidate.discovery_id === viewedDiscovery?.id ? candidate : undefined)
  const assetSaved = assetCandidate
    ? !!detail?.assets.some(item => matchesCandidateAsset(item,assetCandidate))
    : !sourceFirst && !historicalValidation && !!detail?.assets.length
  const validationComplete=assetCandidate?!!assetCandidate.trial_counts?.completed:!!detail?.runs.some(r=>r.state==='completed')
  const completed=detail?[true,detail.frame.confirmed,!!(roundCandidates.length||historicalValidation?.candidate),validationComplete,assetSaved]:[]
  const modelTokens=(detail as any)?.model_calls?.reduce((n:number,c:any)=>n+(JSON.parse(c.usage||'{}').total_tokens||0),0)||0
  const canOpenSettings = session?.capabilities?.includes('workspace_settings')
  const newTopic = creating || (!selected && !!session)
  const canSuggestTopic = !!session?.model?.configured && session?.capabilities?.includes('topic_drafts')
  return <div className="app-shell">
    <aside ref={sidebarRef} id="project-sidebar" inert={compact&&!mobileNav} aria-hidden={compact&&!mobileNav}
      className={`sidebar ${mobileNav ? 'open' : ''}`}>
      <div className="sidebar-brand-row">
        <button className="brand" onClick={() => { setPage(0); setCreating(false); setShowSettings(false); closeNav() }} title={t("返回课题首页")}>
          <span className="brand-mark"><Icon name="network" size={23}/></span>
          <span>Hyper Science<small className="brand-second">{t("科研工作台")}</small></span>
        </button>
        <IconButton className="sidebar-close" icon="close" label={t("关闭课题侧栏")} onClick={closeNav}/>
      </div>
      <button className="new-project" disabled={!session||!!busy} onClick={() => { setCreating(true); setShowSettings(false); setPage(0); closeNav(); setError('') }}>
        <Icon name="plus" size={19}/>{t("新建课题")}</button>
      <div className="nav-label">{t("研究课题")}<span>{projects.length}</span></div>
      <nav aria-label={t("课题列表")} className="project-nav">
        {projects.length ? projects.map(project => {
          const current = selected === project.id && !creating && !showSettings
          return <button key={project.id} disabled={!!busy} className={current ? 'selected' : ''}
            aria-current={current ? 'true' : undefined} onClick={() => { choose(project.id); if (compact) closeNav() }}>
            <Icon name="file" size={17}/><span>{project.title}<small>{date(project.updated)}</small></span>
            {current && <Icon name="next" size={15} className="project-current"/>}
          </button>
        }) : <p className="sidebar-empty">{t("暂无课题")}</p>}
      </nav>
      {canOpenSettings && <button className="workspace-settings-link" disabled={!!busy}
        aria-current={showSettings ? 'page' : undefined} onClick={openSettings}>
        <Icon name="settings" size={18}/>{t("设置")}</button>}
      <div className="workspace-person"><span><Icon name="shield" size={17}/></span>
        <div>{t("本机研究空间")}<small>{t("资料默认私有")}</small></div>
      </div>
    </aside>
    {mobileNav && <button className="nav-scrim" aria-label={t("关闭课题导航")} tabIndex={-1} onClick={closeNav}/>}
    <div className="main-shell" inert={compact && mobileNav}>
      <header className="topbar">
        <div className="breadcrumb">
          <button ref={navTrigger} className="icon-button mobile-toggle" aria-label={t("打开课题导航")}
            aria-expanded={mobileNav} aria-controls="project-sidebar" onClick={() => setMobileNav(true)}><Icon name="menu"/></button>
          <span>{t("工作台")}</span><span className="slash">/</span><strong>{showSettings?t("设置"):creating?t("新建课题"):detail?.project.title||t("开始研究")}</strong>
        </div>
        <div className="topbar-actions">
          {detail&&!creating&&!showSettings&&<button className="button ghost evidence-button" aria-label={t("材料与证据，{0} 份", [detail.sources.length])}
            title={t("打开材料与证据")} onClick={()=>setMaterials(true)}>
            <Icon name="folder" size={18}/><span className="evidence-button-label">{t("材料与证据")}</span><span className="count">{detail.sources.length}</span>
          </button>}
        </div>
      </header>
      <main>
      {showSettings&&<SettingsPage language={language}
        onLanguage={(value:Language)=>{setLanguage(value);setUiLanguage(value)}}
        onUpdate={data=>setSession((previous:any)=>({...previous,model:data.model,discovery_defaults:data.discovery_defaults}))}/>}
      {newTopic?<div hidden={showSettings}><NewTopicPage busy={!!busy} canSuggest={!!canSuggestTopic}
        onSuggest={suggestTopic} onSave={saveBrief} onSettings={canOpenSettings?openSettings:undefined}/></div>
        :showSettings?null:!detail?(
          connectionFailed || projectLoadError
            ? <div className="error-banner" role="alert">
              <Icon name="info" size={18}/>
              <span>{connectionFailed
                ? <><strong>{t('无法连接 Hyper Science 工作区')}</strong><br/>{t('请确认 Hyper Science 已启动，且浏览器打开的是启动时显示的地址。')}</>
                : projectLoadError}</span>
              <button className="button ghost small" onClick={() => {
                if (connectionFailed) {
                  setConnectionFailed(false)
                  setConnectionAttempt(attempt => attempt + 1)
                } else {
                  setProjectLoadError('')
                  setProjectAttempt(attempt => attempt + 1)
                }
              }}>{t('重试连接')}</button>
            </div>
            : <div className="loading-state" role="status"><span className="spinner"/>{t("正在打开研究工作区…")}</div>
        ):<>
        <div className="project-heading">
          <div>
            <div className="project-kicker"><Badge tone="blue">{t(DOMAIN_LABEL[detail.frame.domain] || detail.frame.domain)}</Badge>
              <span className="project-updated"><Icon name="clock" size={13}/>{date(detail.project.updated)}</span>
            </div>
            <h1>{detail.project.title}</h1>
            {detail.project.goal && <p>{detail.project.goal}</p>}
          </div>
        </div>
        <nav className="steps" aria-label={t("研究步骤")}>
          {STEPS.map((step, index) => <button key={step} disabled={!!busy} onClick={() => setPage(index)}
            className={page === index ? 'active' : ''} aria-current={page === index ? 'step' : undefined}>
            <span className="step-icon"><Icon name={stepIcons[index]} size={19}/></span>
            <span>{t(step)}</span>{completed[index] && <Icon name="check" className="step-complete" size={14}/>}
          </button>)}
        </nav>
        {page===0&&<BriefPage key={detail.project.id} detail={detail} busy={!!busy} onSave={saveBrief}
          onNavigate={setPage} onNext={()=>setPage(detail.frame.confirmed?2:1)}/>}
        {page===1&&<StructurePage key={detail.frame.id} frame={detail.frame} sources={detail.sources} model={session?.model} busy={!!busy} onAssist={consent=>act(t("模型正在整理课题结构…"),async()=>{const r=await post(`/projects/${pid}/model-assist`,{consent_to_send_question:consent});window.dispatchEvent(new CustomEvent('hs-model-frame',{detail:r.frame}));await refresh();setToast(t("模型草案已返回，请检查并确认"))})} onConfirm={f=>act(t("正在检查结构并召回迁移候选…"),async()=>{await post(`/projects/${pid}/frames`,{frame:f,confirmed:true});const r=f.kind==='open_problem'?{candidates:[]}:await post(`/projects/${pid}/candidates`);await refresh();setSelectedCandidate(r.candidates[0]?.id||'');setPage(2);setToast(f.kind==='open_problem'?t("问题结构已确认，可以启动主动跨领域发现"):r.candidates.length?t("已找到 {0} 个待审查候选", [r.candidates.length]):t("未找到覆盖候选，补证路径已保留"))})}/>}
        {page===1&&detail.frame.confirmed&&<BoundaryConditions key={`conditions-${detail.frame.id}`}
          project={pid} frame={detail.frame} sources={detail.sources} onUpdate={()=>refresh()}/>}
        {page===1&&<StructureHistory key={`history-${detail.frame.id}`} project={pid}/>}
        {page===2&&detail.frame.review_items?.some(item=>item.conflict_with)&&<Notice tone="warning">{t('已标注目标或约束冲突。解决冲突后才能采用候选。')} <button type="button" className="button ghost small" onClick={()=>setPage(1)}>{t('问题结构')}</button></Notice>}
        {page===2&&<CrossoverPage key={pid}
          onTransferChanged={()=>refresh()}
          selectedRound={selectedDiscoveryRound} onRoundChange={selectDiscoveryRound}
          historicalCandidateId={historicalCandidate?.id} onSelectHistoricalCandidate={setHistoricalCandidate}
          onOpenHistoricalExperiment={item => {setHistoricalCandidate(item); setPage(3)}}
          onStart={startDiscovery} onCancel={(id:string)=>act(t("正在取消后续发现步骤…"),async()=>{await post(`/projects/${pid}/discoveries/${id}/cancel`);await refresh()})} onSaveDiscovery={saveMigrationAsset} detail={detail} candidate={candidate} busy={!!busy} model={session?.model} defaults={session?.discovery_defaults} onSettings={canOpenSettings?openSettings:undefined} onAssist={()=>act(t("模型正在讨论映射、风险与可区分预测…"),async()=>{await post(`/projects/${pid}/crossover-assist`,{consent_to_send_question:true});await refresh();setToast(t("模型讨论已保存，科学评议状态保持待核"))})} onSelect={setSelectedCandidate} onBack={()=>setPage(1)} onDecision={(id,action,reason,revisit_when)=>act(t("正在保存研究决定…"),async()=>{await post(`/projects/${pid}/candidates/${id}/decision`,{action,reason,revisit_when});setSelectedCandidate(id);await refresh();if(action==='adopt')setPage(3);setToast(t("决定与理由已保存"))})}/>}
        {page===3&&<ValidationPage detail={detail} candidate={candidate} selectedCandidateId={selectedCandidate}
          discoveryId={sourceFirst ? viewedDiscovery.id : undefined} historical={historicalValidation}
          onStudyChange={()=>refresh()}
          onSaveCandidate={item => {if (item.discovery_id) saveMigrationAsset(item.discovery_id, item)}} run={run} datasetId={dataset} onDataset={setDataset} busy={!!busy} onMaterials={()=>setMaterials(true)} onCandidates={()=>setPage(2)} onExample={kind=>act(t("正在载入明确标识的合成演示数据…"),async()=>{const r=await fetch(`/api/examples/${kind}`);if(!r.ok)throw new Error(t("示例数据不可用"));const s=await upload(pid,new File([await r.blob()],`synthetic-${kind}.csv`,{type:'text/csv'}),t("项目生成的合成演示数据，仅演练计算流程。"),'synthetic_demo');setDataset(s.id);await refresh();setToast(t("合成演示数据已载入"))})} onRun={data=>act(t("正在冻结计划并启动验证…"),async()=>{const p=await post(`/projects/${pid}/plans`,data);const r=await post(`/projects/${pid}/plans/${p.id}/run`,undefined,{'Idempotency-Key':crypto.randomUUID()});setSelectedRun(r.id);await refresh()})} onSelectRun={setSelectedRun} onRetry={()=>act(t("正在重新验证…"),async()=>{if(run)await post(`/projects/${pid}/runs/${run.id}/retry`);await refresh()})} onSave={(title,note)=>act(t("正在保存研究资产与来源快照…"),async()=>{if(!run)return;const a=await post(`/projects/${pid}/assets`,{run_id:run.id,title,note});setSelectedAsset(a.id);await refresh();setPage(4);setToast(t("研究版本已保存，可重新打开或导出"))})}/>}
        {page===4&&<AssetsPage detail={detail} selected={selectedAsset} onSelect={setSelectedAsset}
          onDiscovery={id => {if (id) selectDiscoveryRound(id); setPage(2)}}/>}
        <footer className="research-footer"><span><Icon name="shield" size={13}/>{t("本机保存 · 资料默认私有")}</span><span>{detail.sources.length}{t("份材料 ·")}{detail.runs.length}{t("次验证 ·")}{detail.assets.length}{t("个研究版本")}{modelTokens>0&&<>{t("· 模型用量")}{modelTokens.toLocaleString()} tokens</>}</span></footer>
      </>}</main></div>
    {materials&&detail&&<MaterialsDrawer detail={detail} busy={!!busy} onClose={()=>setMaterials(false)} onUpload={(file,rights,onSaved)=>act(t("正在解析与保存材料…"),async()=>{const s=await upload(pid,file,rights);onSaved();if(s.dataset)setDataset(s.id);await refresh();setToast(s.gaps.length?t("原件已保存，解析存在待补项"):t("材料已保存并建立定位索引"))})} onAction={act} onRefresh={refresh}/>}
    {busy&&<div className="working" role="status"><span className="spinner"/>{busy}</div>}
    {error&&<div className="error-banner action-error" role="alert"><Icon name="info" size={18}/><span>{error}</span><button className="icon-button" aria-label={t("关闭错误提示")} onClick={()=>setError('')}><Icon name="close" size={16}/></button></div>}
    {toast&&<div className="toast" role="status"><Icon name="check" size={17}/>{toast}</div>}
  </div>
}
