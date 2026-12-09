import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';

import { api, unwrap } from '../api/client';
import { AddForm } from '../components/AddForm';
import { forgetProject, lastProjectId, rememberProject } from '../lastProject';
import { MoveScene, type MoveTarget } from '../outline/MoveScene';
import { PanelEditor } from '../outline/PanelEditor';
import { SceneItem } from '../outline/SceneItem';
import { useCollapsed } from '../outline/useCollapsed';
import { ContextSection } from './ContextSection';
import { ObsidianSection } from './ObsidianSection';

/** /outline: open the last project, or go pick one. */
export function OutlineRedirect() {
  const id = lastProjectId();
  return <Navigate to={id ? `/projects/${id}` : '/'} replace />;
}

export function OutlinePage() {
  const projectId = Number(useParams().projectId);
  const queryClient = useQueryClient();
  const queryKey = ['outline', projectId];

  const outline = useQuery({
    queryKey,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/projects/{project_id}/outline', {
          params: { path: { project_id: projectId } },
        }),
      ),
    enabled: Number.isInteger(projectId),
  });

  useEffect(() => {
    if (outline.isSuccess) rememberProject(projectId);
    if (outline.isError) forgetProject();
  }, [outline.isSuccess, outline.isError, projectId]);

  const refresh = () => queryClient.invalidateQueries({ queryKey });
  const addChapter = useMutation({
    mutationFn: async (title: string) =>
      unwrap(
        await api.POST('/api/projects/{project_id}/chapters', {
          params: { path: { project_id: projectId } },
          body: { title },
        }),
      ),
    onSuccess: refresh,
  });
  const addScene = useMutation({
    mutationFn: async ({ chapterId, title }: { chapterId: number; title: string }) =>
      unwrap(
        await api.POST('/api/chapters/{chapter_id}/scenes', {
          params: { path: { chapter_id: chapterId } },
          body: { title },
        }),
      ),
    onSuccess: refresh,
  });
  const addPanel = useMutation({
    mutationFn: async ({ sceneId, description }: { sceneId: number; description: string }) =>
      unwrap(
        await api.POST('/api/scenes/{scene_id}/panels', {
          params: { path: { scene_id: sceneId } },
          body: { description },
        }),
      ),
    onSuccess: refresh,
  });

  const addUnsortedScene = useMutation({
    mutationFn: async (title: string) =>
      unwrap(
        await api.POST('/api/projects/{project_id}/unsorted/scenes', {
          params: { path: { project_id: projectId } },
          body: { title },
        }),
      ),
    onSuccess: refresh,
  });

  const collapse = useCollapsed(projectId);
  const [moving, setMoving] = useState<number | null>(null);
  const [editingPanel, setEditingPanel] = useState<number | null>(null);
  const moveScene = useMutation({
    mutationFn: async ({ sceneId, target }: { sceneId: number; target: MoveTarget }) =>
      unwrap(
        await api.POST('/api/scenes/{scene_id}/move', {
          params: { path: { scene_id: sceneId } },
          body: { chapter_id: target.chapterId, position: target.position },
        }),
      ),
    onSuccess: (updated, { target }) => {
      queryClient.setQueryData(queryKey, updated);
      setMoving(null);
      // Keep the moved scene in view: open the part it went to.
      const key = target.chapterId === null ? 'unsorted' : `c${target.chapterId}`;
      if (collapse.isCollapsed(key)) collapse.toggle(key);
    },
  });

  const navigate = useNavigate();
  const [language, setLanguage] = useState<'both' | 'es' | 'en'>('both');
  const chapterTask = useMutation({
    mutationFn: async ({
      chapterId,
      kind,
    }: {
      chapterId: number;
      kind: 'review' | 'translate';
    }) => {
      const params = { params: { path: { chapter_id: chapterId } } };
      return unwrap(
        kind === 'review'
          ? await api.POST('/api/chapters/{chapter_id}/review', params)
          : await api.POST('/api/chapters/{chapter_id}/translate', params),
      );
    },
    onSuccess: (log) => navigate(`/projects/${projectId}/session?s=${log.id}`),
  });

  if (outline.isPending) return <p className="text-zinc-400">Loading…</p>;
  if (outline.isError)
    return (
      <p className="text-zinc-400">
        Project not found.{' '}
        <Link to="/" className="text-amber-400">
          Back to projects
        </Link>
      </p>
    );

  const project = outline.data;
  const allScenes = [...project.chapters.flatMap((c) => c.scenes), ...project.unsorted];

  const renderScene = (
    scene: (typeof allScenes)[number],
    label: string,
    arrows: { up: MoveTarget | null; down: MoveTarget | null },
  ) => (
    <SceneItem
      key={scene.id}
      scene={scene}
      label={label}
      collapsed={collapse.isCollapsed(`s${scene.id}`)}
      onToggle={() => collapse.toggle(`s${scene.id}`)}
      canUp={arrows.up !== null}
      canDown={arrows.down !== null}
      onUp={() => arrows.up && moveScene.mutate({ sceneId: scene.id, target: arrows.up })}
      onDown={() => arrows.down && moveScene.mutate({ sceneId: scene.id, target: arrows.down })}
      onMove={() => setMoving(moving === scene.id ? null : scene.id)}
      busy={moveScene.isPending}
      moveForm={
        moving === scene.id && (
          <MoveScene
            outline={project}
            scene={scene}
            pending={moveScene.isPending}
            onMove={(target) => moveScene.mutate({ sceneId: scene.id, target })}
            onCancel={() => setMoving(null)}
          />
        )
      }
    >
      <ol className="space-y-1 pl-4 text-sm text-zinc-300">
        {scene.panels.map((panel, pi) => (
          <li key={panel.id}>
            <div className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                <span className="text-zinc-500">Panel {pi + 1}: </span>
                {panel.description || <em className="text-zinc-500">no description</em>}
                {panel.dialogue && (
                  <span className="block whitespace-pre-line pl-4 italic text-zinc-400">
                    “{panel.dialogue}”
                  </span>
                )}
                {panel.dialogue_en && (
                  <span className="block whitespace-pre-line pl-4 italic text-zinc-500">
                    EN: “{panel.dialogue_en}”
                  </span>
                )}
              </div>
              {editingPanel !== panel.id && (
                <button
                  type="button"
                  aria-label={`Edit panel ${pi + 1} of ${scene.title}`}
                  onClick={() => setEditingPanel(panel.id)}
                  className="h-9 shrink-0 rounded border border-zinc-700 px-3 text-xs"
                >
                  Edit
                </button>
              )}
            </div>
            {editingPanel === panel.id && (
              <PanelEditor
                projectId={projectId}
                panel={panel}
                label={`panel ${pi + 1}`}
                onClose={() => setEditingPanel(null)}
              />
            )}
          </li>
        ))}
      </ol>
      <AddForm
        label={`New panel in ${scene.title}`}
        placeholder="Describe a panel"
        onAdd={(description) => addPanel.mutateAsync({ sceneId: scene.id, description })}
      />
    </SceneItem>
  );
  return (
    <div className="space-y-8">
      <header>
        <Link to="/" className="text-sm text-zinc-400">
          ← Projects
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">{project.title}</h1>
        {project.logline && <p className="text-zinc-400">{project.logline}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Link
            to={`/projects/${projectId}/session`}
            className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-medium text-zinc-900"
          >
            Brainstorm
          </Link>
          <Link
            to={`/projects/${projectId}/studio`}
            className="rounded-lg border border-zinc-700 px-4 py-2 text-sm"
          >
            Storyboard
          </Link>
        </div>
      </header>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-auto text-lg font-semibold">Outline</h2>
          <button
            type="button"
            onClick={() => collapse.setAll(allScenes.map((scene) => `s${scene.id}`))}
            className="rounded border border-zinc-700 px-3 py-1.5 text-xs"
          >
            Titles only
          </button>
          <button
            type="button"
            onClick={() => collapse.setAll(project.chapters.map((c) => `c${c.id}`))}
            className="rounded border border-zinc-700 px-3 py-1.5 text-xs"
          >
            Collapse all
          </button>
          <button
            type="button"
            onClick={() => collapse.setAll([])}
            className="rounded border border-zinc-700 px-3 py-1.5 text-xs"
          >
            Expand all
          </button>
        </div>
        {moveScene.isError && <p className="text-sm text-red-400">{moveScene.error.message}</p>}
        {project.chapters.length === 0 && <p className="text-sm text-zinc-500">No chapters yet.</p>}
        <ol className="space-y-4">
          {project.chapters.map((chapter, ci) => {
            const chapterCollapsed = collapse.isCollapsed(`c${chapter.id}`);
            const last = chapter.scenes.length - 1;
            return (
              <li key={chapter.id} className="space-y-3 rounded-xl border border-zinc-800 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => collapse.toggle(`c${chapter.id}`)}
                    aria-expanded={!chapterCollapsed}
                    className="mr-auto text-left font-medium"
                  >
                    <span aria-hidden className="inline-block w-4 text-zinc-500">
                      {chapterCollapsed ? '▸' : '▾'}
                    </span>
                    <span className="text-zinc-500">Ch {ci + 1} · </span>
                    {chapter.title}
                    {chapterCollapsed && (
                      <span className="text-sm font-normal text-zinc-500">
                        {' '}
                        · {chapter.scenes.length} scene{chapter.scenes.length === 1 ? '' : 's'}
                      </span>
                    )}
                  </button>
                  <button
                    type="button"
                    disabled={chapterTask.isPending}
                    onClick={() => chapterTask.mutate({ chapterId: chapter.id, kind: 'review' })}
                    className="rounded border border-zinc-700 px-2 py-1 text-xs disabled:opacity-40"
                  >
                    Review
                  </button>
                  <button
                    type="button"
                    disabled={chapterTask.isPending}
                    onClick={() => chapterTask.mutate({ chapterId: chapter.id, kind: 'translate' })}
                    className="rounded border border-zinc-700 px-2 py-1 text-xs disabled:opacity-40"
                  >
                    Translate to English
                  </button>
                </div>
                {!chapterCollapsed && (
                  <>
                    <ol className="space-y-3 border-l border-zinc-800 pl-3">
                      {chapter.scenes.map((scene, si) => {
                        const prev = project.chapters[ci - 1];
                        const next = project.chapters[ci + 1];
                        return renderScene(scene, `Scene ${si + 1}`, {
                          up:
                            si > 0
                              ? { chapterId: chapter.id, position: si - 1 }
                              : prev
                                ? { chapterId: prev.id, position: null }
                                : null,
                          down:
                            si < last
                              ? { chapterId: chapter.id, position: si + 1 }
                              : next
                                ? { chapterId: next.id, position: 0 }
                                : null,
                        });
                      })}
                    </ol>
                    <AddForm
                      label={`New scene in ${chapter.title}`}
                      placeholder="New scene title"
                      onAdd={(title) => addScene.mutateAsync({ chapterId: chapter.id, title })}
                    />
                  </>
                )}
              </li>
            );
          })}
        </ol>
        <AddForm
          label="New chapter title"
          placeholder="New chapter title"
          onAdd={addChapter.mutateAsync}
        />

        <div className="space-y-3 rounded-xl border border-dashed border-zinc-700 p-4">
          <button
            type="button"
            onClick={() => collapse.toggle('unsorted')}
            aria-expanded={!collapse.isCollapsed('unsorted')}
            className="text-left font-medium"
          >
            <span aria-hidden className="inline-block w-4 text-zinc-500">
              {collapse.isCollapsed('unsorted') ? '▸' : '▾'}
            </span>
            Unsorted
            <span className="text-sm font-normal text-zinc-500">
              {' '}
              · {project.unsorted.length} scene{project.unsorted.length === 1 ? '' : 's'}
            </span>
          </button>
          {!collapse.isCollapsed('unsorted') && (
            <>
              <p className="text-xs text-zinc-500">
                Scenes you want to keep but haven&rsquo;t placed yet. They stay out of the export,
                reviews and storyboard order until you move them into a part.
              </p>
              <ol className="space-y-3 border-l border-zinc-800 pl-3">
                {project.unsorted.map((scene, si) =>
                  renderScene(scene, 'Unsorted', {
                    up: si > 0 ? { chapterId: null, position: si - 1 } : null,
                    down:
                      si < project.unsorted.length - 1
                        ? { chapterId: null, position: si + 1 }
                        : null,
                  }),
                )}
              </ol>
              <AddForm
                label="New scene in Unsorted"
                placeholder="New scene title"
                onAdd={addUnsortedScene.mutateAsync}
              />
            </>
          )}
        </div>
      </section>

      {chapterTask.isError && <p className="text-sm text-red-400">{chapterTask.error.message}</p>}

      <ContextSection projectId={projectId} />

      <ObsidianSection projectId={projectId} />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Export for the artist</h2>
        <p className="text-sm text-zinc-400">
          A ZIP with the script (printable HTML and Markdown), the story bible and every approved
          panel image.
        </p>
        <div className="flex items-center gap-2 text-sm">
          <select
            aria-label="Dialogue language"
            value={language}
            onChange={(event) => setLanguage(event.target.value as typeof language)}
            className="rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-1.5"
          >
            <option value="both">Spanish + English</option>
            <option value="es">Spanish</option>
            <option value="en">English</option>
          </select>
          <a
            href={`/api/projects/${projectId}/export?language=${language}`}
            download
            className="rounded-lg bg-amber-500 px-4 py-1.5 font-medium text-zinc-900"
          >
            Download ZIP
          </a>
        </div>
      </section>
    </div>
  );
}
