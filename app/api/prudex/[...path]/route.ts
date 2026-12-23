// Server-side proxy from the browser to the Prudex FastAPI backend.
// The backend address and API key live only on the server (PRUDEX_API_URL,
// PRUDEX_API_KEY), so the key never reaches the browser bundle and the
// browser never needs CORS access to the backend.
import type { NextRequest } from 'next/server';

// A full board can take a few minutes on a rate-limited model key.
export const maxDuration = 300;

const BACKEND_URL = (process.env.PRUDEX_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '');
const UPSTREAM_TIMEOUT_MS = 290_000;
// Only these backend paths are reachable through the proxy.
const ALLOWED_PATH = /^(generate-graph|live-intel|market-oracle|chat-node|interviews|boards(\/[A-Za-z0-9-]{8,64})?)$/;
const FORWARDED_HEADERS = ['content-type', 'x-prudex-client'] as const;

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: NextRequest, { params }: Context): Promise<Response> {
  const path = (await params).path.join('/');
  if (!ALLOWED_PATH.test(path)) return Response.json({ detail: 'Unknown API path.' }, { status: 404 });

  const headers = new Headers();
  for (const name of FORWARDED_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (process.env.PRUDEX_API_KEY) headers.set('x-api-key', process.env.PRUDEX_API_KEY);

  const hasBody = request.method !== 'GET' && request.method !== 'DELETE';
  try {
    const upstream = await fetch(`${BACKEND_URL}/api/${path}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      // Stop the backend work when the browser gives up or the platform limit nears.
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(UPSTREAM_TIMEOUT_MS)]),
      cache: 'no-store',
    });
    const body = upstream.status === 204 ? null : await upstream.arrayBuffer();
    return new Response(body, {
      status: upstream.status,
      headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
    });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === 'TimeoutError';
    return Response.json(
      { detail: timedOut ? 'The Prudex API took too long to answer.' : 'The Prudex API is unreachable.' },
      { status: timedOut ? 504 : 502 },
    );
  }
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const DELETE = forward;
