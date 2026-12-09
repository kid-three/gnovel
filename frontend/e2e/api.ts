import type { Page, Request } from '@playwright/test';

/*
 * A demo project the browser tests show on every page: chapters, scenes, panels with images,
 * a brainstorm session with a long reply, usage and models. Long Spanish titles on purpose,
 * to catch text that does not fit a narrow phone.
 */

export const REPLY =
  'Here is a review of chapter one. The opening at the harbor works: Ximena arriving at night ' +
  'sets the mood fast, and the fog lets you hide the city until the reveal.\n\n' +
  'Two things to look at:\n\n' +
  '- **The market scene** repeats what the harbor already told us; cut it or move the ' +
  'argument with her brother into it.\n' +
  '- **The last page** ends on dialogue. A silent wide panel of the storm would land harder.\n\n' +
  'Questions:\n1. How old is José?\n2. Who builds the weapons?';

const at = '2026-11-29T00:00:00Z';

const project = {
  id: 3,
  title: 'Night Harbor',
  logline: 'A smuggler’s daughter comes home to Veracruz the night a storm closes the port.',
  created_at: at,
  updated_at: at,
};

const panel = (id: number, position: number, description: string, dialogue = '') => ({
  id,
  scene_id: 20,
  position,
  description,
  dialogue,
  dialogue_en: '',
});

const outline = {
  ...project,
  unsorted: [
    {
      id: 25,
      chapter_id: 99,
      position: 0,
      title: 'La promesa en el mercado de Sonora',
      summary: 'Not placed yet.',
      panels: [],
    },
  ],
  chapters: [
    {
      id: 10,
      project_id: 3,
      position: 0,
      title: 'Arrival',
      summary: 'Ximena lands at night and finds the house empty.',
      scenes: [
        {
          id: 20,
          chapter_id: 10,
          position: 0,
          title: 'El muelle de los contrabandistas',
          summary: 'Fog over the harbor; a boat with no lights.',
          panels: [
            panel(30, 0, 'Wide shot: the harbor in fog, one lamp on the pier.'),
            panel(
              31,
              1,
              'Close on Ximena stepping off the boat, duffel bag on her shoulder.',
              '¿Y ahora qué, güey? Nadie vino por mí.',
            ),
          ],
        },
      ],
    },
    {
      id: 11,
      project_id: 3,
      position: 1,
      title: 'La tormenta que cerró el puerto de Veracruz',
      summary: '',
      scenes: [],
    },
  ],
};

const session = {
  id: 7,
  project_id: 3,
  channel: 'text',
  title: 'Chapter one review, with notes on pacing',
  started_at: at,
  ended_at: null,
};

const detail = {
  ...session,
  messages: [
    { id: 1, role: 'user', content: 'Can you review chapter one?', created_at: at },
    { id: 2, role: 'assistant', content: REPLY, created_at: at },
  ],
  proposals: [
    {
      id: 50,
      project_id: 3,
      session_log_id: 7,
      message_id: 2,
      summary: 'Add a silent storm panel at the end of chapter one',
      operations: [
        { op: 'add_scene', chapter_id: 10, title: 'La tormenta', summary: '', panels: [] },
      ],
      status: 'pending',
      created_at: at,
      resolved_at: null,
    },
  ],
};

const image = (id: number, panelId: number, version: number, approved: boolean) => ({
  id,
  panel_id: panelId,
  version,
  status: 'ready',
  error: '',
  kind: 'new',
  prompt: 'A foggy harbor at night, one lamp on the pier, ink and wash',
  instruction: '',
  source_version_id: null,
  aspect_ratio: '4:3',
  model: 'flux-kontext-pro',
  seed: 42,
  cost_usd: '0.040000',
  is_approved: approved,
  created_at: at,
  image_url: `/media/projects/3/panels/${panelId}/v${version}-${id}.png`,
});

const usage = {
  days: 30,
  project_id: null,
  total_usd: '1.234000',
  calls: 12,
  by_service: [
    { key: 'flux', cost_usd: '0.800000', calls: 20 },
    { key: 'openrouter', cost_usd: '0.400000', calls: 8 },
  ],
  by_mode: [{ key: 'live_chat', cost_usd: '0.400000', calls: 8 }],
  by_model: [{ key: 'anthropic/claude-sonnet-5.5', cost_usd: '0.400000', calls: 8 }],
  by_task: [{ key: 'panel_image', cost_usd: '0.800000', calls: 20 }],
  by_day: [
    { day: '2026-11-30', cost_usd: '0.434000' },
    { day: '2026-12-01', cost_usd: '0.800000' },
  ],
  top_sessions: [
    {
      session_id: 7,
      project_id: 3,
      title: session.title,
      channel: 'text',
      cost_usd: '0.310000',
      calls: 4,
    },
  ],
  recent: [
    {
      id: 1,
      created_at: '2026-12-01T10:00:00Z',
      project_id: 3,
      session_log_id: null,
      service: 'flux',
      mode: 'image',
      model: 'flux-kontext-pro',
      task: 'panel_image',
      input_tokens: null,
      output_tokens: null,
      audio_seconds: null,
      characters: null,
      images: 1,
      cost_usd: '0.040000',
    },
  ],
};

const deepgram = {
  start: '2026-11-25',
  end: '2026-12-01',
  recorded: { stt_minutes: '0.05', tts_characters: 387, calls: 2, cost_usd: '0.012082' },
  reported: { stt_minutes: '0.33', tts_characters: 649, requests: 13 },
  reported_error: null,
  estimated_usd: '0.022473',
  billed_usd: null,
  billed_error: 'Billed dollars need a Deepgram key with the billing:read scope.',
  stt_cost_per_minute: '0.0092',
  tts_cost_per_1k_chars: '0.03',
};

const models = [
  {
    mode: 'live_chat',
    active: 'anthropic/claude-sonnet-5.5',
    default: 'anthropic/claude-sonnet-5.5',
    options: [
      'anthropic/claude-sonnet-5.5',
      'deepseek/deepseek-v4-flash',
      'google/gemini-3.8-flash',
    ],
  },
  {
    mode: 'deep_reasoning',
    active: 'anthropic/claude-opus-5.5',
    default: 'anthropic/claude-opus-5.5',
    options: ['anthropic/claude-opus-5.5'],
  },
  {
    mode: 'utility',
    active: 'anthropic/claude-haiku-5.5',
    default: 'anthropic/claude-haiku-5.5',
    options: ['anthropic/claude-haiku-5.5'],
  },
];

/** A stand-in panel image: a harbor at night. */
const PANEL_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#3f3f46"/><stop offset="1" stop-color="#18181b"/></linearGradient></defs>
<rect width="400" height="300" fill="url(#g)"/>
<rect x="40" y="200" width="320" height="8" fill="#a1a1aa"/>
<circle cx="300" cy="150" r="10" fill="#f59e0b"/><rect x="298" y="160" width="4" height="40" fill="#a1a1aa"/>
</svg>`;

const bible = {
  project_id: 3,
  updated_at: at,
  characters: [
    {
      name: 'Ximena',
      description:
        'The smuggler’s daughter, 25. Comes home to Veracruz the night the storm closes the port. ' +
        'Quick with her hands, slow to trust, and still angry at her brother for staying. ' +
        'She knows the harbor better than the men who run it. [TODO: what she did in the years away]',
    },
    {
      name: 'Bonifacio “El Chulo” Echeverría',
      description: 'Runs the pier for Los Zopilotes. A scar across his face from José’s punch.',
    },
    { name: 'José', description: 'Goalie, under 16 [TODO: exact age]. Taken to the mines.' },
  ],
  locations: [
    { name: 'El muelle', description: 'The smugglers’ pier, one lamp, always fog.' },
    { name: 'The plaza', description: 'Where Los Zopilotes announce the takeover.' },
  ],
  world_rules: [
    'Life is cheap in this world: side characters die to show how easy it is to die.',
    'Onyxium dark-energy weapons disintegrate only what the beam hits.',
  ],
  style_notes: 'Ink and wash, heavy blacks, one warm colour per page (the lamp, the sun).',
};

const ROUTES: Record<string, unknown> = {
  'GET /api/projects/3/story-bible': bible,
  'GET /health': { status: 'ok' },
  'GET /api/projects': [project],
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/obsidian': {
    available: true,
    folder: 'Huitzil - Battlefield',
    vault_path: 'Graphic Novel/Huitzil - Battlefield',
    synced_at: '2026-12-09T15:00:00Z',
  },
  'GET /api/projects/3/obsidian/notes': [
    {
      path: 'Huitzil - Battlefield/huitzil battlefield.md',
      kind: 'my_notes',
      status: 'changed',
      imported_at: '2026-12-09T15:00:00Z',
      characters: 900,
      preview:
        'Huitzilopochtli, Quetzalcoatl, Tezcatlipoca and Xipe Totec: I want to integrate these into the novel. Tezcat can be tied to the origin of onyxium.',
    },
    {
      path: 'EMP Onixyim overloaded crystals bombs.md',
      kind: 'note',
      status: 'new',
      imported_at: null,
      characters: 400,
      preview: 'Overloaded crystals make an EMP that kills every circuit within a kilometre.',
    },
  ],
  'GET /api/projects/3/context': [
    {
      id: 5,
      project_id: 3,
      filename: 'borrador-capitulo-uno.docx',
      content_type: 'x',
      size_bytes: 48213,
    },
  ],
  'GET /api/projects/3/sessions': [session],
  'GET /api/sessions/7': detail,
  'GET /api/sessions/7/cost': { session_id: 7, cost_usd: '0.012000', calls: 2 },
  'GET /api/messages/2/speech/parts': { parts: 2, characters: [260, REPLY.length - 261] },
  'GET /api/projects/3/approved-images': [
    { panel_id: 30, version_id: 101, image_url: '/media/projects/3/panels/30/v2-101.png' },
  ],
  'GET /api/panels/30/images': [image(100, 30, 1, false), image(101, 30, 2, true)],
  'GET /api/panels/31/images': [],
  'GET /api/usage': usage,
  'GET /api/usage/deepgram': deepgram,
  'GET /api/models': models,
};

type Options = {
  /** Delay before the first spoken part arrives, to show "Preparing audio…". */
  firstPartDelayMs?: number;
};

export type MockedApi = {
  /** Speech requests, in order. */
  speech: Request[];
  /** Requests nothing mocked: a test should expect none. */
  unmocked: string[];
};

/** Mock the backend and the media files. */
export async function mockApi(page: Page, { firstPartDelayMs = 0 }: Options = {}) {
  const api: MockedApi = { speech: [], unmocked: [] };
  const json = (body: unknown) => ({ contentType: 'application/json', body: JSON.stringify(body) });

  await page.route(
    (url) => /^\/(api|health|media)(\/|$)/.test(url.pathname),
    async (route) => {
      const request = route.request();
      const { pathname, searchParams } = new URL(request.url());
      const key = `${request.method()} ${pathname}`;
      if (pathname.startsWith('/media/'))
        return route.fulfill({ contentType: 'image/svg+xml', body: PANEL_SVG });
      if (key === 'POST /api/messages/2/speech') {
        api.speech.push(request);
        if (searchParams.get('part') === '0' && firstPartDelayMs)
          await new Promise((r) => setTimeout(r, firstPartDelayMs));
        return route.fulfill({ contentType: 'audio/mpeg', body: Buffer.from('fake-mp3') });
      }
      if (key in ROUTES) return route.fulfill(json(ROUTES[key]));
      api.unmocked.push(key);
      return route.fulfill({ status: 404, ...json({ detail: `Not mocked: ${key}` }) });
    },
  );
  return api;
}
