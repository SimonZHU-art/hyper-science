import {t} from '../locale'
import type {Language} from '../locale'
import {useEffect, useState} from 'react'
import {post, request} from '../api'
import {Badge, Icon, Notice} from '../components'
import {validBudget} from '../discoveryBudget'
import type {DiscoveryBudget} from '../discoveryBudget'
import {BudgetFields} from './BudgetFields'

export interface WorkspacePreferences {
  model: {
    base_url: string; model: string | null; configured: boolean; editable: boolean
    source: 'workspace' | 'environment' | 'legacy' | 'none'
  }
  models: {id: string; label: string; base_url: string; model: string}[]
  active_model: string | null
  fallback: {base_url: string; model: string | null; configured: boolean; source: 'environment' | 'legacy'}
  saved_model?: string
  discovery_defaults: DiscoveryBudget
  factory_discovery_defaults: DiscoveryBudget
}

const connectionSource = {
  workspace: '工作台配置',
  environment: '本机环境变量',
  legacy: '既有本机配置',
  none: '未配置',
}

type Feedback = {text: string; failure?: boolean}

export function SettingsPage({language, onLanguage, onUpdate}: {
  language: Language; onLanguage: (value: Language) => void; onUpdate: (data: WorkspacePreferences) => void
}) {
  const [settings, setSettings] = useState<WorkspacePreferences>()
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [key, setKey] = useState('')
  const [editId, setEditId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [providerPreset, setProviderPreset] = useState('')
  const [budget, setBudget] = useState<DiscoveryBudget>()
  const [loadingError, setLoadingError] = useState('')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [pending, setPending] = useState('')
  const [modelFeedback, setModelFeedback] = useState<Feedback>()
  const [budgetFeedback, setBudgetFeedback] = useState<Feedback>()
  const [confirmRemove, setConfirmRemove] = useState(false)

  function showConnection(data: WorkspacePreferences, id: string | null, useFallback = false) {
    const connection = data.models.find(item => item.id === id)
    setEditId(connection?.id || null)
    setName(connection?.label || '')
    setProviderPreset('')
    setBaseUrl(connection?.base_url || (useFallback ? data.fallback.base_url : ''))
    setModel(connection?.model || (useFallback ? data.fallback.model || '' : ''))
    setKey('')
    setConfirmRemove(false)
  }

  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    request<WorkspacePreferences>('/settings', {signal}).then(data => {
      if (signal.aborted) return
      setSettings(data)
      showConnection(data, data.active_model, true)
      setBudget(data.discovery_defaults)
    }).catch(error => { if (!signal.aborted) setLoadingError(error.message) })
    return () => controller.abort()
  }, [loadAttempt])

  const saved = settings?.model
  const editing = settings?.models.find(item => item.id === editId)
  const address = baseUrl.trim().replace(/\/+$/, '').replace(/\/chat\/completions$/, '')
  const sameAddress = address === (editing?.base_url || settings?.fallback?.base_url)
  const hasNewKey = !!key.trim()
  const canUseExistingKey = sameAddress && (!!editing || !!settings?.fallback.configured)
  const canTest = !pending && !!address && !!model.trim() && (hasNewKey || canUseExistingKey)
  const canSave = canTest && saved?.editable && (hasNewKey || !!editing)
  const payload = {id: editId, label: name, base_url: baseUrl, model, api_key: key}

  async function perform(label: string, report: (message: Feedback) => void, action: () => Promise<string>) {
    setPending(label)
    report({text: label})
    try { report({text: await action()}) }
    catch (error) { report({text: error instanceof Error ? error.message : t("操作失败，请重试"), failure: true}) }
    finally { setPending('') }
  }

  async function saveConnection(remove = false) {
    await perform(remove ? t("正在移除已保存连接…") : t("正在保存连接…"), setModelFeedback, async () => {
      const data = remove ? await request<WorkspacePreferences>(`/settings/model/${editId}`, {method: 'DELETE'})
        : await request<WorkspacePreferences>('/settings/model', {method: 'PUT', body: JSON.stringify(payload)})
      setSettings(data)
      showConnection(data, data.saved_model || data.active_model, true)
      onUpdate(data)
      return remove ? t("已移除已保存的连接。") : t("已保存模型连接。可在「当前使用的模型」中选择。")
    })
  }

  async function switchConnection(id: string | null) {
    await perform(t("正在切换当前模型…"), setModelFeedback, async () => {
      const data = await request<WorkspacePreferences>('/settings/model/active', {method: 'PUT', body: JSON.stringify({id})})
      setSettings(data)
      showConnection(data, id, true)
      onUpdate(data)
      return t("已切换。新发起的模型任务将使用所选连接。")
    })
  }

  async function saveBudget(value: DiscoveryBudget) {
    await perform(t("正在保存默认预算…"), setBudgetFeedback, async () => {
      const data = await request<WorkspacePreferences>('/settings/discovery', {method: 'PUT', body: JSON.stringify(value)})
      setSettings(data)
      setBudget(data.discovery_defaults)
      onUpdate(data)
      return t("已保存，新一轮探索将使用此预算作为起点。")
    })
  }

  return <div className="workspace-settings">
    <header className="project-heading">
      <div><h1>{t("设置")}</h1><p>{t("管理本机工作区使用的模型和新一轮探索的默认预算。")}</p></div>
    </header>
    <section className="panel settings-language" aria-labelledby="language-settings-title">
      <div>
        <h2 id="language-settings-title">{t('界面语言')}</h2>
        <p>{t('切换后立即生效，已有课题和研究记录保留原文。')}</p>
      </div>
      <select aria-label={t('选择界面语言')} value={language} onChange={event => onLanguage(event.target.value as Language)}>
        <option value="zh-CN" lang="zh-CN">简体中文</option>
        <option value="en" lang="en">English</option>
      </select>
    </section>
    {loadingError && <div className="error-banner" role="alert">
      <span>{loadingError}</span>
      <button type="button" className="button ghost small" onClick={() => {
        setLoadingError('')
        setLoadAttempt(value => value + 1)
      }}>{t('重试连接')}</button>
    </div>}
    {!settings && !loadingError && <div className="loading-state" role="status"><span className="spinner"/>{t("正在读取设置…")}</div>}
    {settings && saved && budget && <div className="settings-grid">
      <section className="panel settings-card" aria-labelledby="model-settings-title">
        <div className="settings-card-heading">
          <span className="feature-icon"><Icon name="network" size={21}/></span>
          <div><h2 id="model-settings-title">{t("模型连接")}</h2><p>{t(connectionSource[saved.source])}</p></div>
          <Badge tone={saved.configured ? 'teal' : 'amber'}>{saved.configured ? t("已配置") : t("待配置")}</Badge>
        </div>
        {!saved.editable && <Notice>{t("当前系统通过服务端环境变量管理模型连接。")}</Notice>}
        <label className="field"><span>{t("当前使用的模型")}</span>
          <select value={settings.active_model || ''} disabled={!!pending}
            onChange={event => void switchConnection(event.target.value || null)}>
            <option value="">{settings.fallback.configured ? settings.fallback.model + ' · ' + t(connectionSource[settings.fallback.source]) : t("本机后备配置（未配置）")}</option>
            {settings.models.map(item => <option key={item.id} value={item.id}>{item.label} · {item.model}</option>)}
          </select>
        </label>
        <div className="settings-editor-heading">
          <h3>{editing ? t("编辑已保存连接") : t("添加模型连接")}</h3>
          {settings.models.length > 0 && <button type="button" className="text-button" disabled={!!pending}
            onClick={() => {showConnection(settings, null); setModelFeedback(undefined)}}>
            <Icon name="plus" size={16}/>{t("新增模型")}</button>}
        </div>
        {settings.models.length > 0 && <label className="field"><span>{t("选择要编辑的连接")}</span>
          <select value={editId || ''} disabled={!!pending}
            onChange={event => {showConnection(settings, event.target.value || null); setModelFeedback(undefined)}}>
            <option value="">{t("新增连接")}</option>
            {settings.models.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>}
        <form onSubmit={event => {event.preventDefault(); if (canSave) void saveConnection()}}>
          {!editing && saved.editable && <label className="field"><span>{t("服务商模板")}</span>
            <select value={providerPreset} disabled={!!pending} onChange={event => {
              const presets: Record<string, readonly [string,string]> = {
                DeepSeek: ['https://api.deepseek.com','deepseek-flash'],
                Kimi: ['https://api.moonshot.cn/v1',''],
                Qwen: ['', ''],
                Ollama: ['http://127.0.0.1:11434/v1',''],
              }
              const provider = event.target.value
              const [base, modelName] = presets[provider] || ['', '']
              setProviderPreset(provider)
              setName(provider); setBaseUrl(base); setModel(modelName); setKey(provider === 'Ollama' ? 'ollama' : '')
              setModelFeedback(undefined)
            }}>
              <option value="">{t("自定义兼容服务")}</option>
              <option value="DeepSeek">DeepSeek</option>
              <option value="Kimi">Kimi</option>
              <option value="Qwen">{t("Qwen / 阿里云百炼")}</option>
              <option value="Ollama">{t("Ollama（本机）")}</option>
            </select>
          </label>}
          <label className="field"><span>{t("连接名称（可选）")}</span>
            <input value={name} disabled={!!pending || !saved.editable} maxLength={80} onChange={event => setName(event.target.value)}/>
          </label>
          <label className="field"><span>{t("API 基础地址")}</span>
            <input value={baseUrl} type="url" placeholder="https://api.deepseek.com" autoComplete="off"
              disabled={!!pending || !saved.editable} required maxLength={500}
              onChange={event => {setBaseUrl(event.target.value); setModelFeedback(undefined)}}/>
            <small>{providerPreset === 'Qwen' ? t('填写百炼控制台中的工作空间兼容地址。')
              : t("使用服务商的兼容接口基础地址，包含所需的版本路径，例如 /v1。")}</small>
          </label>
          <label className="field"><span>{t("模型名")}</span>
            <input value={model} placeholder={t("服务商提供的模型 ID")} autoComplete="off" disabled={!!pending || !saved.editable}
              required maxLength={160} onChange={event => {setModel(event.target.value); setModelFeedback(undefined)}}/>
          </label>
          <label className="field"><span>{t("API 密钥")}</span>
            <input value={key} type="password" autoComplete="new-password" disabled={!!pending || !saved.editable}
              placeholder={canUseExistingKey ? t("留空可复用当前密钥进行测试") : t("输入此地址对应的密钥")}
              maxLength={2048} onChange={event => {setKey(event.target.value); setModelFeedback(undefined)}}/>
            <small>{editing && sameAddress
              ? t("留空可保留已加密保存的密钥。") : t("首次保存到工作台或更换 API 地址，需要输入对应密钥。")}</small>
          </label>
          <div className="settings-actions">
            <button className="button primary" type="submit" disabled={!canSave}>{t("保存连接")}</button>
            <button className="button secondary" type="button" disabled={!canTest} onClick={() => {
              void perform(t("正在测试连接…"), setModelFeedback, async () => {
                await post('/settings/model/test', payload)
                return t("测试通过，模型服务已返回聊天补全结果。")
              })
            }}>{t("测试连接")}</button>
            {editing && <button type="button" className="text-button" disabled={!!pending}
              onClick={() => setConfirmRemove(true)}>{t("移除连接")}</button>}
          </div>
          <p className="settings-help">{t("测试发送一条固定短消息，可能产生少量模型用量。")}</p>
        </form>
        {confirmRemove && <div className="settings-confirm">
          <p>{t("移除工作台保存的连接？如有环境变量或既有本机配置，将继续使用。")}</p>
          <div className="settings-actions">
            <button className="button ghost" disabled={!!pending} onClick={() => setConfirmRemove(false)}>{t("取消")}</button>
            <button className="button secondary" disabled={!!pending} onClick={() => void saveConnection(true)}>{t("确认移除")}</button>
          </div>
        </div>}
        {modelFeedback && <p className={`settings-feedback ${modelFeedback.failure ? 'failed' : ''}`}
          role={modelFeedback.failure ? 'alert' : 'status'}>{modelFeedback.text}</p>}
      </section>
      <section className="panel settings-card" aria-labelledby="budget-settings-title">
        <div className="settings-card-heading">
          <span className="feature-icon"><Icon name="settings" size={21}/></span>
          <div><h2 id="budget-settings-title">{t("探索默认预算")}</h2><p>{t("每次新探索都可以临时调整。")}</p></div>
        </div>
        <form onSubmit={event => {
          event.preventDefault()
          if (validBudget(budget)) void saveBudget(budget)
        }}>
          <BudgetFields value={budget} onChange={value => {setBudget(value); setBudgetFeedback(undefined)}} disabled={!!pending}/>
          <div className="settings-actions">
            <button className="button primary" type="submit" disabled={!!pending || !validBudget(budget)}>{t("保存默认预算")}</button>
            <button className="button ghost" type="button" disabled={!!pending} onClick={() => {
              setBudget(settings.factory_discovery_defaults)
              setBudgetFeedback({text: t("已填入初始预算，保存后生效。")})
            }}>{t("填入初始预算")}</button>
          </div>
        </form>
        {budgetFeedback && <p className={`settings-feedback ${budgetFeedback.failure ? 'failed' : ''}`}
          role={budgetFeedback.failure ? 'alert' : 'status'}>{budgetFeedback.text}</p>}
      </section>
    </div>}
  </div>
}
