import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { api, unwrap } from '../api/client';

const BADGES: Record<string, { label: string; className: string }> = {
  new: { label: 'New', className: 'bg-amber-500/20 text-amber-300' },
  changed: { label: 'Changed since import', className: 'bg-sky-500/20 text-sky-300' },
  imported: { label: 'Imported', className: 'bg-zinc-700 text-zinc-300' },
};

/** Notes in the vault the author wrote; the chosen ones go to the deep model as proposals. */
export function ObsidianImport({ projectId }: { projectId: number }) {
  const params = { path: { project_id: projectId } };
  const navigate = useNavigate();
  const [chosen, setChosen] = useState<Set<string> | null>(null);

  const notes = useQuery({
    queryKey: ['obsidian', projectId, 'notes'],
    queryFn: async () =>
      unwrap(await api.GET('/api/projects/{project_id}/obsidian/notes', { params })),
  });
  const importNotes = useMutation({
    mutationFn: async (paths: string[]) =>
      unwrap(
        await api.POST('/api/projects/{project_id}/obsidian/import', {
          params,
          body: { paths },
        }),
      ),
    onSuccess: (log) => navigate(`/projects/${projectId}/session?s=${log.id}`),
  });

  if (!notes.data) return null;
  // Until the author picks, new and changed notes are selected.
  const selected =
    chosen ?? new Set(notes.data.filter((n) => n.status !== 'imported').map((n) => n.path));
  const paths = notes.data.filter((n) => selected.has(n.path)).map((n) => n.path);
  const toggle = (path: string) => {
    const next = new Set(selected);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    setChosen(next);
  };

  return (
    <div className="space-y-2">
      <h3 className="font-medium">Import your notes</h3>
      {notes.data.length === 0 ? (
        <p className="text-sm text-zinc-400">
          No notes to import yet. Write under <strong>My notes</strong> in any of the app's notes,
          or add your own notes to the vault folder.
        </p>
      ) : (
        <>
          <p className="text-sm text-zinc-400">
            The deep reasoning model reads the notes you choose and proposes changes to the story;
            it asks about anything still undecided.
          </p>
          <ul className="space-y-1">
            {notes.data.map((note) => {
              const badge = BADGES[note.status];
              return (
                <li key={note.path}>
                  <label className="flex items-start gap-3 rounded-lg border border-zinc-800 p-2">
                    <input
                      type="checkbox"
                      checked={selected.has(note.path)}
                      onChange={() => toggle(note.path)}
                      className="mt-1"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="[overflow-wrap:anywhere] text-zinc-100">
                          {note.path.replace(/\.md$/, '')}
                        </span>
                        {note.kind === 'my_notes' && (
                          <span className="text-xs text-zinc-500">My notes</span>
                        )}
                        {badge && (
                          <span className={`rounded px-1.5 py-0.5 text-xs ${badge.className}`}>
                            {badge.label}
                          </span>
                        )}
                      </span>
                      <span className="block truncate text-sm text-zinc-400">{note.preview}</span>
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
          <button
            type="button"
            disabled={paths.length === 0 || importNotes.isPending}
            onClick={() => importNotes.mutate(paths)}
            className="rounded-lg bg-amber-500 px-4 py-2 font-medium text-zinc-900 disabled:opacity-40"
          >
            {importNotes.isPending ? 'Sending…' : `Import ${paths.length} selected`}
          </button>
        </>
      )}
      {(notes.isError || importNotes.isError) && (
        <p className="text-sm text-red-400">{(notes.error ?? importNotes.error)?.message}</p>
      )}
    </div>
  );
}
