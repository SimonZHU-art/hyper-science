import {t} from '../locale'
import {useState} from 'react'
import type {Brief,Detail,TopicAdoption,TopicDraft} from '../types'
import {Icon,Notice,SectionTitle} from '../components'
import {EMPTY_BRIEF,EXAMPLE} from '../shared'

function QuestionInput({value,onChange,disabled}:{
  value:string; onChange:(value:string)=>void; disabled:boolean
}) {
  return <label className="field"><span>{t("你想研究什么问题？")} <em>*</em></span>
    <textarea value={value} rows={4} required disabled={disabled} maxLength={12000}
      placeholder={t("描述研究对象、遇到的瓶颈，以及你想知道什么。暂时不完整也可以。")}
      onChange={event=>onChange(event.target.value)}/>
  </label>
}

function BriefDefinitionInputs({data,onChange,disabled}:{
  data:Brief; onChange:(value:Brief)=>void; disabled:boolean
}) {
  const textField=(name:'goal'|'baseline'|'constraints',label:string,placeholder:string,rows:number)=>
    <label className="field"><span>{label}</span>
      <textarea value={data[name]} rows={rows} maxLength={4000} disabled={disabled} placeholder={placeholder}
        onChange={event=>onChange({...data,[name]:event.target.value})}/>
    </label>
  return <>
    <label className="field"><span>{t("课题名称")} <em>*</em></span>
      <input value={data.title} required minLength={2} maxLength={160} disabled={disabled}
        placeholder={t("给这个研究问题一个便于识别的名字")}
        onChange={event=>onChange({...data,title:event.target.value})}/>
    </label>
    {textField('goal',t("希望得到什么结果"),t("例如：能被现有数据检验的模型，或一个可执行的小验证。"),2)}
    <div className="form-grid">
      {textField('baseline',t("目前的方法 / 基线"),t("已经尝试过什么？目前用什么比较？"),3)}
      {textField('constraints',t("现实限制"),t("数据、时间、算力、设备或适用条件。"),3)}
    </div>
  </>
}

function BriefForm({initial,onSave,busy}:{initial:Brief;onSave:(b:Brief)=>void;busy:boolean}){
  const [data,setData]=useState<Brief>({
    title:initial.title,question:initial.question,goal:initial.goal,baseline:initial.baseline,constraints:initial.constraints,
  })
  return <form className="panel brief-form" onSubmit={event=>{event.preventDefault();if (data.question.trim()) onSave(data)}}>
    <div className="form-intro"><h3>{t("课题 Brief")}</h3>
      <button type="button" className="text-button" disabled={busy} onClick={()=>setData({
        title:t(EXAMPLE.title),question:t(EXAMPLE.question),goal:t(EXAMPLE.goal),
        baseline:t(EXAMPLE.baseline),constraints:t(EXAMPLE.constraints),
      })}><Icon name="flask" size={15}/>{t("填入一个示例问题")}</button>
    </div>
    <QuestionInput value={data.question} onChange={question=>setData({...data,question})} disabled={busy}/>
    <BriefDefinitionInputs data={data} onChange={setData} disabled={busy}/>
    <div className="form-bottom">
      <span><Icon name="info" size={15}/>{t("缺失信息保留为未知，之后可修订。")}</span>
      <button className="button primary" disabled={busy} type="submit">{t("保存并整理问题")}<Icon name="arrow" size={17}/></button>
    </div>
  </form>
}

export function NewTopicPage({busy,canSuggest,onSuggest,onSave,onSettings}:{
  busy:boolean; canSuggest:boolean; onSuggest:(question:string)=>Promise<TopicDraft|undefined>;
  onSave:(brief:Brief,adoption?:TopicAdoption)=>void; onSettings?:()=>void
}) {
  const [data,setData]=useState<Brief>(EMPTY_BRIEF)
  const [consent,setConsent]=useState(false)
  const [manual,setManual]=useState(false)
  const [suggestion,setSuggestion]=useState<TopicDraft>()
  const [adoption,setAdoption]=useState<TopicAdoption>({})
  const usableQuestion=data.question.trim().length>0

  function changeQuestion(question:string) {
    setData({...data,question})
    if (question.trim() !== data.question.trim()) {
      setSuggestion(undefined)
      setAdoption({})
    }
  }

  async function generate() {
    const draft=await onSuggest(data.question.trim())
    if (draft) setSuggestion(draft)
  }

  const briefSuggestion=suggestion?.brief
  const frameSuggestion=suggestion?.frame

  return <>
    <SectionTitle eyebrow="" title={t("新建研究课题")} description={t("先写下一个问题，再选择生成建议或手动填写。")}/>
    <form className="panel brief-form topic-composer" onSubmit={event=>{
      event.preventDefault()
      if (!busy && manual && usableQuestion && data.title.trim().length>=2) onSave(data,adoption)
    }}>
      <div className="form-intro">
        <h3>{t("研究问题")}</h3>
        <button type="button" className="text-button" disabled={busy} onClick={()=>changeQuestion(t(EXAMPLE.question))}>
          <Icon name="flask" size={15}/>{t("填入一个示例问题")}
        </button>
      </div>
      <QuestionInput value={data.question} onChange={changeQuestion} disabled={busy}/>
      <div className="topic-actions">
        {canSuggest ? <>
          <label className="checkbox-label">
            <input type="checkbox" checked={consent} disabled={busy} onChange={event=>setConsent(event.target.checked)}/>
            <span>{t("同意仅将研究问题发送给当前模型。")}</span>
          </label>
          <button type="button" className="button primary" disabled={!usableQuestion||!consent||busy} onClick={()=>void generate()}>
            <Icon name="network" size={17}/>{suggestion?t("重新生成建议"):t("生成课题与结构建议")}
          </button>
        </> : <div className="topic-model-notice">
          <span>{t("配置模型后可生成建议，也可先手动填写。")}</span>
          {onSettings && <button type="button" className="text-button" onClick={onSettings}>{t("打开模型设置")}</button>}
        </div>}
      </div>
      <div className="topic-manual">
        <button type="button" className="button ghost" aria-expanded={manual} aria-controls="manual-topic-definition"
          disabled={busy} onClick={()=>setManual(!manual)}>
          <Icon name="edit" size={16}/>{t("手动填写课题定义")}
        </button>
        {manual && <div id="manual-topic-definition">
          <BriefDefinitionInputs data={data} onChange={setData} disabled={busy}/>
          {adoption.frame_draft_id && <Notice>{t("已选用问题结构建议，下一步仍可编辑。")}
            <button className="text-button topic-remove-frame" type="button" disabled={busy}
              onClick={()=>setAdoption({...adoption,frame_draft_id:undefined})}>{t("改为手动定义问题结构")}</button>
          </Notice>}
          <div className="form-bottom">
            <span>{t("下一步可填写或编辑问题结构。")}</span>
            <button className="button primary" disabled={busy||!usableQuestion} type="submit">
              {t("保存并继续")}<Icon name="arrow" size={17}/>
            </button>
          </div>
        </div>}
      </div>
    </form>
    {suggestion && <section className="topic-suggestions" aria-label={t("生成的研究建议")}>
      <div className="topic-suggestions-header">
        <div><h2>{t("生成的研究建议")}</h2><p>{t("可用建议可分别采用。保存后可编辑并确认问题结构。")}</p></div>
        {briefSuggestion && frameSuggestion && <button type="button" className="button primary" disabled={busy}
          onClick={()=>onSave({...briefSuggestion,question:data.question},{brief_draft_id:suggestion.id,frame_draft_id:suggestion.id})}>
          {t("采用两项并继续")}<Icon name="arrow" size={17}/>
        </button>}
      </div>
      <div className="topic-suggestion-grid">
        <article className="panel topic-suggestion">
          <h3>{t("课题定义建议")}</h3>
          {briefSuggestion ? <>
            <dl className="brief-facts">
              <Fact label={t("课题名称")} value={briefSuggestion.title}/>
              <Fact label={t("研究目标")} value={briefSuggestion.goal}/>
              <Fact label={t("目前的方法 / 基线")} value={briefSuggestion.baseline}/>
              <Fact label={t("范围与约束")} value={briefSuggestion.constraints}/>
            </dl>
            {suggestion.grounding?.brief?.focus_quote&&<blockquote className="evidence-anchor">
              <small>{t('问句摘录')}</small>
              <p>{suggestion.grounding.brief.focus_quote}</p>
            </blockquote>}
            <button type="button" className="button secondary" disabled={busy} aria-pressed={adoption.brief_draft_id===suggestion.id}
              onClick={()=>{setData({...data,...briefSuggestion});setAdoption({...adoption,brief_draft_id:suggestion.id});setManual(true)}}>
              {adoption.brief_draft_id===suggestion.id?t("已采用课题定义"):t("采用课题定义")}
            </button>
          </> : <DraftIssues issues={suggestion.checks.brief.issues}/>}
        </article>
        <article className="panel topic-suggestion">
          <h3>{t("问题结构建议")}</h3>
          {frameSuggestion ? <>
            <dl className="brief-facts">
              <Fact label={t("目标研究领域")} value={frameSuggestion.domain}/>
              <Fact label={t("研究对象与组成部分")} value={frameSuggestion.entities.join(' · ')}/>
              <Fact label={t("已知或待检验的关系")} value={frameSuggestion.relations.join('\n')}/>
              <Fact label={t("能够观察或测量什么")} value={frameSuggestion.observables.join(' · ')}/>
              <Fact label={t("假设、资源与边界")} value={frameSuggestion.assumptions}/>
              <Fact label={t("待确认信息")} value={frameSuggestion.unknowns.join('\n')}/>
            </dl>
            {!!frameSuggestion.review_items?.length&&<p className="muted">
              {t('含 {0} 条可复核结构项。采用后可查看问句摘录、待验证假设和待明确项。',[frameSuggestion.review_items.length])}
            </p>}
            <button type="button" className="button secondary" disabled={busy} aria-pressed={adoption.frame_draft_id===suggestion.id}
              onClick={()=>{setAdoption({...adoption,frame_draft_id:suggestion.id});setManual(true)}}>
              {adoption.frame_draft_id===suggestion.id?t("已采用问题结构"):t("采用问题结构")}
            </button>
          </> : <DraftIssues issues={suggestion.checks.frame.issues}/>}
        </article>
      </div>
    </section>}
  </>
}
function DraftIssues({issues}:{issues:string[]}) {
  return <Notice tone="warning"><ul>{issues.map(issue=><li key={issue}>{t(issue)}</li>)}</ul></Notice>
}
function Fact({label, value}: {label: string; value: string}) {
  return <div><dt>{label}</dt><dd>{value || t("待补充")}</dd></div>
}

export function BriefPage({detail, onSave, onNext, onNavigate, busy}: {
  detail: Detail; onSave: (brief: Brief) => void; onNext?: () => void;
  onNavigate?: (page: number) => void; busy: boolean
}) {
  const [editing, setEditing] = useState(false)
  if (editing) return <>
    <SectionTitle eyebrow="" title={t("修订课题")} description={t("保存新版本后需要重新确认问题结构。")}
      action={<button className="button ghost" onClick={() => setEditing(false)}><Icon name="close" size={16}/>{t("取消编辑")}</button>}/>
    <BriefForm initial={detail.project} onSave={onSave} busy={busy}/>
  </>

  const latest = detail.discoveries?.[0]
  const pending = latest?.state === 'running' || latest?.state === 'queued'
  const mechanisms = latest?.result?.native_mechanisms?.length ?? 0
  const proposals = latest?.result?.published_candidate_ids?.length ?? 0
  const discoveryStatus = pending ? t("探索进行中") : latest?.result ? t("{0} 条机制 · {1} 个提案", [mechanisms, proposals]) : latest ? t("查看运行记录") : t("尚未发起探索")
  const links = [
    {page: 1, icon: 'network', title: t("问题结构"), note: detail.frame.confirmed ? t("已确认") : t("待确认")},
    {page: 2, icon: 'fork', title: t("迁移候选"), note: discoveryStatus},
    {page: 3, icon: 'flask', title: t("验证工作台"), note: t("{0} 次已完成验证", [detail.runs.filter(run => run.state === 'completed').length])},
    {page: 4, icon: 'archive', title: t("研究资产"), note: t("{0} 个已保存版本", [detail.assets.length])},
  ]
  return <div className="overview-grid">
    <section className="panel question-card">
      <div className="question-heading">
        <h2><Icon name="file" size={22}/>{t("研究问题")}</h2>
        <button className="button ghost small" disabled={busy} onClick={() => setEditing(true)}><Icon name="edit" size={16}/>{t("修订课题")}</button>
      </div>
      <p className="original-question">{detail.project.question}</p>
      <dl className="brief-facts">
        <Fact label={t("研究目标")} value={detail.project.goal}/>
        <Fact label={t("已有方法")} value={detail.project.baseline}/>
        <Fact label={t("范围与约束")} value={detail.project.constraints}/>
      </dl>
      <button className="button primary" disabled={busy} onClick={onNext}>
        <Icon name={detail.frame.confirmed ? 'fork' : 'network'} size={18}/>
        {detail.frame.confirmed ? latest ? t("查看跨领域探索") : t("进入跨领域探索") : t("查看并确认问题结构")}
        <Icon name="arrow" size={17}/>
      </button>
    </section>
    <aside className="panel research-shortcuts">
      <h2>{t("课题进度")}</h2>
      {links.map(link => <button className="shortcut" key={link.page} disabled={busy} onClick={() => onNavigate?.(link.page)}>
        <span className="shortcut-icon"><Icon name={link.icon} size={18}/></span>
        <span><strong>{link.title}</strong><small>{link.note}</small></span>
        <Icon name="next" size={16} className="shortcut-arrow"/>
      </button>)}
    </aside>
  </div>
}
