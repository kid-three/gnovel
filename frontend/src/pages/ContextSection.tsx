import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, type ChangeEvent } from 'react';
import { useNavigate } from 'react-router-dom';

import { api, unwrap } from '../api/client';

function formatSize(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`;
}

export function ContextSection({ projectId }: { projectId: number }) {
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const queryKey = ['context', projectId];
  const params = { path: { project_id: projectId } };

  const documents = useQuery({
    queryKey,
    queryFn: async () => unwrap(await api.GET('/api/projects/{project_id}/context', { params })),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey });

  const upload = useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST('/api/projects/{project_id}/context', {
          params,
          // The generated type says string; at runtime we send the File as multipart.
          body: { file: file as unknown as string },
          bodySerializer: (body) => {
            const form = new FormData();
            form.append('file', body.file as unknown as File);
            return form;
          },
        }),
      ),
    onSuccess: refresh,
  });

  const remove = useMutation({
    mutationFn: async (documentId: number) =>
      unwrap(
        await api.DELETE('/api/context/{document_id}', {
          params: { path: { document_id: documentId } },
        }),
      ),
    onSuccess: refresh,
  });

  const navigate = useNavigate();
  const importWriting = useMutation({
    mutationFn: async (documentIds: number[] | null) =>
      unwrap(
        await api.POST('/api/projects/{project_id}/import', {
          params,
          body: { document_ids: documentIds },
        }),
      ),
    onSuccess: (log) => navigate(`/projects/${projectId}/session?s=${log.id}`),
  });

  async function onFiles(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    for (const file of files) await upload.mutateAsync(file).catch(() => undefined);
    event.target.value = '';
  }

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">Context</h2>
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          disabled={upload.isPending}
          className="rounded-lg border border-zinc-700 px-3 py-1.5 text-sm disabled:opacity-40"
        >
          {upload.isPending ? 'Uploading…' : 'Upload notes'}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".txt,.md,.docx,.pdf,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          multiple
          hidden
          aria-label="Upload context files"
          onChange={onFiles}
        />
      </div>
      <p className="text-sm text-zinc-400">
        Notes, drafts and research the AI can read: text, Markdown, Word (.docx) or PDF, up to 10 MB
        each. Import turns your existing writing into characters, places, chapters, scenes and
        panels, as proposals you accept or reject.
      </p>
      {documents.data && documents.data.length > 0 && (
        <button
          type="button"
          onClick={() => importWriting.mutate(null)}
          disabled={importWriting.isPending}
          className="rounded-lg bg-amber-500 px-3 py-1.5 text-sm font-medium text-zinc-900 disabled:opacity-40"
        >
          Import all into the story
        </button>
      )}
      {importWriting.isError && (
        <p className="text-sm text-red-400">{importWriting.error.message}</p>
      )}
      {upload.isError && <p className="text-sm text-red-400">{upload.error.message}</p>}

      <ul className="divide-y divide-zinc-800 rounded-xl border border-zinc-800">
        {documents.data?.length === 0 && (
          <li className="px-4 py-3 text-sm text-zinc-500">No context uploaded yet.</li>
        )}
        {documents.data?.map((doc) => (
          <li key={doc.id} className="flex items-center justify-between gap-3 px-4 py-3">
            <span className="min-w-0 truncate text-sm">{doc.filename}</span>
            <span className="flex shrink-0 items-center gap-3 text-xs text-zinc-500">
              {formatSize(doc.size_bytes)}
              <button
                type="button"
                onClick={() => importWriting.mutate([doc.id])}
                disabled={importWriting.isPending}
                className="text-zinc-400 hover:text-amber-400"
                aria-label={`Import ${doc.filename}`}
              >
                Import
              </button>
              <button
                type="button"
                onClick={() => remove.mutate(doc.id)}
                className="text-zinc-400 hover:text-red-400"
                aria-label={`Delete ${doc.filename}`}
              >
                Delete
              </button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
