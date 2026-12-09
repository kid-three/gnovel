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
      'GET /api/projects/3/obsidian/notes': [],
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

  it('lists the notes to import, new ones selected, and sends the chosen ones', async () => {
    const sent: unknown[] = [];
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects/3/outline': outline,
      'GET /api/projects/3/context': [],
      'GET /api/projects/3/obsidian': on,
      'GET /api/projects/3/obsidian/notes': [
        {
          path: 'Huitzil - Battlefield/huitzil battlefield.md',
          kind: 'my_notes',
          status: 'new',
          imported_at: null,
          characters: 40,
          preview: 'The four Tezcatlipocas.',
        },
        {
          path: 'Onyxum.md',
          kind: 'note',
          status: 'imported',
          imported_at: '2026-12-09T15:00:00Z',
          characters: 20,
          preview: 'Crystals that overload.',
        },
      ],
      'POST /api/projects/3/obsidian/import': async (request: Request) => {
        sent.push(await request.json());
        return new Response(JSON.stringify({ detail: 'stop here' }), { status: 409 });
      },
    });
    renderApp('/projects/3');
    expect(await screen.findByText('The four Tezcatlipocas.')).toBeInTheDocument();
    expect(screen.getByText('New')).toBeInTheDocument();
    expect(screen.getByText('Imported')).toBeInTheDocument();
    const [hub, onyxum] = screen.getAllByRole('checkbox');
    expect(hub).toBeChecked();
    expect(onyxum).not.toBeChecked();
    fireEvent.click(onyxum!);
    fireEvent.click(screen.getByRole('button', { name: 'Import 2 selected' }));
    await waitFor(() =>
      expect(sent).toEqual([
        { paths: ['Huitzil - Battlefield/huitzil battlefield.md', 'Onyxum.md'] },
      ]),
    );
    expect(await screen.findByText('stop here')).toBeInTheDocument();
  });
});
