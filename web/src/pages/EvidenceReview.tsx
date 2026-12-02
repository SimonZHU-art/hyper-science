import {useEffect, useState} from 'react'
import {post, request} from '../api'
import {Badge, Icon, Notice} from '../components'
import {t} from '../locale'
import {date} from '../shared'

type ReviewAction = 'include' | 'exclude' | 'annotate'
type Review = {
  seq: number | null
  state: 'included' | 'excluded'
  locators: string[]
  history: {seq: number; action: ReviewAction; locator?: string; quote?: string; reason: string; created: number}[]
}

const actionLabels: Record<ReviewAction, string> = {include: '恢复证据', exclude: '排除证据', annotate: '添加定位说明'}

type Props = {path: string; abstract?: string; locatorCount?:number; onChange?:()=>Promise<unknown>}

function EvidenceForm({path, abstract, locatorCount,onChange}: Props) {
  const [review, setReview] = useState<Review>()
  const [action, setAction] = useState<ReviewAction>('annotate')
  const [locator, setLocator] = useState('')
  const [quote, setQuote] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    request<Review>(path, {signal: controller.signal}).then(item => {
      if (controller.signal.aborted) return
      setReview(item)
      setLocator(current => item.locators.includes(current) ? current : item.locators[0] || '')
      setError('')
    }, error => {
      if (!controller.signal.aborted) setError(error.message)
    })
    return () => controller.abort()
  }, [path, reload, locatorCount])

  async function save() {
    if (!review || busy) return
    setBusy(true)
    setError('')
    try {
      const updated = await post(path, {action, reason:reason.trim(), expected_seq:review.seq,
        ...(action === 'annotate' ? {locator, quote:quote.trim()} : {})})
      setReview(updated)
      setAction('annotate')
      setReason('')
      setQuote('')
      await onChange?.()
    } catch (error) {
      setError(error instanceof Error ? error.message : t("请求失败 ({0})", ['–']))
    } finally {
      setBusy(false)
    }
  }

  return <div className="disclosure-content evidence-review">
    {error && <Notice tone="warning">{error} <button type="button" className="text-button" onClick={() => setReload(value => value + 1)}>{t("重新读取证据")}</button></Notice>}
    {!review && !error && <p role="status">{t("正在读取证据记录…")}</p>}
    {review && <>
      <Badge tone={review.state === 'excluded' ? 'amber' : 'teal'}>
        {t(review.state === 'excluded' ? "已排除为证据" : "可供证据核查")}
      </Badge>
      <form onSubmit={event => {event.preventDefault(); void save()}}>
        <label className="field"><span>{t("证据操作")}</span>
          <select value={action} onChange={event => setAction(event.target.value as ReviewAction)}>
            <option value="annotate">{t(actionLabels.annotate)}</option>
            {review.state === 'excluded' ? <option value="include">{t(actionLabels.include)}</option>
              : <option value="exclude">{t(actionLabels.exclude)}</option>}
          </select>
        </label>
        {action === 'annotate' && <>
          <label className="field"><span>{t("原文位置")}</span>
            <select value={locator} onChange={event => setLocator(event.target.value)} required>
              {review.locators.map(place => <option key={place} value={place}>
                {place === 'title' ? t("标题") : place === 'abstract' ? t("摘要") : place}
              </option>)}
            </select>
          </label>
          {abstract && <details className="utility-disclosure"><summary>{t("查看本轮取得的摘要")}</summary><p>{abstract}</p></details>}
          <label className="field"><span>{t("原文引句")}</span>
            <textarea value={quote} rows={2} onChange={event => setQuote(event.target.value)} maxLength={4000} required/>
          </label>
        </>}
        <label className="field"><span>{t("理由或更正说明")}</span>
          <textarea value={reason} rows={2} onChange={event => setReason(event.target.value)} maxLength={2000} required/>
        </label>
        <button className="button secondary small" type="submit" disabled={busy || reason.trim().length < 2 ||
          (action === 'annotate' && (!locator || !quote.trim()))}>{t("保存证据决定")}</button>
      </form>
      {!!review.history.length && <ol>
        {review.history.map(entry => <li key={entry.seq}>
          <small>{t(actionLabels[entry.action])} · {date(entry.created)}</small>
          <p>{entry.reason}</p>
          {entry.quote && <blockquote>{entry.quote}</blockquote>}
        </li>)}
      </ol>}
    </>}
  </div>
}

export function EvidenceReview({path, abstract, locatorCount,onChange}: Props) {
  const [open, setOpen] = useState(false)
  return <details className="utility-disclosure" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary><Icon name="check" size={16}/>{t("复核证据")}<Icon name="chevron" size={16} className="disclosure-chevron"/></summary>
    {open && <EvidenceForm key={path} path={path} abstract={abstract} locatorCount={locatorCount} onChange={onChange}/>}
  </details>
}
