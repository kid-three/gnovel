import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';

import { api, unwrap } from '../api/client';
import { AddForm } from '../components/AddForm';
import { forgetProject, lastProjectId, rememberProject } from '../lastProject';
import { ContextSection } from './ContextSection';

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
  return (
    <div className="space-y-8">
      <header>
        <Link to="/" className="text-sm text-zinc-400">
          ← Projects
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">{project.title}</h1>
        {project.logline && <p className="text-zinc-400">{project.logline}</p>}
        <Link
          to={`/projects/${projectId}/session`}
          className="mt-3 inline-block rounded-lg bg-amber-500 px-4 py-2 text-sm font-medium text-zinc-900"
        >
          Brainstorm
        </Link>
      </header>

      <section className="space-y-4">
        <h2 className="text-lg font-semibold">Outline</h2>
        {project.chapters.length === 0 && <p className="text-sm text-zinc-500">No chapters yet.</p>}
        <ol className="space-y-4">
          {project.chapters.map((chapter, ci) => (
            <li key={chapter.id} className="space-y-3 rounded-xl border border-zinc-800 p-4">
              <h3 className="font-medium">
                <span className="text-zinc-500">Ch {ci + 1} · </span>
                {chapter.title}
              </h3>
              <ol className="space-y-3 border-l border-zinc-800 pl-3">
                {chapter.scenes.map((scene, si) => (
                  <li key={scene.id} className="space-y-2">
                    <h4 className="text-sm font-medium">
                      <span className="text-zinc-500">Scene {si + 1} · </span>
                      {scene.title}
                    </h4>
                    <ol className="space-y-1 pl-3 text-sm text-zinc-300">
                      {scene.panels.map((panel, pi) => (
                        <li key={panel.id}>
                          <span className="text-zinc-500">Panel {pi + 1}: </span>
                          {panel.description || <em className="text-zinc-500">no description</em>}
                        </li>
                      ))}
                    </ol>
                    <AddForm
                      label={`New panel in ${scene.title}`}
                      placeholder="Describe a panel"
                      onAdd={(description) =>
                        addPanel.mutateAsync({ sceneId: scene.id, description })
                      }
                    />
                  </li>
                ))}
              </ol>
              <AddForm
                label={`New scene in ${chapter.title}`}
                placeholder="New scene title"
                onAdd={(title) => addScene.mutateAsync({ chapterId: chapter.id, title })}
              />
            </li>
          ))}
        </ol>
        <AddForm
          label="New chapter title"
          placeholder="New chapter title"
          onAdd={addChapter.mutateAsync}
        />
      </section>

      <ContextSection projectId={projectId} />
    </div>
  );
}
