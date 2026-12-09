import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { mockFetch } from '../test/mockFetch';
import { renderApp } from '../test/render';

const panel = (id: number, description: string) => ({
  id,
  scene_id: 20,
  position: id,
  description,
  dialogue: id === 30 ? '¡Corre, Ximena!' : '',
});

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
          panels: [panel(30, 'Ximena runs'), panel(31, 'Ximena jumps')],
        },
      ],
    },
  ],
};

const version = (overrides: object) => ({
  id: 100,
  panel_id: 30,
  version: 1,
  status: 'ready',
  error: '',
  kind: 'new',
  prompt: 'A masked woman running',
  instruction: '',
  source_version_id: null,
  aspect_ratio: '4:3',
  model: 'google/gemini-nano-banana-3',
  seed: 42,
  cost_usd: '0.040000',
  is_approved: false,
  created_at: '2026-12-01T00:00:00Z',
  image_url: '/media/projects/3/panels/30/v1-100.png',
  ...overrides,
});

const base = {
  'GET /health': { status: 'ok' },
  'GET /api/projects/3/outline': outline,
  'GET /api/projects/3/approved-images': [],
  'GET /api/panels/31/images': [],
};

function calls(fetchMock: ReturnType<typeof mockFetch>, method: string, suffix: string) {
  return fetchMock.mock.calls
    .map(([input]) => input as Request)
    .filter((r) => r.method === method && r.url.endsWith(suffix));
}

describe('StudioPage', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows the storyboard and the first panel with its versions', async () => {
    mockFetch({ ...base, 'GET /api/panels/30/images': [version({})] });
    renderApp('/projects/3/studio');
    expect(await screen.findByRole('heading', { name: 'Panel 1.1.1' })).toBeInTheDocument();
    expect(screen.getByText('“¡Corre, Ximena!”')).toBeInTheDocument();
    expect(await screen.findByAltText('Version 1')).toHaveAttribute(
      'src',
      '/media/projects/3/panels/30/v1-100.png',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Next →' }));
    expect(await screen.findByText('No images yet for this panel.')).toBeInTheDocument();
  });

  it('generates with the chosen options', async () => {
    let images: object[] = [];
    const fetchMock = mockFetch({
      ...base,
      'GET /api/panels/30/images': () => images,
      'POST /api/panels/30/images': () => {
        images = [version({ status: 'queued', image_url: null, cost_usd: '0' })];
        return new Response(JSON.stringify(images[0]), { status: 202 });
      },
    });
    renderApp('/projects/3/studio');
    await screen.findByRole('heading', { name: 'Panel 1.1.1' });
    fireEvent.change(screen.getByLabelText('Image prompt'), { target: { value: 'rooftop' } });
    fireEvent.change(screen.getByLabelText('Aspect ratio'), { target: { value: '3:4' } });
    fireEvent.click(screen.getByLabelText('Match previous panel'));
    fireEvent.click(screen.getByRole('button', { name: 'Generate' }));

    expect(await screen.findByText('Queued…')).toBeInTheDocument();
    const [post] = calls(fetchMock, 'POST', '/api/panels/30/images');
    expect(await post!.clone().json()).toEqual({
      prompt: 'rooftop',
      aspect_ratio: '3:4',
      reference: 'previous_panel',
    });
  });

  it('approves a version and shows the cost toast', async () => {
    let images = [version({})];
    mockFetch({
      ...base,
      'GET /api/panels/30/images': () => images,
      'POST /api/images/100/approve': () => {
        images = [version({ is_approved: true })];
        return { version: images[0], panel_cost_usd: '0.080000' };
      },
    });
    renderApp('/projects/3/studio');
    const card = await screen.findByRole('listitem', { name: 'Version 1' });
    fireEvent.click(within(card).getByRole('button', { name: 'Approve' }));
    expect(await screen.findByText('Panel 1.1.1 approved · images cost $0.08')).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(screen.getByRole('listitem', { name: 'Version 1' })).getByText('Approved'),
      ).toBeInTheDocument(),
    );
  });

  it('sends an edit instruction', async () => {
    const fetchMock = mockFetch({
      ...base,
      'GET /api/panels/30/images': [version({})],
      'POST /api/images/100/edits': () =>
        new Response(JSON.stringify(version({ id: 101, version: 2, status: 'queued' })), {
          status: 202,
        }),
    });
    renderApp('/projects/3/studio');
    const card = await screen.findByRole('listitem', { name: 'Version 1' });
    fireEvent.click(within(card).getByRole('button', { name: 'Edit' }));
    fireEvent.change(within(card).getByLabelText('Edit instruction'), {
      target: { value: 'que llueva' },
    });
    fireEvent.click(within(card).getByRole('button', { name: 'Apply' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/edits')).toHaveLength(1));
    expect(await calls(fetchMock, 'POST', '/edits')[0]!.clone().json()).toEqual({
      instruction: 'que llueva',
    });
  });
});
