import type { Page, Request } from '@playwright/test';

/** A small demo project with one brainstorm session and a long assistant reply. */
export const REPLY =
  'Here is a review of chapter one. The opening at the harbor works: Ximena arriving at night ' +
  'sets the mood fast, and the fog lets you hide the city until the reveal. Two things to look ' +
  'at. First, the market scene repeats what the harbor already told us; you could cut it or ' +
  'move the argument with her brother into it. Second, the last page ends on dialogue. A silent ' +
  'wide panel of the storm rolling in would land harder and set up chapter two.';

const outline = {
  id: 3,
  title: 'Night Harbor',
  logline: '',
  created_at: '2026-11-29T00:00:00Z',
  updated_at: '2026-11-29T00:00:00Z',
  chapters: [{ id: 10, project_id: 3, position: 0, title: 'Arrival', summary: '', scenes: [] }],
};

const session = {
  id: 7,
  project_id: 3,
  channel: 'text',
  title: 'Chapter one review',
  started_at: '2026-11-29T00:00:00Z',
  ended_at: null,
};

const detail = {
  ...session,
  messages: [
    {
      id: 1,
      role: 'user',
      content: 'Can you review chapter one?',
      created_at: '2026-11-29T00:00:00Z',
    },
    { id: 2, role: 'assistant', content: REPLY, created_at: '2026-11-29T00:00:00Z' },
  ],
  proposals: [],
};

type Options = {
  /** Delay before the first spoken part arrives, to show "Preparing audio…". */
  firstPartDelayMs?: number;
};

/** Mock the backend. Returns the speech requests made, in order. */
export async function mockApi(page: Page, { firstPartDelayMs = 0 }: Options = {}) {
  const speech: Request[] = [];
  const json = (body: unknown) => ({ contentType: 'application/json', body: JSON.stringify(body) });
  const routes: Record<string, unknown> = {
    'GET /health': { status: 'ok' },
    'GET /api/projects/3/outline': outline,
    'GET /api/projects/3/sessions': [session],
    'GET /api/sessions/7': detail,
    'GET /api/sessions/7/cost': { session_id: 7, cost_usd: '0', records: 0 },
    'GET /api/messages/2/speech/parts': { parts: 2, characters: [260, REPLY.length - 261] },
  };

  await page.route(
    (url) => /^\/(api|health)(\/|$)/.test(url.pathname),
    async (route) => {
      const request = route.request();
      const { pathname } = new URL(request.url());
      const key = `${request.method()} ${pathname}`;
      if (key === 'POST /api/messages/2/speech') {
        speech.push(request);
        const part = new URL(request.url()).searchParams.get('part');
        if (part === '0' && firstPartDelayMs)
          await new Promise((r) => setTimeout(r, firstPartDelayMs));
        return route.fulfill({ contentType: 'audio/mpeg', body: Buffer.from('fake-mp3') });
      }
      if (key in routes) return route.fulfill(json(routes[key]));
      return route.fulfill({ status: 404, ...json({ detail: `Not mocked: ${key}` }) });
    },
  );
  return speech;
}
