import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom';

import { api, unwrap, type ImageVersion, type ProjectOutline } from '../api/client';
import { Toast } from '../components/Toast';
import { formatCost, useToast } from '../toast';
import { lastProjectId, rememberProject } from '../lastProject';

const ASPECT_RATIOS = ['4:3', '3:4', '1:1', '16:9', '9:16', '3:2', '2:3', '21:9'] as const;
type AspectRatio = (typeof ASPECT_RATIOS)[number];

/** /studio: open the last project's studio, or go pick a project. */
export function StudioRedirect() {
  const id = lastProjectId();
  return <Navigate to={id ? `/projects/${id}/studio` : '/'} replace />;
}

type PanelEntry = {
  id: number;
  label: string;
  description: string;
  dialogue: string;
};

function flattenPanels(outline: ProjectOutline | undefined): PanelEntry[] {
  const story = (outline?.chapters ?? []).flatMap((chapter, ci) =>
    chapter.scenes.flatMap((scene, si) =>
      scene.panels.map((panel, pi) => ({
        id: panel.id,
        label: `${ci + 1}.${si + 1}.${pi + 1}`,
        description: panel.description,
        dialogue: panel.dialogue,
      })),
    ),
  );
  // Unsorted scenes come last, labelled U (they have no place in the story yet).
  const unsorted = (outline?.unsorted ?? []).flatMap((scene, si) =>
    scene.panels.map((panel, pi) => ({
      id: panel.id,
      label: `U.${si + 1}.${pi + 1}`,
      description: panel.description,
      dialogue: panel.dialogue,
    })),
  );
  return [...story, ...unsorted];
}

export function StudioPage() {
  const projectId = Number(useParams().projectId);
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const projectParams = { params: { path: { project_id: projectId } } };

  const outline = useQuery({
    queryKey: ['outline', projectId],
    queryFn: async () => unwrap(await api.GET('/api/projects/{project_id}/outline', projectParams)),
    enabled: Number.isInteger(projectId),
  });
  const approved = useQuery({
    queryKey: ['approved-images', projectId],
    queryFn: async () =>
      unwrap(await api.GET('/api/projects/{project_id}/approved-images', projectParams)),
    enabled: Number.isInteger(projectId),
  });

  useEffect(() => {
    if (outline.isSuccess) rememberProject(projectId);
  }, [outline.isSuccess, projectId]);

  const panels = flattenPanels(outline.data);
  const panelId = Number(searchParams.get('p')) || panels[0]?.id;
  const index = panels.findIndex((p) => p.id === panelId);
  const panel = panels[index];
  const approvedByPanel = new Map(approved.data?.map((a) => [a.panel_id, a.image_url]));

  if (outline.isError)
    return (
      <p className="text-zinc-400">
        Project not found.{' '}
        <Link to="/" className="text-amber-400">
          Back to projects
        </Link>
      </p>
    );

  return (
    <div className="space-y-5">
      <header className="space-y-1">
        <Link to={`/projects/${projectId}`} className="text-sm text-zinc-400">
          ← {outline.data?.title ?? 'Outline'}
        </Link>
        <h1 className="text-2xl font-semibold">Studio</h1>
      </header>

      {outline.isSuccess && panels.length === 0 && (
        <p className="text-zinc-400">
          No panels yet. Add panels in the{' '}
          <Link to={`/projects/${projectId}`} className="text-amber-400">
            outline
          </Link>{' '}
          or ask for them in a session.
        </p>
      )}

      {panels.length > 0 && (
        <nav aria-label="Storyboard" className="grid grid-cols-4 gap-2 sm:grid-cols-6">
          {panels.map((p) => {
            const url = approvedByPanel.get(p.id);
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => setSearchParams({ p: String(p.id) })}
                aria-current={p.id === panelId ? 'true' : undefined}
                aria-label={`Panel ${p.label}`}
                className={`relative aspect-[4/3] overflow-hidden rounded-md border text-xs ${
                  p.id === panelId ? 'border-amber-400' : 'border-zinc-800'
                } bg-zinc-800/60`}
              >
                {url ? (
                  <img src={url} alt="" className="h-full w-full object-cover" />
                ) : (
                  <span className="text-zinc-500">{p.label}</span>
                )}
                {url && (
                  <span className="absolute bottom-0 left-0 bg-zinc-900/80 px-1 text-[10px]">
                    {p.label}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      )}

      {panel && (
        <PanelStudio
          key={panel.id}
          panel={panel}
          onApproved={(cost) => {
            toast.show(`Panel ${panel.label} approved · images cost ${formatCost(cost)}`);
            void approved.refetch();
          }}
          previous={panels[index - 1]?.id}
          next={panels[index + 1]?.id}
          onSelect={(id) => setSearchParams({ p: String(id) })}
        />
      )}
      <Toast message={toast.message} />
    </div>
  );
}

type PanelStudioProps = {
  panel: PanelEntry;
  previous?: number;
  next?: number;
  onSelect: (id: number) => void;
  onApproved: (panelCostUsd: string) => void;
};

function PanelStudio({ panel, previous, next, onSelect, onApproved }: PanelStudioProps) {
  const queryClient = useQueryClient();
  const [prompt, setPrompt] = useState('');
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>('4:3');
  const [usePrevious, setUsePrevious] = useState(false);
  const panelParams = { params: { path: { panel_id: panel.id } } };
  const versionsKey = ['images', panel.id];

  const versions = useQuery({
    queryKey: versionsKey,
    queryFn: async () => unwrap(await api.GET('/api/panels/{panel_id}/images', panelParams)),
    // Poll while something is rendering.
    refetchInterval: (query) =>
      query.state.data?.some((v) => v.status === 'queued' || v.status === 'running') ? 2000 : false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: versionsKey });

  const draft = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/panels/{panel_id}/image-prompt', panelParams)),
    onSuccess: (result) => setPrompt(result.prompt),
  });
  const generate = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/panels/{panel_id}/images', {
          ...panelParams,
          body: {
            prompt,
            aspect_ratio: aspectRatio,
            reference: usePrevious ? 'previous_panel' : 'none',
          },
        }),
      ),
    onSuccess: refresh,
  });

  return (
    <section aria-label={`Panel ${panel.label}`} className="space-y-4">
      <div className="flex items-center justify-between">
        <button
          type="button"
          disabled={previous === undefined}
          onClick={() => previous !== undefined && onSelect(previous)}
          className="rounded-lg border border-zinc-700 px-3 py-1 text-sm disabled:opacity-30"
        >
          ← Prev
        </button>
        <h2 className="font-medium">Panel {panel.label}</h2>
        <button
          type="button"
          disabled={next === undefined}
          onClick={() => next !== undefined && onSelect(next)}
          className="rounded-lg border border-zinc-700 px-3 py-1 text-sm disabled:opacity-30"
        >
          Next →
        </button>
      </div>

      <div className="space-y-1 rounded-xl border border-zinc-800 bg-zinc-800/40 p-3 text-sm">
        <p>{panel.description || <span className="text-zinc-500">No description yet.</span>}</p>
        {panel.dialogue && <p className="italic text-zinc-300">“{panel.dialogue}”</p>}
      </div>

      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          generate.mutate();
        }}
      >
        <textarea
          aria-label="Image prompt"
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          rows={4}
          placeholder="Leave empty and a prompt is written from the panel, its characters and the style notes."
          className="w-full rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2 text-sm placeholder:text-zinc-500 focus:border-amber-400 focus:outline-none"
        />
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <button
            type="button"
            onClick={() => draft.mutate()}
            disabled={draft.isPending}
            className="rounded-lg border border-zinc-700 px-3 py-1.5 disabled:opacity-40"
          >
            {draft.isPending ? 'Writing…' : 'Write prompt for me'}
          </button>
          <label className="flex items-center gap-1">
            Shape
            <select
              aria-label="Aspect ratio"
              value={aspectRatio}
              onChange={(event) => setAspectRatio(event.target.value as AspectRatio)}
              className="rounded border border-zinc-700 bg-zinc-800 px-1 py-1"
            >
              {ASPECT_RATIOS.map((ratio) => (
                <option key={ratio}>{ratio}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={usePrevious}
              onChange={(event) => setUsePrevious(event.target.checked)}
              className="accent-amber-400"
            />
            Match previous panel
          </label>
          <button
            type="submit"
            disabled={generate.isPending}
            className="ml-auto rounded-lg bg-amber-500 px-4 py-1.5 font-medium text-zinc-900 disabled:opacity-40"
          >
            Generate
          </button>
        </div>
        {draft.isError && <p className="text-sm text-red-400">{draft.error.message}</p>}
        {generate.isError && <p className="text-sm text-red-400">{generate.error.message}</p>}
      </form>

      {versions.data?.length === 0 && (
        <p className="text-sm text-zinc-500">No images yet for this panel.</p>
      )}
      <ul className="space-y-4" aria-label="Image versions">
        {versions.data?.map((version) => (
          <VersionCard
            key={version.id}
            version={version}
            onChanged={refresh}
            onApproved={onApproved}
          />
        ))}
      </ul>
    </section>
  );
}

const kindLabel = { new: 'New', edit: 'Edit', continue: 'Matched' } as const;

function VersionCard({
  version,
  onChanged,
  onApproved,
}: {
  version: ImageVersion;
  onChanged: () => void;
  onApproved: (panelCostUsd: string) => void;
}) {
  const [instruction, setInstruction] = useState('');
  const [editing, setEditing] = useState(false);
  const params = { params: { path: { version_id: version.id } } };

  const approve = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/images/{version_id}/approve', params)),
    onSuccess: (result) => {
      onChanged();
      onApproved(String(result.panel_cost_usd));
    },
  });
  const edit = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/images/{version_id}/edits', { ...params, body: { instruction } }),
      ),
    onSuccess: () => {
      setInstruction('');
      setEditing(false);
      onChanged();
    },
  });
  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE('/api/images/{version_id}', params)),
    onSuccess: onChanged,
  });
  const error = approve.error ?? edit.error ?? remove.error;

  return (
    <li
      aria-label={`Version ${version.version}`}
      className={`space-y-2 rounded-xl border p-2 ${
        version.is_approved ? 'border-emerald-500' : 'border-zinc-800'
      }`}
    >
      {version.image_url ? (
        <img
          src={version.image_url}
          alt={`Version ${version.version}`}
          className="w-full rounded-lg"
        />
      ) : (
        <div className="flex aspect-[4/3] items-center justify-center rounded-lg bg-zinc-800/60 p-4 text-center text-sm text-zinc-400">
          {version.status === 'failed' ? (
            <span className="text-red-400">Failed: {version.error}</span>
          ) : version.status === 'queued' ? (
            'Queued…'
          ) : (
            'Rendering…'
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
        <span className="font-medium text-zinc-200">v{version.version}</span>
        <span>{kindLabel[version.kind]}</span>
        {version.instruction && <span className="italic">“{version.instruction}”</span>}
        {Number(version.cost_usd) > 0 && <span>{formatCost(version.cost_usd)}</span>}
        {version.is_approved && <span className="text-emerald-400">Approved</span>}
        <span className="ml-auto flex gap-2">
          {version.status === 'ready' && !version.is_approved && (
            <button
              type="button"
              onClick={() => approve.mutate()}
              disabled={approve.isPending}
              className="rounded bg-emerald-600 px-2 py-1 text-white"
            >
              Approve
            </button>
          )}
          {version.status === 'ready' && (
            <button
              type="button"
              onClick={() => setEditing(!editing)}
              className="rounded border border-zinc-700 px-2 py-1"
            >
              Edit
            </button>
          )}
          {(version.status === 'ready' || version.status === 'failed') && (
            <button
              type="button"
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              aria-label={`Delete version ${version.version}`}
              className="rounded border border-zinc-700 px-2 py-1"
            >
              Delete
            </button>
          )}
        </span>
      </div>
      {editing && (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (instruction.trim()) edit.mutate();
          }}
        >
          <input
            aria-label="Edit instruction"
            value={instruction}
            onChange={(event) => setInstruction(event.target.value)}
            placeholder="What should change? (English or Spanish)"
            className="min-w-0 flex-1 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-sm"
          />
          <button
            type="submit"
            disabled={edit.isPending || !instruction.trim()}
            className="rounded-lg bg-amber-500 px-3 py-1.5 text-sm font-medium text-zinc-900 disabled:opacity-40"
          >
            Apply
          </button>
        </form>
      )}
      {version.prompt && (
        <details className="text-xs text-zinc-500">
          <summary>Prompt</summary>
          <p className="mt-1 whitespace-pre-wrap">{version.prompt}</p>
        </details>
      )}
      {error && <p className="text-sm text-red-400">{error.message}</p>}
    </li>
  );
}
