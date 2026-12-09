import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const outline = {
  id: 3,
  title: 'Calaveras',
  logline: '',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  unsorted: [],
  chapters: [
    {
      id: 10,
      project_id: 3,
      position: 0,
      title: 'Uno',
      summary: '',
      scenes: [
        {
          id: 20,
          chapter_id: 10,
          position: 0,
          title: 'Mercado',
          summary: '',
          panels: [
            {
              id: 30,
              scene_id: 20,
              position: 0,
              description: 'Ximena runs',
              dialogue: '¡Córrele!',
              dialogue_en: 'Run!',
            },
          ],
        },
      ],
    },
  ],
};

const taskSession = (channel: string) => ({
  id: 9,
  project_id: 3,
  channel,
  title: 'Review chapter 1, Uno',
  started_at: '2026-12-01T00:00:00Z',
  ended_at: null,
});

const message = (id: number, role: string, content: string) => ({
  id,
  role,
  content,
  language: 'en',
  channel: 'text',
  created_at: '2026-12-01T00:00:00Z',
});

const base = {
  'GET /health': { status: 'ok' },
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/context': [],
};

describe('Outline actions', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it('shows Spanish and English dialogue and offers the export', async () => {
    mockFetch(base);
    renderApp('/projects/3');
    expect(await screen.findByText('“¡Córrele!”')).toBeInTheDocument();
    expect(screen.getByText('EN: “Run!”')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Dialogue language'), { target: { value: 'en' } });
    expect(screen.getByRole('link', { name: 'Download ZIP' })).toHaveAttribute(
      'href',
      '/api/projects/3/export?language=en',
    );
  });

  it('starts a chapter review and opens its session', async () => {
    const fetchMock = mockFetch({
      ...base,
      'POST /api/chapters/10/review': () =>
        new Response(JSON.stringify(taskSession('review')), { status: 202 }),
      'GET /api/projects/3/sessions': [taskSession('review')],
      'GET /api/sessions/9': {
        ...taskSession('review'),
        messages: [message(1, 'user', 'Review chapter 1, Uno')],
        proposals: [],
      },
      'GET /api/sessions/9/cost': { session_id: 9, cost_usd: '0', calls: 0 },
    });
    renderApp('/projects/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Review' }));
    expect(await screen.findByText(/Working on it/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => (input as Request).url.endsWith('/review'))).toBe(
      true,
    );
  });

  it('imports uploaded writing', async () => {
    const fetchMock = mockFetch({
      ...base,
      'GET /api/projects/3/context': [
        { id: 5, project_id: 3, filename: 'borrador.docx', content_type: 'x', size_bytes: 2048 },
      ],
      'POST /api/projects/3/import': () =>
        new Response(JSON.stringify(taskSession('import')), { status: 202 }),
      'GET /api/projects/3/sessions': [taskSession('import')],
      'GET /api/sessions/9': { ...taskSession('import'), messages: [], proposals: [] },
      'GET /api/sessions/9/cost': { session_id: 9, cost_usd: '0', calls: 0 },
    });
    renderApp('/projects/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Import borrador.docx' }));
    await waitFor(() => {
      const post = fetchMock.mock.calls
        .map(([input]) => input as Request)
        .find((r) => r.method === 'POST');
      expect(post?.url).toMatch(/\/import$/);
    });
  });
});

describe('Task sessions', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('polls until the result arrives, then shows the cost toast', async () => {
    let done = false;
    mockFetch({
      ...base,
      'GET /api/projects/3/sessions': [taskSession('review')],
      'GET /api/sessions/9': () => ({
        ...taskSession('review'),
        messages: [
          message(1, 'user', 'Review chapter 1, Uno'),
          ...(done ? [message(2, 'assistant', 'The middle drags.')] : []),
        ],
        proposals: [],
      }),
      'GET /api/sessions/9/cost': () => ({
        session_id: 9,
        cost_usd: done ? '0.310000' : '0',
        calls: done ? 1 : 0,
      }),
    });
    renderApp('/projects/3/session?s=9');
    expect(await screen.findByText(/Working on it/)).toBeInTheDocument();
    done = true;
    expect(await screen.findByText('The middle drags.', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(await screen.findByText('Chapter review finished · cost $0.31')).toBeInTheDocument();
    expect(screen.queryByText(/Working on it/)).not.toBeInTheDocument();
  }, 10_000);
});

describe('UsagePage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows totals, breakdowns and filters by period', async () => {
    const summary = (days: number | null) => ({
      days,
      project_id: null,
      total_usd: days ? '1.234000' : '9.990000',
      calls: 12,
      by_service: [{ key: 'flux', cost_usd: '0.800000', calls: 20 }],
      by_mode: [],
      by_model: [{ key: 'anthropic/claude-sonnet-5.5', cost_usd: '0.400000', calls: 8 }],
      by_task: [{ key: 'panel_image', cost_usd: '0.800000', calls: 20 }],
      by_day: [{ day: '2026-12-01', cost_usd: '1.234000' }],
      top_sessions: [
        {
          session_id: 9,
          project_id: 3,
          title: 'Review chapter 1, Uno',
          channel: 'review',
          cost_usd: '0.310000',
          calls: 1,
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
    });
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects': [],
      'GET /api/usage': (request: Request) => {
        const days = Number(new URL(request.url).searchParams.get('days'));
        return summary(days || null);
      },
      'GET /api/usage/deepgram': {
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
      },
    });
    renderApp('/usage');
    expect(await screen.findByText('$1.23')).toBeInTheDocument();
    const byTask = screen.getByRole('region', { name: 'By task' });
    expect(within(byTask).getByText('Panel images')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review chapter 1, Uno' })).toHaveAttribute(
      'href',
      '/projects/3/session?s=9',
    );
    expect(screen.getByRole('cell', { name: '1 image' })).toBeInTheDocument();
    const deepgram = await screen.findByRole('region', { name: 'Deepgram check' });
    expect(within(deepgram).getByText('0.33 min')).toBeInTheDocument();
    expect(within(deepgram).getByText('649 chars')).toBeInTheDocument();
    expect(within(deepgram).getByText(/billing:read/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'All time' }));
    expect(await screen.findByText('$9.99')).toBeInTheDocument();
  });
});
