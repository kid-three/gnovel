import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const outline = {
  id: 3,
  title: 'Huitzil',
  logline: '',
  created_at: '2026-12-09T00:00:00Z',
  updated_at: '2026-12-09T00:00:00Z',
  chapters: [],
  unsorted: [],
};

const off = { available: true, folder: null, vault_path: null, synced_at: null };
const on = {
  available: true,
  folder: 'Huitzil - Battlefield',
  vault_path: 'Graphic Novel/Huitzil - Battlefield',
  synced_at: null,
};

describe('ObsidianSection', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('saves a folder, then syncs and says what it wrote', async () => {
    const sent: unknown[] = [];
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects/3/outline': outline,
      'GET /api/projects/3/context': [],
      'GET /api/projects/3/obsidian': off,
      'PUT /api/projects/3/obsidian': async (request: Request) => {
        sent.push(await request.json());
        return on;
      },
      'POST /api/projects/3/obsidian/sync': {
        written: ['Outline.md', 'World.md'],
        unchanged: 4,
        status: { ...on, synced_at: '2026-12-09T15:00:00Z' },
      },
    });
    renderApp('/projects/3');
    const input = await screen.findByLabelText('Obsidian folder');
    fireEvent.change(input, { target: { value: 'Huitzil - Battlefield' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(sent).toEqual([{ folder: 'Huitzil - Battlefield' }]));

    expect(await screen.findByText('Graphic Novel/Huitzil - Battlefield')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Sync now' }));
    expect(await screen.findByText('Wrote 2 notes.')).toBeInTheDocument();
    expect(screen.getByText(/Last written/)).toBeInTheDocument();
  });

  it('says when the server has no vault connection', async () => {
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects/3/outline': outline,
      'GET /api/projects/3/context': [],
      'GET /api/projects/3/obsidian': { ...on, available: false },
    });
    renderApp('/projects/3');
    expect(await screen.findByText(/not set up on the server yet/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sync now' })).toBeDisabled();
  });
});
