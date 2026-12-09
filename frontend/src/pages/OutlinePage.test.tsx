import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const outline = {
  id: 3,
  title: 'Night Harbor',
  logline: 'A port town that drowns every winter',
  created_at: '2026-11-27T00:00:00Z',
  updated_at: '2026-11-27T00:00:00Z',
  unsorted: [],
  chapters: [
    {
      id: 10,
      project_id: 3,
      position: 0,
      title: 'Arrival',
      summary: '',
      scenes: [
        {
          id: 20,
          chapter_id: 10,
          position: 0,
          title: 'The Pier',
          summary: '',
          panels: [
            { id: 30, scene_id: 20, position: 0, description: 'Fog over water', dialogue: '' },
          ],
        },
      ],
    },
  ],
};

const baseRoutes = {
  'GET /health': { status: 'ok' },
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/context': [],
};

describe('OutlinePage', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it('renders the chapter, scene and panel tree', async () => {
    mockFetch(baseRoutes);
    renderApp('/projects/3');
    expect(await screen.findByRole('heading', { name: 'Night Harbor' })).toBeInTheDocument();
    expect(screen.getByText('Arrival')).toBeInTheDocument();
    expect(screen.getByText('The Pier')).toBeInTheDocument();
    expect(screen.getByText('Fog over water')).toBeInTheDocument();
    expect(await screen.findByText('No context uploaded yet.')).toBeInTheDocument();
  });

  it('remembers the project so /outline returns to it', async () => {
    mockFetch(baseRoutes);
    renderApp('/projects/3');
    await screen.findByRole('heading', { name: 'Night Harbor' });
    await waitFor(() => expect(localStorage.getItem('gnovel:lastProjectId')).toBe('3'));
  });

  it('/outline without a remembered project goes to Projects', async () => {
    mockFetch({ 'GET /health': { status: 'ok' }, 'GET /api/projects': [] });
    renderApp('/outline');
    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument();
  });

  it('adds a chapter', async () => {
    const fetchMock = mockFetch({
      ...baseRoutes,
      'POST /api/projects/3/chapters': () =>
        new Response(
          JSON.stringify({ id: 11, project_id: 3, position: 1, title: 'Storm', summary: '' }),
          { status: 201 },
        ),
    });
    renderApp('/projects/3');
    await screen.findByText('Arrival');

    fireEvent.change(screen.getByLabelText('New chapter title'), { target: { value: 'Storm' } });
    fireEvent.submit(screen.getByLabelText('New chapter title'));

    await waitFor(() => {
      const post = fetchMock.mock.calls
        .map(([input]) => input as Request)
        .find((r) => r.method === 'POST' && r.url.endsWith('/api/projects/3/chapters'));
      expect(post).toBeDefined();
    });
  });

  it('uploads a context file as multipart form data', async () => {
    // jsdom's FormData cannot be read back through Node's Request, so check what
    // the serializer appends and that the POST went out.
    const append = vi.spyOn(FormData.prototype, 'append');
    const fetchMock = mockFetch({
      ...baseRoutes,
      'POST /api/projects/3/context': () =>
        new Response(
          JSON.stringify({
            id: 1,
            project_id: 3,
            filename: 'notes.md',
            content_type: 'text/markdown',
            size_bytes: 6,
            created_at: '2026-11-27T00:00:00Z',
          }),
          { status: 201 },
        ),
    });
    renderApp('/projects/3');
    await screen.findByText('No context uploaded yet.');

    const file = new File(['# Mara'], 'notes.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByLabelText('Upload context files'), { target: { files: [file] } });

    await waitFor(() => {
      const post = fetchMock.mock.calls
        .map(([input]) => input as Request)
        .find((r) => r.method === 'POST' && r.url.endsWith('/api/projects/3/context'));
      expect(post).toBeDefined();
    });
    expect(append).toHaveBeenCalledWith('file', file);
    append.mockRestore();
  });
});
