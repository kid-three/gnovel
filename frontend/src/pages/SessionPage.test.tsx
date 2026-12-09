import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const outline = {
  id: 3,
  title: 'Night Harbor',
  logline: '',
  created_at: '2026-11-29T00:00:00Z',
  updated_at: '2026-11-29T00:00:00Z',
  unsorted: [],
  chapters: [{ id: 10, project_id: 3, position: 0, title: 'Arrival', summary: '', scenes: [] }],
};

const session = {
  id: 7,
  project_id: 3,
  channel: 'text',
  title: 'What next?',
  started_at: '2026-11-29T00:00:00Z',
  ended_at: null,
};

const proposal = {
  id: 50,
  project_id: 3,
  session_log_id: 7,
  message_id: 2,
  summary: 'Add a storm scene',
  operations: [{ op: 'add_scene', chapter_id: 10, title: 'The Storm', summary: '', panels: [] }],
  status: 'pending',
  created_at: '2026-11-29T00:00:00Z',
  resolved_at: null,
};

const detail = {
  ...session,
  messages: [
    { id: 1, role: 'user', content: 'What next?', created_at: '2026-11-29T00:00:00Z' },
    { id: 2, role: 'assistant', content: 'A storm.', created_at: '2026-11-29T00:00:00Z' },
  ],
  proposals: [proposal],
};

const routes = {
  'GET /health': { status: 'ok' },
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/sessions': [session],
  'GET /api/sessions/7': detail,
};

function requests(fetchMock: ReturnType<typeof mockFetch>, method: string, path: string) {
  return fetchMock.mock.calls
    .map(([input]) => input as Request)
    .filter((r) => r.method === method && new URL(r.url).pathname === path);
}

describe('SessionPage', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it('shows the latest session with its messages and proposals', async () => {
    mockFetch(routes);
    renderApp('/projects/3/session');
    expect(await screen.findByText('A storm.')).toBeInTheDocument();
    const card = screen.getByRole('article', { name: 'Proposal: Add a storm scene' });
    expect(within(card).getByText('Add scene “The Storm” to “Arrival”')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Session' })).toHaveClass('text-amber-400');
  });

  it('accepts a proposal', async () => {
    const fetchMock = mockFetch({
      ...routes,
      'POST /api/proposals/50/accept': { ...proposal, status: 'accepted' },
    });
    renderApp('/projects/3/session');
    fireEvent.click(await screen.findByRole('button', { name: 'Accept' }));
    await waitFor(() =>
      expect(requests(fetchMock, 'POST', '/api/proposals/50/accept')).toHaveLength(1),
    );
  });

  it('sends a message and shows the cost of the reply', async () => {
    const fetchMock = mockFetch({
      ...routes,
      'POST /api/sessions/7/messages': {
        user_message: { id: 3, role: 'user', content: 'More', created_at: '' },
        assistant_message: { id: 4, role: 'assistant', content: 'Sure', created_at: '' },
        proposals: [],
        model: 'test/live-chat',
        cost_usd: '0.0031',
      },
    });
    renderApp('/projects/3/session');
    await screen.findByText('A storm.');

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'More' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(await screen.findByText('Last reply $0.0031 · test/live-chat')).toBeInTheDocument();
    const [post] = requests(fetchMock, 'POST', '/api/sessions/7/messages');
    expect(await post!.json()).toEqual({ content: 'More' });
  });

  it('creates a session on the first message when there is none', async () => {
    const fetchMock = mockFetch({
      ...routes,
      'GET /api/projects/3/sessions': [],
      'POST /api/projects/3/sessions': () => new Response(JSON.stringify(session), { status: 201 }),
      'POST /api/sessions/7/messages': () =>
        new Response(JSON.stringify({ detail: 'OpenRouter API key is not set' }), {
          status: 503,
        }),
    });
    renderApp('/projects/3/session');
    expect(await screen.findByText(/Talk through your story/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hello' } });
    fireEvent.submit(screen.getByLabelText('Message'));

    expect(await screen.findByText('OpenRouter API key is not set')).toBeInTheDocument();
    expect(requests(fetchMock, 'POST', '/api/projects/3/sessions')).toHaveLength(1);
  });

  it('switches to voice mode and explains when the mic is unavailable', async () => {
    mockFetch(routes);
    renderApp('/projects/3/session');
    await screen.findByText('A storm.');
    fireEvent.click(screen.getByRole('button', { name: 'Talk' }));
    // jsdom has no microphone or secure context, like a plain-HTTP phone browser.
    expect(await screen.findByText(/Voice needs a secure \(HTTPS\) address/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Message')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Type' }));
    expect(screen.getByLabelText('Message')).toBeInTheDocument();
  });

  it('formats assistant replies as Markdown, but never as HTML', async () => {
    mockFetch({
      ...routes,
      'GET /api/sessions/7': {
        ...detail,
        messages: [
          detail.messages[0],
          { ...detail.messages[1], content: '**Bold** idea:\n\n- one\n- two\n\n<b>raw</b>' },
        ],
      },
    });
    renderApp('/projects/3/session');
    const bold = await screen.findByText('Bold');
    expect(bold.tagName).toBe('STRONG');
    expect(screen.getByText('one').tagName).toBe('LI');
    expect(screen.queryByText('raw')?.tagName).not.toBe('B');
  });

  it('reads an assistant message aloud, part by part', async () => {
    const play = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal(
      'Audio',
      class {
        src = '';
        onended: (() => void) | null = null;
        onpause: (() => void) | null = null;
        play() {
          return play().then(() => setTimeout(() => this.onended?.(), 0));
        }
        pause() {}
      },
    );
    URL.createObjectURL = vi.fn(() => 'blob:speech');
    URL.revokeObjectURL = vi.fn();
    const fetchMock = mockFetch({
      ...routes,
      'GET /api/messages/2/speech/parts': { parts: 2, characters: [4, 4] },
      'POST /api/messages/2/speech': () =>
        new Response(new Blob(['mp3']), { headers: { 'Content-Type': 'audio/mpeg' } }),
    });
    renderApp('/projects/3/session');
    await screen.findByText('A storm.');
    fireEvent.click(screen.getByRole('button', { name: 'Read aloud' }));
    // The overlay shows while it reads, with a way to stop.
    await screen.findByRole('region', { name: 'Reading aloud' });
    await waitFor(() =>
      expect(requests(fetchMock, 'POST', '/api/messages/2/speech')).toHaveLength(2),
    );
    const parts = requests(fetchMock, 'POST', '/api/messages/2/speech').map((r) =>
      new URL(r.url).searchParams.get('part'),
    );
    expect(parts).toEqual(['0', '1']);
    await waitFor(() => expect(play).toHaveBeenCalledTimes(3)); // unlock clip, then two parts
    // When it ends, the overlay goes away.
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'Reading aloud' })).not.toBeInTheDocument(),
    );
  });

  it('stops reading from the overlay', async () => {
    const pause = vi.fn();
    vi.stubGlobal(
      'Audio',
      class {
        src = '';
        ended = false;
        onpause: (() => void) | null = null;
        play() {
          return Promise.resolve();
        }
        pause() {
          pause();
          this.onpause?.();
        }
      },
    );
    URL.createObjectURL = vi.fn(() => 'blob:speech');
    URL.revokeObjectURL = vi.fn();
    mockFetch({
      ...routes,
      'GET /api/messages/2/speech/parts': { parts: 1, characters: [8] },
      'POST /api/messages/2/speech': () =>
        new Response(new Blob(['mp3']), { headers: { 'Content-Type': 'audio/mpeg' } }),
    });
    renderApp('/projects/3/session');
    await screen.findByText('A storm.');
    fireEvent.click(screen.getByRole('button', { name: 'Read aloud' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Pause' }));
    expect(pause).toHaveBeenCalled();
    expect(await screen.findByRole('button', { name: 'Resume' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'Reading aloud' })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole('button', { name: 'Read aloud' })).toBeInTheDocument();
  });
});
