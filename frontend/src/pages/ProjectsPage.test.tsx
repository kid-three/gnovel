import { fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const project = (id: number, title: string) => ({
  id,
  title,
  logline: '',
  created_at: '2026-11-27T00:00:00Z',
  updated_at: '2026-11-27T00:00:00Z',
});

describe('ProjectsPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('lists projects with links to their outline', async () => {
    mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects': [project(7, 'Night Harbor')],
    });
    renderApp('/');
    const link = await screen.findByRole('link', { name: /Night Harbor/ });
    expect(link).toHaveAttribute('href', '/projects/7');
  });

  it('shows an empty state', async () => {
    mockFetch({ 'GET /health': { status: 'ok' }, 'GET /api/projects': [] });
    renderApp('/');
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
  });

  it('creates a project and refreshes the list', async () => {
    let projects = [project(1, 'First')];
    const fetchMock = mockFetch({
      'GET /health': { status: 'ok' },
      'GET /api/projects': () => projects,
      'POST /api/projects': async (request: Request) => {
        const body = (await request.json()) as { title: string };
        const created = project(2, body.title);
        projects = [created, ...projects];
        return new Response(JSON.stringify(created), { status: 201 });
      },
    });
    renderApp('/');
    await screen.findByText('First');

    fireEvent.change(screen.getByLabelText('New project title'), {
      target: { value: '  Second  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(await screen.findByText('Second')).toBeInTheDocument();
    const post = fetchMock.mock.calls
      .map(([input]) => input as Request)
      .find((request) => request.method === 'POST');
    expect(post).toBeDefined();
    await waitFor(() => expect(screen.getByLabelText('New project title')).toHaveValue(''));
  });
});
