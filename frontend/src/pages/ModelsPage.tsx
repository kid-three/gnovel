import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, unwrap, type ModeModels } from '../api/client';

const modeInfo: Record<ModeModels['mode'], { label: string; description: string }> = {
  live_chat: { label: 'Live chat', description: 'Brainstorming replies, typed or spoken.' },
  deep_reasoning: {
    label: 'Deep reasoning',
    description: 'Story bible work and chapter reviews.',
  },
  utility: { label: 'Utility', description: 'Transcript cleanup and image prompts.' },
  image: { label: 'Image', description: 'Rough storyboard frames, about $0.04 each.' },
};

export function ModelsPage() {
  const modes = useQuery({
    queryKey: ['models'],
    queryFn: async () => unwrap(await api.GET('/api/models')),
  });

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Models</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Pick the OpenRouter model for each mode. The choices come from the backend .env.
        </p>
      </div>

      {modes.isPending && <p className="text-zinc-400">Loading…</p>}
      {modes.isError && <p className="text-red-400">Could not load models.</p>}
      {modes.data?.map((mode) => (
        <ModeCard key={mode.mode} mode={mode} />
      ))}
    </section>
  );
}

function ModeCard({ mode }: { mode: ModeModels }) {
  const queryClient = useQueryClient();
  const choose = useMutation({
    mutationFn: async (model: string) =>
      unwrap(
        await api.PUT('/api/models/{mode}', {
          params: { path: { mode: mode.mode } },
          body: { model },
        }),
      ),
    onSuccess: (updated) =>
      queryClient.setQueryData<ModeModels[]>(['models'], (old) =>
        old?.map((m) => (m.mode === updated.mode ? updated : m)),
      ),
  });
  const info = modeInfo[mode.mode];
  const envName = `OPENROUTER_MODEL_${mode.mode.toUpperCase()}`;

  return (
    <fieldset className="space-y-2 rounded-xl border border-zinc-800 bg-zinc-800/50 p-4">
      <legend className="px-1 font-medium">{info.label}</legend>
      <p className="text-sm text-zinc-400">{info.description}</p>

      {mode.options.length === 0 && (
        <p className="text-sm text-amber-400">No model set. Add {envName} to the .env.</p>
      )}
      {mode.options.map((model) => (
        <label
          key={model}
          className="flex items-center gap-3 rounded-lg px-2 py-2 active:bg-zinc-800"
        >
          <input
            type="radio"
            name={mode.mode}
            value={model}
            checked={model === mode.active}
            disabled={choose.isPending}
            onChange={() => choose.mutate(model)}
            className="accent-amber-400"
          />
          <span className="min-w-0 flex-1 break-all text-sm">{model}</span>
          {model === mode.default && <span className="text-xs text-zinc-500">default</span>}
        </label>
      ))}
      {choose.isError && <p className="text-sm text-red-400">{choose.error.message}</p>}
    </fieldset>
  );
}
