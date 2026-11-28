import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, ApiError, readSetting, saveSetting } from './api';
import FrameEditor from './FrameEditor';
import SourcePanel from './SourcePanel';
import type { Frame, Language, Snapshot, SourceVersion, Topic, TopicSummary } from './types';

const emptyIntake = { title: '', question: '', field: '', comparison: '', constraints: '' };
type Notice = [string, string];

export default function App() {
  const [language, setLanguage] = useState<Language>(() => readSetting('language', 'zh') === 'en' ? 'en' : 'zh');
  const [reviewer, setReviewer] = useState(() => readSetting('reviewer', 'local-researcher'));
  const [topics, setTopics] = useState<TopicSummary[]>([]);
  const [topic, setTopic] = useState<Topic | null>(null);
  const [frame, setFrame] = useState<Frame | null>(null);
  const [sources, setSources] = useState<SourceVersion[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [intake, setIntake] = useState(emptyIntake);
  const [conditionName, setConditionName] = useState('');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const lock = useRef(false);
  const t = (zh: string, en: string) => language === 'zh' ? zh : en;
  const dirty = !!topic && (JSON.stringify(frame) !== JSON.stringify(topic.draft.frame) || !!conditionName.trim());
  const intakeDirty = !topic && Object.values(intake).some(Boolean);

  useEffect(() => { document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en'; saveSetting('language', language); }, [language]);
  useEffect(() => { saveSetting('reviewer', reviewer); }, [reviewer]);
  useEffect(() => {
    if (!dirty && !intakeDirty) return;
    const preventLoss = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', preventLoss);
    return () => window.removeEventListener('beforeunload', preventLoss);
  }, [dirty, intakeDirty]);

  async function topicData(id: string) {
    const next = await api<Topic>(`/topics/${id}`);
    const records = await Promise.all(next.current_sources.map(s => api<SourceVersion>(`/topics/${id}/sources/${s.source_id}/versions/${s.version}`)));
    return { next, records };
  }
  function showTopic(next: Topic, records: SourceVersion[]) {
    setTopic(next); setFrame(next.draft.frame); setSources(records); setSnapshot(null); setIntake(emptyIntake); setConditionName('');
    saveSetting('selectedTopic', next.topic_id);
  }
  async function reloadTopic(id: string) { const { next, records } = await topicData(id); showTopic(next, records); }
  async function refreshList() { setTopics(await api<TopicSummary[]>('/topics')); }
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await api<TopicSummary[]>('/topics');
        const selected = list.find(item => item.topic_id === readSetting('selectedTopic', ''));
        const data = selected ? await topicData(selected.topic_id) : null;
        if (!cancelled) { setTopics(list); if (data) showTopic(data.next, data.records); }
      } catch (e) { if (!cancelled) setError(e instanceof ApiError ? e.code : 'internal_error'); }
      finally { if (!cancelled) setBusy(false); }
    })();
    return () => { cancelled = true; };
  }, []);

  async function run(action: () => Promise<void>) {
    if (lock.current || busy) return;
    lock.current = true; setBusy(true); setError(null); setNotice(null);
    try { await action(); }
    catch (e) { setError(e instanceof ApiError ? e.code : 'internal_error'); }
    finally { lock.current = false; setBusy(false); }
  }
  function canNavigate() {
    if (busy || lock.current) return false;
    if (dirty || intakeDirty) { setNotice(['有未保存内容。请先保存，或使用“撤销未保存修改”。', 'There are unsaved changes. Save first, or use “Discard unsaved changes”.']); return false; }
    return true;
  }
  function newTopic() {
    if (!canNavigate()) return;
    setTopic(null); setFrame(null); setSnapshot(null); setSources([]); setError(null); setNotice(null); saveSetting('selectedTopic', '');
  }
  function openTopic(id: string) { if (canNavigate()) void run(() => reloadTopic(id)); }
  function changeVersion(value: string) {
    if (!canNavigate() || !topic) return;
    if (value === 'draft') { setSnapshot(null); return; }
    void run(async () => setSnapshot(await api<Snapshot>(`/topics/${topic.topic_id}/frames/${value}`)));
  }
  function createTopic(event: FormEvent) {
    event.preventDefault();
    if (!intake.question.trim() || !intake.field.trim()) return;
    void run(async () => {
      const created = await api<Topic>('/topics', 'POST', {
        title: intake.title, original_question: intake.question,
        brief: { original_question: intake.question, comparison: intake.comparison, constraints: intake.constraints },
        frame: { target_field: intake.field, entities: [], observables: [], conditions: {}, relations: [] },
      });
      showTopic(created, []);
      await refreshList();
      setNotice(['问题原文已保存。接下来请填写并审阅研究框架。', 'The original question is saved. Define and review its research frame next.']);
    });
  }
  function importExample() {
    if (!canNavigate()) return;
    void run(async () => {
      const example = await api<unknown>('/examples/baseline');
      const created = await api<Topic>('/topics/import', 'POST', example);
      await reloadTopic(created.topic_id); await refreshList();
      setNotice(['已载入合成教学示例；它不是真实论文或已验证的研究结果。', 'Loaded a synthetic teaching example, not real papers or a validated research result.']);
    });
  }
  function saveDraft() {
    if (!topic || !frame) return;
    void run(async () => {
      await api(`/topics/${topic.topic_id}/draft`, 'PUT', { expected_revision: topic.draft.revision, frame });
      await reloadTopic(topic.topic_id);
      setNotice(['草稿修订已保存，尚未确认。', 'Draft revision saved; it is not yet confirmed.']);
    });
  }
  function confirmFrame() {
    if (!topic || dirty || !reviewer.trim()) return;
    void run(async () => {
      const saved = await api<Snapshot>(`/topics/${topic.topic_id}/frames`, 'POST', { expected_revision: topic.draft.revision, confirmed_by: reviewer });
      await reloadTopic(topic.topic_id); setSnapshot(saved);
      setNotice(['已保存确认版本。它记录你的审阅，不代表研究假设已经成立。', 'Confirmed version saved. It records your review, not proof that the hypothesis holds.']);
    });
  }
  function toggleSource(source: SourceVersion) {
    if (!topic || dirty || snapshot) return;
    void run(async () => {
      await api(`/topics/${topic.topic_id}/sources`, 'POST', { ...source.source, excluded: !source.source.excluded });
      await reloadTopic(topic.topic_id);
      setNotice(['来源新版本已保存。要纳入下一次框架确认，请先“另存为新修订”。', 'New source version saved. Save a new draft revision before confirming a frame with this update.']);
    });
  }
  function discard() {
    if (busy) return;
    if (topic) { void run(() => reloadTopic(topic.topic_id)); }
    else { setIntake(emptyIntake); setNotice(null); setError(null); }
  }
  const errorText = error === 'conflict' || error === 'integrity_conflict'
    ? t('记录已有新修订，或来源更新后需要新的框架修订。你的输入仍保留；重新载入后核对，必要时另存新修订再确认。', 'The record has a newer revision, or updated sources need a new draft revision. Your input is preserved. Reload, review and save a new revision before confirming.')
    : error === 'validation_error' || error === 'invalid_input'
      ? t('内容未通过检查。请检查研究领域、对象名称、指标和单位；修改后重新保存。', 'The content did not pass validation. Check the field, object labels, outcomes and units, then save again.')
      : error === 'not_found' ? t('没有找到这条记录。请从课题列表重新打开。', 'This record was not found. Reopen a topic from the list.')
        : t('暂时无法完成操作。请确认本地服务正在运行，再重试；你的输入仍保留。', 'The operation could not be completed. Check that the local service is running and retry; your input is preserved.');
  const displayed = snapshot?.frame ?? frame;
  const validFrame = !!frame?.target_field.trim() && frame.entities.length > 0 && frame.observables.length > 0 && frame.entities.every(e => e.label.trim()) && frame.observables.every(o => o.unit === null || o.unit.trim());
  const confirmedDraft = topic?.confirmed_versions.some(v => v.draft_revision === topic.draft.revision);

  return <div className="workbench">
    <a className="skip-link" href="#main">{t('跳到工作区', 'Skip to workspace')}</a>
    <aside className="sidebar">
      <div className="brand"><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M6 12 20 5l14 7-14 7Z M6 20l14 7 14-7 M6 28l14 7 14-7" /></svg><div>Hyper Science<span>超维科学</span></div></div>
      <div className="workspace-label">{t('研究工作台', 'RESEARCH WORKSPACE')}</div>
      <button className="primary new-topic" onClick={newTopic} disabled={busy}>{t('＋ 新建课题', '+ New topic')}</button>
      <nav aria-label={t('我的课题', 'My topics')} className="topic-nav"><h2>{t('我的课题', 'My topics')}<span>{topics.length}</span></h2>
        {!topics.length && <p className="rail-empty">{t('从一个值得追问的问题开始。', 'Begin with a question worth investigating.')}</p>}
        {topics.map(item => <button key={item.topic_id} className={`topic-button ${item.topic_id === topic?.topic_id ? 'selected' : ''}`} aria-current={item.topic_id === topic?.topic_id ? 'page' : undefined} disabled={busy} onClick={() => openTopic(item.topic_id)}>
          <span className="topic-dot" /><span>{item.title || item.original_question}</span>
        </button>)}
      </nav>
      <div className="sidebar-bottom"><details className="settings"><summary>{t('工作台设置', 'Workspace settings')}</summary>
        <label>{t('界面语言', 'Interface language')}<select aria-label={t('界面语言', 'Interface language')} value={language} onChange={e => setLanguage(e.target.value as Language)}><option value="zh">中文</option><option value="en">English</option></select></label>
        <label>{t('审阅记录署名', 'Review signature')}<input value={reviewer} onChange={e => setReviewer(e.target.value)} /></label>
        <p className="hint">{t('语言和署名保存在当前浏览器。切换语言不会改写研究内容。署名用于记录，不是身份认证。', 'Language and signature are saved in this browser. Switching language leaves research content unchanged. The signature is a record label, not authentication.')}</p>
      </details><p className="local-mode"><span />{t('本地工作区 · 离线研究记录', 'Local workspace · offline records')}</p></div>
    </aside>
    <main id="main" className="main" aria-busy={busy}>
      <header className="topbar"><span>WORKBENCH <span className="slash">/</span> {t('研究框架', 'RESEARCH FRAME')}</span><button className="language-toggle" aria-label={t('切换到英文', 'Switch to Chinese')} onClick={() => setLanguage(language === 'zh' ? 'en' : 'zh')}>{language === 'zh' ? 'EN' : '中文'}</button></header>
      <div className="page-title"><div><p className="eyebrow">{t('从问题出发，让依据可追溯', 'FROM A QUESTION TO A TRACEABLE FRAME')}</p><h1>{topic ? t('把研究问题说清楚', 'Make the question explicit') : t('研究，从一个问题开始', 'Research starts with a question')}</h1></div><span className="stage-marker">{t('阶段 01 / 问题与框架', 'STAGE 01 / QUESTION & FRAME')}</span></div>
      <div className="messages" aria-live="polite">{busy && <p className="status">{t('正在处理…', 'Working…')}</p>}{notice && <p className="status">{t(...notice)}</p>}</div>
      {error && <div role="alert" className="error"><p>{errorText}</p><button disabled={busy} onClick={() => void run(async () => { await refreshList(); if (!topic) setNotice(['已重新连接。', 'Connected again.']); })}>{t('重试连接', 'Retry connection')}</button>{topic && <button disabled={busy} onClick={discard}>{t('重新载入（丢弃未保存修改）', 'Reload (discard unsaved changes)')}</button>}</div>}
      {(dirty || intakeDirty) && <div className="unsaved"><span>{t('有未保存修改', 'Unsaved changes')}</span><button className="text-button" disabled={busy} onClick={discard}>{t('撤销未保存修改', 'Discard unsaved changes')}</button></div>}
      {!topic ? <div className="intake-layout"><section className="paper intake"><h2><span className="section-index">01</span>{t('你想研究什么？', 'What do you want to investigate?')}</h2><p className="intro">{t('先写下问题原文，再明确研究对象、观察指标与适用条件。', 'Keep the original question, then identify its objects, outcomes and conditions.')}</p>
        <form onSubmit={createTopic}><fieldset disabled={busy}>
          <label>{t('课题名称（可选）', 'Topic name (optional)')}<input value={intake.title} onChange={e => setIntake({ ...intake, title: e.target.value })} placeholder={t('给这次研究一个简短名称', 'A short name for this investigation')} /></label>
          <label>{t('研究问题原文', 'Original research question')}<textarea required rows={6} value={intake.question} onChange={e => setIntake({ ...intake, question: e.target.value })} placeholder={t('例如：暴雨造成道路中断时，预置应急物资能否缩短送达时间？在什么条件下？', 'For example: when heavy rain closes roads, can pre-positioned reserves reduce delivery time? Under what conditions?')} /></label>
          <p className="hint">{t('原文保存后不再改写。框架可以继续修订；问题发生改变时请新建课题。', 'The saved question stays verbatim. Revise its frame as you learn; create a new topic if the question changes.')}</p>
          <label>{t('研究领域', 'Research field')}<input required value={intake.field} onChange={e => setIntake({ ...intake, field: e.target.value })} placeholder={t('例如：应急物流', 'For example: Emergency logistics')} /></label>
          <div className="form-pair"><label>{t('比较对象（可选）', 'Comparison (optional)')}<input value={intake.comparison} onChange={e => setIntake({ ...intake, comparison: e.target.value })} placeholder={t('例如：按需调度与提前预置', 'On-demand dispatch vs. pre-positioning')} /></label>
            <label>{t('已知约束（可选）', 'Known constraints (optional)')}<input value={intake.constraints} onChange={e => setIntake({ ...intake, constraints: e.target.value })} placeholder={t('例如：车队规模固定', 'For example: fixed fleet size')} /></label></div>
          <div className="form-actions"><button className="primary" type="submit" disabled={!intake.question.trim() || !intake.field.trim()}>{t('保存问题，开始审阅', 'Save question & review')}</button></div>
        </fieldset></form></section>
        <aside className="guide"><p className="eyebrow">{t('这一阶段做什么', 'IN THIS STAGE')}</p><h2>{t('先对齐问题，再寻找启发。', 'Frame the question before seeking inspiration.')}</h2><ol><li><strong>{t('保留原意', 'Keep the original meaning')}</strong><p>{t('问题原文是后续每次判断的共同起点。', 'The original question is the starting point for later judgments.')}</p></li><li><strong>{t('暴露不确定性', 'Expose uncertainty')}</strong><p>{t('哪些条件还未知？哪些结果真正可观察？', 'Which conditions are unknown? Which outcomes can you actually observe?')}</p></li><li><strong>{t('留下审阅记录', 'Keep a review record')}</strong><p>{t('确认一个版本，保留当时的框架与来源。', 'Confirm a version to preserve the frame and sources you reviewed.')}</p></li></ol>
          <div className="example-block"><span className="badge caution">{t('教学示例', 'TEACHING EXAMPLE')}</span><h3>{t('暴雨中的应急物流', 'Emergency logistics in heavy rain')}</h3><p>{t('用合成问题和来源体验完整审阅流程。', 'Explore the review workflow with synthetic inputs and sources.')}</p><button disabled={busy || intakeDirty} onClick={importExample}>{t('载入示例', 'Load example')} <span aria-hidden="true">↗</span></button></div>
        </aside></div> : <>
        <section className="paper question-panel"><div className="section-heading"><h2><span className="section-index">01</span>{t('问题原文', 'Original question')}</h2><span className="badge">{t('原文保留', 'Verbatim record')}</span></div><h3 className="topic-title">{topic.title || t('未命名课题', 'Untitled topic')}</h3><p className="original-question">{topic.original_question}</p>
          {['comparison', 'constraints', 'baseline'].map(key => typeof topic.brief[key] === 'string' && topic.brief[key] ? <p className="brief-detail" key={key}><strong>{key === 'comparison' ? t('比较对象', 'Comparison') : key === 'constraints' ? t('约束', 'Constraints') : t('基线', 'Baseline')} · </strong>{String(topic.brief[key])}</p> : null)}
        </section>
        <section className="paper frame-panel"><div className="section-heading"><h2><span className="section-index">02</span>{t('审阅研究框架', 'Review the frame')}</h2><label className="version-picker">{t('查看版本', 'View version')}<select aria-label={t('查看版本', 'View version')} disabled={busy} value={snapshot ? String(snapshot.version) : 'draft'} onChange={e => changeVersion(e.target.value)}><option value="draft">{t('当前草稿', 'Current draft')} · r{topic.draft.revision}</option>{topic.confirmed_versions.map(v => <option key={v.version} value={String(v.version)}>{t('已确认', 'Confirmed')} · v{v.version}</option>)}</select></label></div>
          {snapshot ? <p className="version-note">{t('历史版本，只读。', 'Read-only historical version.')} v{snapshot.version} · {snapshot.confirmed_by} · {new Date(snapshot.confirmed_at).toLocaleString(language === 'zh' ? 'zh-CN' : 'en-US')}</p> : <p className="version-note">{t('可编辑草稿', 'Editable draft')} · r{topic.draft.revision} {confirmedDraft && `· ${t('此修订已有确认记录', 'This revision has a confirmed record')}`}</p>}
          {displayed && <FrameEditor key={`${topic.topic_id}-${snapshot?.version ?? 'draft'}`} frame={displayed} readOnly={!!snapshot} busy={busy} t={t} conditionName={conditionName} onConditionNameChange={setConditionName} onChange={next => { setFrame(next); setNotice(null); }} />}
          {!snapshot ? <div className="review-actions"><p className="hint">{conditionName.trim() ? t('请先添加或清空尚未添加的条件，再保存框架。', 'Add or clear the pending condition before saving the frame.') : dirty ? t('先保存修改，再确认版本。', 'Save your changes before confirming.') : !validFrame ? t('填写对象名称，并至少添加一个观察指标后才能确认。', 'Name the objects and add at least one outcome before confirming.') : t('确认会保留当前框架和来源版本；未核实的单位仍会标为未知。', 'Confirmation pins the frame and sources. Units without clear support remain unknown.')}</p><div className="button-row"><button disabled={busy || !!conditionName.trim() || !frame?.target_field.trim() || !frame.entities.every(e => e.label.trim())} onClick={saveDraft}>{dirty || !confirmedDraft ? t('保存草稿', 'Save draft') : t('另存为新修订', 'Save new revision')}</button><button className="primary" disabled={busy || dirty || !validFrame || !reviewer.trim()} onClick={confirmFrame}>{t('确认此框架', 'Confirm this frame')}</button></div></div> : <div className="review-actions"><p className="hint">{t('确认记录可以回看；后续编辑不会改变这一版。', 'This record stays available; later edits cannot change this version.')}</p><button disabled={busy} onClick={() => setSnapshot(null)}>{t('返回当前草稿', 'Return to current draft')}</button></div>}
        </section>
        <SourcePanel sources={snapshot?.sources ?? sources} historical={!!snapshot} disabled={busy || dirty} t={t} onToggle={toggleSource} />
      </>}
      <footer className="page-footer"><span>Hyper Science · {t('问题、依据、条件', 'Questions, evidence, conditions')}</span><span>{t('当前开放：框架审阅 · 机制发现与实验验证将在后续加入', 'Available now: frame review · mechanism discovery and validation come later')}</span></footer>
    </main>
  </div>;
}
