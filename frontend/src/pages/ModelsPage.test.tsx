import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { ModeModels } from '../api/client';
import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const modes = (): ModeModels[] => [
  {
    mode: 'live_chat',
    active: 'anthropic/sonnet',
    default: 'anthropic/sonnet',
    options: ['anthropic/sonnet', 'deepseek/flash', 'google/flash'],
  },
  {
    mode: 'deep_reasoning',
    active: 'anthropic/opus',
    default: 'anthropic/opus',
    options: ['anthropic/opus'],
  },
  { mode: 'utility', active: '', default: '', options: [] },
];

describe('ModelsPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows each mode with the active model checked', async () => {
    mockFetch({ 'GET /health': { status: 'ok' }, 'GET /api/models': modes() });
    renderApp('/models');
    const live = await screen.findByRole('group', { name: 'Live chat' });
    expect(live).toBeInTheDocument();
    expect(screen.getAllByRole('radio', { name: /anthropic\/sonnet/ })[0]).toBeChecked();
    expect(screen.getByRole('radio', { name: /deepseek\/flash/ })).not.toBeChecked();
    expect(screen.getByText(/Add OPENROUTER_MODEL_UTILITY/)).toBeInTheDocument();
  });

  it('switches the model for a mode', async () => {
    const fetchMock = mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/models': modes(),
      'PUT /api/models/live_chat': async (request: Request) => {
        const { model } = (await request.json()) as { model: string };
        return { ...modes()[0], active: model };
      },
    });
    renderApp('/models');
    fireEvent.click(await screen.findByRole('radio', { name: /deepseek\/flash/ }));

    await waitFor(() =>
      expect(screen.getByRole('radio', { name: /deepseek\/flash/ })).toBeChecked(),
    );
    const put = fetchMock.mock.calls
      .map(([input]) => input as Request)
      .find((request) => request.method === 'PUT');
    expect(put?.url).toMatch(/\/api\/models\/live_chat$/);
  });

  it('shows the error when the backend refuses', async () => {
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/models': modes(),
      'PUT /api/models/live_chat': () =>
        new Response(JSON.stringify({ detail: 'google/flash is not offered for live_chat' }), {
          status: 422,
        }),
    });
    renderApp('/models');
    fireEvent.click(await screen.findByRole('radio', { name: /google\/flash/ }));
    expect(await screen.findByText(/not offered/)).toBeInTheDocument();
  });
});
