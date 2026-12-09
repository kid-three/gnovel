import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom';

import { api, unwrap, type TurnResult } from '../api/client';
import { Composer } from '../components/Composer';
import { Markdown } from '../components/Markdown';
import { ProposalCard } from '../components/ProposalCard';
import { SpeechOverlay } from '../components/SpeechOverlay';
import { Toast } from '../components/Toast';
import { formatCost, useToast } from '../toast';
import { lastProjectId, rememberProject } from '../lastProject';
import { outlineNames } from '../proposals';
import { appendText } from '../voice/appendText';
import { useVoice } from '../voice/useVoice';

const TASK_LABELS: Record<string, string> = {
  review: 'Chapter review',
  import: 'Import',
  translate: 'Translation',
  obsidian: 'Obsidian import',
};

/** A deep task session whose result has not arrived yet (its last message is the request). */
function isTaskPending(detail: { channel: string; messages: { role: string }[] } | undefined) {
  if (!detail || !(detail.channel in TASK_LABELS)) return false;
  return detail.messages.at(-1)?.role === 'user';
}

/** /session: open the last project's session page, or go pick a project. */
export function SessionRedirect() {
  const id = lastProjectId();
  return <Navigate to={id ? `/projects/${id}/session` : '/'} replace />;
}

export function SessionPage() {
  const projectId = Number(useParams().projectId);
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState('');
  const [lastTurn, setLastTurn] = useState<TurnResult | null>(null);
  // Whether any of the draft was dictated (the model is told names may be misheard).
  const dictated = useRef(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const projectParams = { params: { path: { project_id: projectId } } };

  const outline = useQuery({
    queryKey: ['outline', projectId],
    queryFn: async () => unwrap(await api.GET('/api/projects/{project_id}/outline', projectParams)),
    enabled: Number.isInteger(projectId),
  });
  const sessions = useQuery({
    queryKey: ['sessions', projectId],
    queryFn: async () =>
      unwrap(await api.GET('/api/projects/{project_id}/sessions', projectParams)),
    enabled: Number.isInteger(projectId),
  });

  // The session in the URL, else the most recent one.
  const sessionId = Number(searchParams.get('s')) || sessions.data?.[0]?.id;
  const detailKey = ['session', sessionId];
  const detail = useQuery({
    queryKey: detailKey,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/sessions/{session_id}', {
          params: { path: { session_id: sessionId! } },
        }),
      ),
    enabled: sessionId !== undefined,
    // Deep tasks (review, import, translate) answer from the worker: poll until they do.
    refetchInterval: (query) => (isTaskPending(query.state.data) ? 3000 : false),
  });
  const cost = useQuery({
    queryKey: ['session-cost', sessionId],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/sessions/{session_id}/cost', {
          params: { path: { session_id: sessionId! } },
        }),
      ),
    enabled: sessionId !== undefined,
  });
  const toast = useToast(6000);
  const taskPending = isTaskPending(detail.data);
  const wasPending = useRef(false);
  useEffect(() => {
    if (wasPending.current && !taskPending && detail.data) {
      void cost.refetch().then((result) => {
        const label = TASK_LABELS[detail.data.channel] ?? 'Task';
        if (result.data) toast.show(`${label} finished · cost ${formatCost(result.data.cost_usd)}`);
      });
      queryClient.invalidateQueries({ queryKey: ['outline', projectId] });
    }
    wasPending.current = taskPending;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskPending]);

  useEffect(() => {
    if (outline.isSuccess) rememberProject(projectId);
  }, [outline.isSuccess, projectId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [detail.data?.messages.length]);

  const createSession = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/projects/{project_id}/sessions', { ...projectParams, body: {} })),
    onSuccess: async (created) => {
      await queryClient.invalidateQueries({ queryKey: ['sessions', projectId] });
      setLastTurn(null);
      setSearchParams({ s: String(created.id) });
    },
  });

  const send = useMutation({
    mutationFn: async ({
      id,
      content,
      wasDictated,
    }: {
      id: number;
      content: string;
      wasDictated: boolean;
    }) =>
      unwrap(
        await api.POST('/api/sessions/{session_id}/messages', {
          params: { path: { session_id: id } },
          body: { content, dictated: wasDictated },
        }),
      ),
    onSuccess: (turn, { id }) => {
      setDraft('');
      dictated.current = false;
      setLastTurn(turn);
      if (speakRepliesRef.current) void speakRef.current(turn.assistant_message.id);
      queryClient.invalidateQueries({ queryKey: ['session', id] });
      queryClient.invalidateQueries({ queryKey: ['session-cost', id] });
      queryClient.invalidateQueries({ queryKey: ['sessions', projectId] });
    },
  });

  const sessionIdRef = useRef(sessionId);
  sessionIdRef.current = sessionId;
  const voice = useVoice({
    ensureSession: useCallback(async () => {
      if (sessionIdRef.current !== undefined) return sessionIdRef.current;
      return (await createSession.mutateAsync()).id;
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []),
    onDictation: (text) => {
      dictated.current = true;
      setDraft((current) => appendText(current, text));
    },
    onTurn: (turn) => {
      setLastTurn(turn);
      queryClient.invalidateQueries({ queryKey: ['session'] });
      queryClient.invalidateQueries({ queryKey: ['session-cost'] });
      queryClient.invalidateQueries({ queryKey: ['sessions', projectId] });
    },
  });
  const closeVoice = voice.close;
  const speakRef = useRef(voice.speak);
  speakRef.current = voice.speak;
  const speakRepliesRef = useRef(voice.speakReplies);
  speakRepliesRef.current = voice.speakReplies;
  // A voice socket belongs to one session: close it when the author switches session
  // (not when the first session is created for it).
  const voiceSessionId = useRef(sessionId);
  useEffect(() => {
    if (voiceSessionId.current !== undefined && voiceSessionId.current !== sessionId) closeVoice();
    voiceSessionId.current = sessionId;
  }, [sessionId, closeVoice]);

  const resolve = useMutation({
    mutationFn: async ({ id, action }: { id: number; action: 'accept' | 'reject' }) => {
      const params = { params: { path: { proposal_id: id } } };
      return unwrap(
        action === 'accept'
          ? await api.POST('/api/proposals/{proposal_id}/accept', params)
          : await api.POST('/api/proposals/{proposal_id}/reject', params),
      );
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: detailKey });
      queryClient.invalidateQueries({ queryKey: ['outline', projectId] });
      queryClient.invalidateQueries({ queryKey: ['story-bible', projectId] });
    },
  });

  async function submit() {
    const content = draft.trim();
    if (!content || send.isPending) return;
    // Unlock audio during the tap, so the reply can be read aloud when it arrives.
    if (voice.speakReplies) voice.primeAudio();
    let id = sessionId;
    if (id === undefined) id = (await createSession.mutateAsync()).id;
    send.mutate({ id, content, wasDictated: dictated.current });
  }

  if (outline.isError)
    return (
      <p className="text-zinc-400">
        Project not found.{' '}
        <Link to="/" className="text-amber-400">
          Back to projects
        </Link>
      </p>
    );

  const names = outlineNames(outline.data);
  const proposalsByMessage = new Map<number, NonNullable<typeof detail.data>['proposals']>();
  for (const proposal of detail.data?.proposals ?? []) {
    proposalsByMessage.set(proposal.message_id, [
      ...(proposalsByMessage.get(proposal.message_id) ?? []),
      proposal,
    ]);
  }
  const messages = detail.data?.messages ?? [];

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-2">
        <Link to={`/projects/${projectId}`} className="text-sm text-zinc-400">
          ← {outline.data?.title ?? 'Outline'}
        </Link>
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-semibold">Session</h1>
          <select
            aria-label="Choose session"
            value={sessionId ?? ''}
            onChange={(event) => {
              setLastTurn(null);
              setSearchParams({ s: event.target.value });
            }}
            className="ml-auto max-w-[45%] truncate rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-1.5 text-sm"
          >
            {sessions.data?.length === 0 && <option value="">No sessions yet</option>}
            {sessions.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.channel === 'voice' ? '🎙 ' : ''}
                {s.title || 'Untitled session'}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => createSession.mutate()}
            disabled={createSession.isPending}
            className="rounded-lg border border-zinc-700 px-3 py-1.5 text-sm disabled:opacity-40"
          >
            New
          </button>
        </div>
      </header>

      <ol className="space-y-4" aria-label="Messages">
        {messages.length === 0 && !send.isPending && (
          <li className="text-sm text-zinc-500">
            Talk through your story. Ask for ideas, or ask for changes: they arrive as proposals you
            accept or reject.
          </li>
        )}
        {messages.map((message) => (
          <li
            key={message.id}
            className={message.role === 'user' ? 'flex justify-end' : 'space-y-2'}
          >
            {message.role === 'user' ? (
              <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-amber-500/15 px-4 py-2 text-sm text-zinc-100">
                {message.content}
              </p>
            ) : (
              <div className="rounded-2xl bg-zinc-800/60 px-4 py-2 text-sm text-zinc-200">
                <Markdown text={message.content} />
              </div>
            )}
            {message.role === 'assistant' &&
              (voice.speech?.messageId === message.id ? (
                <button
                  type="button"
                  onClick={voice.stopSpeech}
                  aria-label="Stop reading"
                  className="inline-flex h-9 items-center gap-2 rounded-full border border-amber-500/60 bg-amber-500/10 px-3.5 text-sm text-amber-300 hover:bg-amber-500/20"
                >
                  <StopIcon />
                  Stop
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void voice.speak(message.id)}
                  aria-label="Read aloud"
                  className="inline-flex h-9 items-center gap-2 rounded-full border border-zinc-700 bg-zinc-800 px-3.5 text-sm text-zinc-200 hover:border-zinc-500 hover:bg-zinc-700"
                >
                  <SpeakerIcon />
                  Listen
                </button>
              ))}
            {proposalsByMessage.get(message.id)?.map((proposal) => (
              <ProposalCard
                key={proposal.id}
                proposal={proposal}
                names={names}
                busy={resolve.isPending}
                onAccept={() => resolve.mutate({ id: proposal.id, action: 'accept' })}
                onReject={() => resolve.mutate({ id: proposal.id, action: 'reject' })}
              />
            ))}
          </li>
        ))}
        {taskPending && (
          <li className="text-sm text-zinc-400">
            Working on it… The deep reasoning model can take a few minutes. You can leave this page;
            the result will be here.
          </li>
        )}
        {send.isPending && (
          <>
            <li className="flex justify-end">
              <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-amber-500/15 px-4 py-2 text-sm opacity-60">
                {send.variables.content}
              </p>
            </li>
            <li className="text-sm text-zinc-500">Thinking…</li>
          </>
        )}
      </ol>

      {cost.data && Number(cost.data.cost_usd) > 0 && (
        <p className="text-right text-xs text-zinc-500">
          Session cost {formatCost(cost.data.cost_usd)} · {cost.data.calls} calls
        </p>
      )}
      {lastTurn && !send.isPending && (
        <p className="text-right text-xs text-zinc-500">
          Last reply {formatCost(lastTurn.cost_usd)} · {lastTurn.model}
        </p>
      )}
      {send.isError && <p className="text-sm text-red-400">{send.error.message}</p>}
      {resolve.isError && <p className="text-sm text-red-400">{resolve.error.message}</p>}
      <div ref={bottomRef} />

      <div className="sticky bottom-[calc(2.75rem+env(safe-area-inset-bottom))] bg-zinc-900 py-2">
        <Composer
          draft={draft}
          setDraft={(text) => {
            setDraft(text);
            if (!text.trim()) dictated.current = false;
          }}
          onSend={() => void submit()}
          sending={send.isPending || createSession.isPending}
          voice={voice}
        />
      </div>
      <SpeechOverlay
        speech={voice.speech}
        onPause={voice.pauseSpeech}
        onResume={voice.resumeSpeech}
        onStop={voice.stopSpeech}
      />
      <Toast message={toast.message} />
    </div>
  );
}

function SpeakerIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden className="h-4 w-4 fill-current">
      <path d="M9.4 3.2a.75.75 0 0 1 1.1.66v12.28a.75.75 0 0 1-1.1.66L5.3 14H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h2.3z" />
      <path
        d="M13.5 7a4 4 0 0 1 0 6M15.7 4.8a7 7 0 0 1 0 10.4"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function StopIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden className="h-3.5 w-3.5 fill-current">
      <rect x="4" y="4" width="12" height="12" rx="2" />
    </svg>
  );
}
