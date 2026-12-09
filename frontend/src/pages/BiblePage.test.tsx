import { fireEvent, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const outline = {
  id: 3,
  title: 'Night Harbor',
  logline: '',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  unsorted: [],
  chapters: [],
};

const bible = {
  project_id: 3,
  updated_at: '2026-12-01T00:00:00Z',
  characters: [
    {
      name: 'José',
      description:
        'Goalie, under 16 [TODO: exact age]. ' +
        'Strong for his age and liked by the kids. '.repeat(8),
    },
    { name: 'El Chulo', description: 'Narco boss with a scarred face.' },
  ],
  locations: [{ name: 'The plaza', description: 'Where Los Zopilotes take the town.' }],
  world_rules: ['Life is cheap in this world.'],
  style_notes: 'Ink and wash, heavy blacks.',
};

const routes = (body: object = bible) => ({
  'GET /health': { status: 'ok' },
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/story-bible': body,
});

describe('BiblePage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows characters, places, world rules and style, with TODOs highlighted', async () => {
    mockFetch(routes());
    renderApp('/projects/3/bible');
    const characters = await screen.findByRole('region', { name: 'Characters' });
    expect(within(characters).getByText('José')).toBeInTheDocument();
    expect(within(characters).getByText('El Chulo')).toBeInTheDocument();
    expect(within(characters).getByText('[TODO: exact age]').tagName).toBe('MARK');
    expect(
      within(screen.getByRole('region', { name: 'Places' })).getByText('The plaza'),
    ).toBeInTheDocument();
    expect(screen.getByText('Life is cheap in this world.')).toBeInTheDocument();
    expect(screen.getByText('Ink and wash, heavy blacks.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Bible' })).toHaveClass('text-amber-400');
  });

  it('folds long descriptions until "Show more"', async () => {
    mockFetch(routes());
    renderApp('/projects/3/bible');
    const more = await screen.findByRole('button', { name: 'Show more' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(more);
    expect(screen.getByRole('button', { name: 'Show less' })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });

  it('searches across names and descriptions', async () => {
    mockFetch(routes());
    renderApp('/projects/3/bible');
    const search = await screen.findByLabelText('Search the bible');
    fireEvent.change(search, { target: { value: 'scarred' } });
    expect(screen.getByText('El Chulo')).toBeInTheDocument();
    expect(screen.queryByText('José')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Places' })).not.toBeInTheDocument();
    fireEvent.change(search, { target: { value: 'nobody' } });
    expect(screen.getByText(/Nothing matches/)).toBeInTheDocument();
  });

  it('explains how the bible fills when it is empty', async () => {
    mockFetch(
      routes({
        project_id: 3,
        updated_at: '',
        characters: [],
        locations: [],
        world_rules: [],
        style_notes: '',
      }),
    );
    renderApp('/projects/3/bible');
    expect(await screen.findByText(/Nothing here yet/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Search the bible')).not.toBeInTheDocument();
  });
});
