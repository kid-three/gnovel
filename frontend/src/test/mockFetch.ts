import { vi } from 'vitest';

type Handler = (request: Request) => unknown;
type Routes = Record<string, Handler | object>;

/**
 * Stub global fetch. Keys are "METHOD /path" (e.g. "GET /api/projects").
 * A value is a JSON body, or a function returning a body or a Response.
 * Unmatched requests get a 404 so tests notice them.
 */
export function mockFetch(routes: Routes) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(String(input), init);
    const key = `${request.method} ${new URL(request.url).pathname}`;
    const route = routes[key];
    if (route === undefined) return new Response(JSON.stringify({ detail: key }), { status: 404 });
    const body = typeof route === 'function' ? await (route as Handler)(request) : route;
    if (body instanceof Response) return body;
    return new Response(body === null ? null : JSON.stringify(body), {
      status: body === null ? 204 : 200,
      headers: { 'Content-Type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}
