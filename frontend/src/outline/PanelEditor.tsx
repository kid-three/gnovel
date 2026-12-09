import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';

import { api, unwrap, type ProjectOutline } from '../api/client';
import { Composer } from '../components/Composer';
import { formatCost } from '../toast';
import { appendText } from '../voice/appendText';
import { useVoice } from '../voice/useVoice';

type Panel = ProjectOutline['chapters'][number]['scenes'][number]['panels'][number];
type Fields = { description: string; dialogue: string; dialogue_en: string };

const FIELDS: { key: keyof Fields; label: string }[] = [
  { key: 'description', label: 'Description' },
  { key: 'dialogue', label: 'Dialogue' },
  { key: 'dialogue_en', label: 'English dialogue' },
];

/**
 * Edit a panel by saying (or typing) what to change: the live chat model suggests new text,
 * which the author can tweak, refine with another request, and save. Or edit by hand.
 */
export function PanelEditor({
  projectId,
  panel,
  label,
  onClose,
}: {
  projectId: number;
  panel: Panel;
  label: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState('');
  const dictated = useRef(false);
  // The text being edited: null until the model suggests something or the author edits by hand.
  const [fields, setFields] = useState<Fields | null>(null);
  const [note, setNote] = useState('');

  const voice = useVoice({
    socketPath: `/ws/projects/${projectId}/dictate`,
    onDictation: (text) => {
      dictated.current = true;
      setDraft((current) => appendText(current, text));
    },
  });

  const suggest = useMutation({
    mutationFn: async (instruction: string) =>
      unwrap(
        await api.POST('/api/panels/{panel_id}/suggest', {
          params: { path: { panel_id: panel.id } },
          body: { instruction, dictated: dictated.current, draft: fields },
        }),
      ),
    onSuccess: (result) => {
      setFields({
        description: result.description,
        dialogue: result.dialogue,
        dialogue_en: result.dialogue_en,
      });
      const cost = Number(result.cost_usd) > 0 ? ` · ${formatCost(result.cost_usd)}` : '';
      setNote(result.note + cost);
      setDraft('');
      dictated.current = false;
    },
  });
  const save = useMutation({
    mutationFn: async (values: Fields) =>
      unwrap(
        await api.PATCH('/api/panels/{panel_id}', {
          params: { path: { panel_id: panel.id } },
          body: values,
        }),
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['outline', projectId] });
      onClose();
    },
  });

  const saved = (key: keyof Fields) => (panel[key] ?? '').trim();
  const changed = fields !== null && FIELDS.some(({ key }) => fields[key].trim() !== saved(key));

  return (
    <section
      aria-label={`Edit ${label}`}
      className="mt-2 space-y-3 rounded-xl border border-amber-500/40 bg-zinc-900 p-3"
    >
      <div className="flex items-center gap-2">
        <h4 className="mr-auto font-medium text-zinc-100">Edit {label}</h4>
        {fields === null && (
          <button
            type="button"
            onClick={() =>
              setFields({
                description: panel.description,
                dialogue: panel.dialogue,
                dialogue_en: panel.dialogue_en ?? '',
              })
            }
            className="text-sm text-zinc-400 underline"
          >
            Edit by hand
          </button>
        )}
      </div>

      {fields === null ? (
        <p className="text-sm text-zinc-400">
          Say or type what to change, for example &ldquo;make Toño&rsquo;s line angrier&rdquo; or
          &ldquo;she says she will not go back&rdquo;. You will see the new text before anything is
          saved.
        </p>
      ) : (
        <div className="space-y-2">
          {note && <p className="text-sm italic text-amber-200">{note}</p>}
          {FIELDS.map(({ key, label: fieldLabel }) => {
            const edited = fields[key].trim() !== saved(key);
            return (
              <label key={key} className="block space-y-1">
                <span className="flex items-center gap-2 text-xs text-zinc-400">
                  {fieldLabel}
                  {edited && <span className="text-amber-400">changed</span>}
                </span>
                {edited && panel[key] && (
                  <span className="block text-xs text-zinc-500 line-through">{panel[key]}</span>
                )}
                <textarea
                  value={fields[key]}
                  onChange={(event) => setFields({ ...fields, [key]: event.target.value })}
                  rows={Math.min(6, Math.max(2, Math.ceil(fields[key].length / 50)))}
                  className={`block w-full resize-y rounded-lg border bg-zinc-800 px-2 py-1.5 text-base ${
                    edited ? 'border-amber-500/60' : 'border-zinc-700'
                  }`}
                />
              </label>
            );
          })}
        </div>
      )}

      <Composer
        draft={draft}
        setDraft={(text) => {
          setDraft(text);
          if (!text.trim()) dictated.current = false;
        }}
        onSend={() => suggest.mutate(draft.trim())}
        sending={suggest.isPending}
        voice={voice}
        label={fields === null ? 'What to change' : 'What else to change'}
        placeholder={fields === null ? 'What should change?' : 'Anything else to change?'}
        options={false}
      />
      {suggest.isPending && <p className="text-sm text-zinc-400">Rewriting the panel…</p>}
      {(suggest.isError || save.isError) && (
        <p className="text-sm text-red-400">{(suggest.error ?? save.error)?.message}</p>
      )}

      <div className="flex flex-wrap gap-2">
        {fields !== null && (
          <button
            type="button"
            disabled={!changed || save.isPending || suggest.isPending}
            onClick={() => save.mutate(fields)}
            className="rounded-lg bg-amber-500 px-4 py-2 font-medium text-zinc-900 disabled:opacity-40"
          >
            {save.isPending ? 'Saving…' : 'Save panel'}
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            voice.close();
            onClose();
          }}
          className="rounded-lg border border-zinc-700 px-4 py-2"
        >
          Cancel
        </button>
      </div>
    </section>
  );
}
