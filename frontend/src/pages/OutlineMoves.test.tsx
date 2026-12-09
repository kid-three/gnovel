import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const scene = (id: number, chapter_id: number, position: number, title: string) => ({
  id,
  chapter_id,
  position,
  title,
  summary: `${title} summary`,
  panels: [{ id: id * 10, scene_id: id, position: 0, description: `${title} panel`, dialogue: '' }],
});

const outline = {
  id: 3,
  title: 'Huitzil',
  logline: '',
  created_at: '2026-12-09T00:00:00Z',
  updated_at: '2026-12-09T00:00:00Z',
  chapters: [
    {
      id: 10,
      project_id: 3,
      position: 0,
      title: 'Part 1',
      summary: '',
      scenes: [scene(20, 10, 0, 'La caravana'), scene(21, 10, 1, 'El río')],
    },
    {
      id: 11,
      project_id: 3,
      position: 1,
      title: 'Part 2',
      summary: '',
      scenes: [scene(22, 11, 0, 'La promesa')],
    },
  ],
  unsorted: [scene(23, 99, 0, 'Idea suelta')],
};

function setup() {
  const moves: { sceneId: string; body: unknown }[] = [];
  mockFetch({
    'GET /health': { status: 'ok' },
    'GET /api/projects/3/outline': outline,
    'GET /api/projects/3/context': [],
    ...Object.fromEntries(
      [20, 21, 22, 23].map((id) => [
        `POST /api/scenes/${id}/move`,
        async (request: Request) => {
          moves.push({ sceneId: String(id), body: await request.json() });
          return outline;
        },
      ]),
    ),
  });
  renderApp('/projects/3');
  return moves;
}

describe('Outline: moving scenes', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it('arrows move within a part and across into the next or previous part', async () => {
    const moves = setup();
    fireEvent.click(await screen.findByRole('button', { name: 'Move La caravana down' }));
    await waitFor(() => expect(moves).toHaveLength(1));
    expect(moves[0]).toEqual({ sceneId: '20', body: { chapter_id: 10, position: 1 } });

    // Last of Part 1 goes to the start of Part 2; first of Part 2 to the end of Part 1.
    fireEvent.click(screen.getByRole('button', { name: 'Move El río down' }));
    await waitFor(() => expect(moves).toHaveLength(2));
    expect(moves[1]?.body).toEqual({ chapter_id: 11, position: 0 });
    fireEvent.click(screen.getByRole('button', { name: 'Move La promesa up' }));
    await waitFor(() => expect(moves).toHaveLength(3));
    expect(moves[2]?.body).toEqual({ chapter_id: 10, position: null });

    expect(screen.getByRole('button', { name: 'Move La caravana up' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Move Idea suelta up' })).toBeDisabled();
  });

  it('Move puts a scene after a chosen scene in another part, or in Unsorted', async () => {
    const moves = setup();
    const row = await screen.findByTestId('scene-22');
    fireEvent.click(within(row).getByRole('button', { name: 'Move…' }));
    fireEvent.change(screen.getByLabelText('Move to part'), { target: { value: '10' } });
    fireEvent.change(screen.getByLabelText('Place'), { target: { value: '0' } }); // After 1st.
    expect(screen.getByRole('option', { name: 'After “La caravana”' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Move' }));
    await waitFor(() => expect(moves).toHaveLength(1));
    expect(moves[0]).toEqual({ sceneId: '22', body: { chapter_id: 10, position: 1 } });

    fireEvent.click(within(screen.getByTestId('scene-21')).getByRole('button', { name: 'Move…' }));
    fireEvent.change(screen.getByLabelText('Move to part'), { target: { value: 'unsorted' } });
    fireEvent.click(screen.getByRole('button', { name: 'Move' }));
    await waitFor(() => expect(moves).toHaveLength(2));
    expect(moves[1]?.body).toEqual({ chapter_id: null, position: null });
  });

  it('collapses parts and scenes, and remembers it', async () => {
    setup();
    expect(await screen.findByText('La caravana panel')).toBeInTheDocument();
    expect(screen.getByText('Idea suelta')).toBeInTheDocument(); // The bin is shown.

    fireEvent.click(screen.getByRole('button', { name: 'Titles only' }));
    expect(screen.queryByText('La caravana panel')).not.toBeInTheDocument();
    expect(screen.getByText('1 panel · La caravana summary')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Collapse all' }));
    expect(screen.queryByText('La caravana')).not.toBeInTheDocument();
    expect(screen.getByText('· 2 scenes')).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('outline-collapsed-3') ?? '[]')).toEqual(['c10', 'c11']);

    fireEvent.click(screen.getByRole('button', { name: 'Expand all' }));
    expect(screen.getByText('La caravana panel')).toBeInTheDocument();
  });
});
