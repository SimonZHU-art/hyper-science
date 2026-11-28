export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method, headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch { throw new ApiError('network', 'The local service could not be reached.'); }
  let result;
  try { result = await response.json(); }
  catch { throw new ApiError('invalid_response', 'The local service returned an unreadable response.'); }
  if (!response.ok) throw new ApiError(result.error?.code ?? 'internal_error', result.error?.message ?? 'Request failed.');
  return result as T;
}

export function readSetting(key: string, fallback: string): string {
  try { return localStorage.getItem(`hyperscience.${key}`) ?? fallback; } catch { return fallback; }
}
export function saveSetting(key: string, value: string) {
  try { localStorage.setItem(`hyperscience.${key}`, value); } catch { /* Session state remains usable without storage. */ }
}
