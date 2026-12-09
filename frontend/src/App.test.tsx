import { screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from './test/mockFetch';
import { renderApp } from './test/render';

describe('App shell', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('renders all main views in the nav', () => {
    mockFetch({ 'GET /health': { status: 'ok' }, 'GET /api/projects': [] });
    renderApp('/');
    for (const label of ['Projects', 'Outline', 'Bible', 'Session', 'Studio', 'Usage', 'Models']) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument();
    }
  });

  it('shows backend online when /health responds ok', async () => {
    mockFetch({ 'GET /health': { status: 'ok' }, 'GET /api/projects': [] });
    renderApp('/');
    expect(await screen.findByText('Backend online')).toBeInTheDocument();
  });

  it('shows backend offline when /health fails', async () => {
    mockFetch({ 'GET /health': () => new Response('', { status: 503 }), 'GET /api/projects': [] });
    renderApp('/');
    expect(await screen.findByText('Backend offline')).toBeInTheDocument();
  });
});
