import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { api, unwrap } from '../api/client';
import { ObsidianImport } from './ObsidianImport';

/** Where the story is written in the Obsidian vault, and a button to write it now. */
export function ObsidianSection({ projectId }: { projectId: number }) {
  const queryClient = useQueryClient();
  const queryKey = ['obsidian', projectId];
  const params = { path: { project_id: projectId } };
  const [draft, setDraft] = useState<string | null>(null);
  const [message, setMessage] = useState('');

  const status = useQuery({
    queryKey,
    queryFn: async () => unwrap(await api.GET('/api/projects/{project_id}/obsidian', { params })),
  });
  const save = useMutation({
    mutationFn: async (folder: string | null) =>
      unwrap(await api.PUT('/api/projects/{project_id}/obsidian', { params, body: { folder } })),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKey, data);
      setDraft(null);
      setMessage('');
    },
  });
  const sync = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/projects/{project_id}/obsidian/sync', { params })),
    onSuccess: (result) => {
      queryClient.setQueryData(queryKey, result.status);
      const count = result.written.length;
      setMessage(
        count === 0
          ? 'Everything was already up to date.'
          : `Wrote ${count} note${count === 1 ? '' : 's'}.`,
      );
    },
  });

  if (!status.data) return null;
  const { available, folder, vault_path, synced_at } = status.data;
  const value = draft ?? folder ?? '';
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(value.trim() || null);
  };

  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">Obsidian</h2>
      <p className="text-sm text-zinc-400">
        The app writes the outline, characters, places and world as linked notes into a folder of
        your vault, and keeps them up to date within a minute of any change. Write your own notes
        under <strong>My notes</strong> in each one: the app never changes that part.
      </p>
      {!available && (
        <p className="text-sm text-amber-400">
          The connection to your vault is not set up on the server yet.
        </p>
      )}
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Obsidian folder"
          value={value}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Folder name, e.g. Huitzil - Battlefield"
          className="min-w-0 flex-1 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2"
        />
        <button
          type="submit"
          disabled={save.isPending || value.trim() === (folder ?? '')}
          className="rounded-lg border border-zinc-700 px-4 py-2 text-sm disabled:opacity-40"
        >
          Save
        </button>
      </form>
      {folder && (
        <div className="space-y-2 text-sm">
          <p className="text-zinc-400">
            Notes go to <span className="text-zinc-200">{vault_path}</span>.{' '}
            {synced_at
              ? `Last written ${new Date(synced_at).toLocaleString([], {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                })}.`
              : 'Nothing written yet.'}
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={!available || sync.isPending}
              onClick={() => sync.mutate()}
              className="rounded-lg bg-amber-500 px-4 py-2 font-medium text-zinc-900 disabled:opacity-40"
            >
              {sync.isPending ? 'Writing…' : 'Sync now'}
            </button>
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => save.mutate(null)}
              className="rounded-lg border border-zinc-700 px-4 py-2 disabled:opacity-40"
            >
              Stop syncing
            </button>
          </div>
        </div>
      )}
      {message && <p className="text-sm text-zinc-300">{message}</p>}
      {(save.isError || sync.isError) && (
        <p className="text-sm text-red-400">{(save.error ?? sync.error)?.message}</p>
      )}
      {available && folder && <ObsidianImport key={folder} projectId={projectId} />}
    </section>
  );
}
