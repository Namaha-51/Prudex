// Browser-side client for the Prudex API. Every call goes through the Next.js
// proxy at /api/prudex, which adds the server-held API key.

const API_PREFIX = '/api/prudex';
const CLIENT_ID_KEY = 'prudex_client_id';

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = 'ApiError';
  }
}

/** Anonymous id for this browser; it owns the boards saved from here. */
export function clientId(): string {
  let id = window.localStorage.getItem(CLIENT_ID_KEY);
  if (!id) {
    id = crypto.randomUUID();
    window.localStorage.setItem(CLIENT_ID_KEY, id);
  }
  return id;
}

async function errorMessage(response: Response): Promise<string> {
  const body = await response.json().catch(() => null) as { detail?: unknown } | null;
  if (typeof body?.detail === 'string') return body.detail;
  return `The Prudex API returned ${response.status}.`;
}

/** Fetch an API path such as 'generate-graph' or 'boards/abc'; throws ApiError on a non-2xx answer. */
export async function apiFetch<T>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-Prudex-Client': clientId() };
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${API_PREFIX}/${path.replace(/^\/+/, '')}`, {
    method: init.method ?? (init.body === undefined ? 'GET' : 'POST'),
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    signal: init.signal,
  });
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  return (response.status === 204 ? undefined : await response.json()) as T;
}
