import {t} from './locale'
export type RecordData = Record<string, any>
let csrf = ''
let sessionRequest: Promise<RecordData> | undefined

type RequestOptions = RequestInit & { timeoutMs?: number }

async function send(path: string, options: RequestOptions) {
  const {timeoutMs, signal, ...init} = options
  const method = (init.method || 'GET').toUpperCase()
  const reading = method === 'GET' || method === 'HEAD'
  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  if (!reading) headers.set('X-CSRF-Token', csrf)

  const controller = new AbortController()
  const cancel = () => controller.abort()
  if (signal?.aborted) cancel()
  else signal?.addEventListener('abort', cancel, {once: true})
  const timer = window.setTimeout(cancel, timeoutMs ?? (reading ? 15_000 : 120_000))
  try {
    const response = await fetch('/api' + path, {...init, headers, credentials: 'same-origin', signal: controller.signal})
    const body = await response.json().catch(error => {
      if (response.ok || controller.signal.aborted) throw error
      return null
    })
    return {response, body}
  } catch (error) {
    if (signal?.aborted) throw error
    const message = controller.signal.aborted
      ? reading ? '读取超时，请重试' : '操作等待超时，请先核对研究记录再重试。'
      : '无法读取本机服务的响应，请确认工作台正在运行后重试。'
    throw new Error(t(message), {cause: error})
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', cancel)
  }
}

export async function request<T = any>(path: string, options: RequestOptions = {}): Promise<T> {
  const originalToken = csrf
  let result = await send(path, options)
  // Only the middleware's pre-operation rejections are safe to retry. Preserve
  // the original body and idempotency key, and retry at most once.
  if (path !== '/session' && (
    (result.response.status === 401 && result.body?.code === 'workspace_session_required') ||
    (result.response.status === 403 && result.body?.code === 'workspace_csrf_stale')
  )) {
    if (csrf === originalToken) await initialize()
    result = await send(path, options)
  }
  const {response, body} = result
  if (!response.ok) {
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((x: any) => t(String(x.msg).replace(/^Value error, /, ''))).join(' · ')
      : typeof body?.detail === 'string' ? t(body.detail) : ''
    throw new Error(detail || t("请求失败 ({0})", [response.status]))
  }
  return body
}

export function initialize() {
  if (!sessionRequest) {
    sessionRequest = request<RecordData>('/session', {timeoutMs: 10_000}).then(session => {
      if (typeof session?.csrf !== 'string' || !session.csrf) {
        throw new Error(t('无法连接 Hyper Science 工作区'))
      }
      csrf = session.csrf
      return session
    }).finally(() => { sessionRequest = undefined })
  }
  return sessionRequest
}

export const post = (path: string, body?: unknown, headers?: HeadersInit) => request(path, {
  method: 'POST', body: body === undefined ? undefined : JSON.stringify(body), headers,
})

export function upload(project: string, file: File, rights: string, nature = 'user_provided') {
  const data = new FormData()
  data.set('file', file); data.set('rights', rights); data.set('nature', nature)
  return request(`/projects/${project}/sources`, { method: 'POST', body: data })
}
