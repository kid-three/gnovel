import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { api, unwrap } from '../api/client';
import { AddForm } from '../components/AddForm';

export function ProjectsPage() {
  const queryClient = useQueryClient();
  const projects = useQuery({
    queryKey: ['projects'],
    queryFn: async () => unwrap(await api.GET('/api/projects')),
  });
  const create = useMutation({
    mutationFn: async (title: string) =>
      unwrap(await api.POST('/api/projects', { body: { title } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['projects'] }),
  });

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Projects</h1>

      <AddForm
        label="New project title"
        placeholder="New project title"
        onAdd={create.mutateAsync}
      />
      {create.isError && <p className="text-sm text-red-400">{create.error.message}</p>}

      {projects.isPending && <p className="text-zinc-400">Loading…</p>}
      {projects.isError && <p className="text-red-400">Could not load projects.</p>}
      {projects.data?.length === 0 && (
        <p className="text-zinc-400">No projects yet. Start one above.</p>
      )}

      <ul className="space-y-2">
        {projects.data?.map((project) => (
          <li key={project.id}>
            <Link
              to={`/projects/${project.id}`}
              className="block rounded-xl border border-zinc-800 bg-zinc-800/50 px-4 py-3 active:bg-zinc-800"
            >
              <span className="font-medium">{project.title}</span>
              {project.logline && (
                <span className="mt-1 block text-sm text-zinc-400">{project.logline}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
