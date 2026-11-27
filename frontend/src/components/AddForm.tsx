import { useState, type FormEvent } from 'react';

type Props = {
  label: string;
  placeholder: string;
  onAdd: (value: string) => Promise<unknown>;
};

/** One text field plus an Add button. Clears itself after a successful add. */
export function AddForm({ label, placeholder, onAdd }: Props) {
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = value.trim();
    if (!trimmed) return;
    setBusy(true);
    try {
      await onAdd(trimmed);
      setValue('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex gap-2">
      <input
        aria-label={label}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        placeholder={placeholder}
        className="min-w-0 flex-1 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2 text-sm placeholder:text-zinc-500 focus:border-amber-400 focus:outline-none"
      />
      <button
        type="submit"
        disabled={busy || !value.trim()}
        className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-medium text-zinc-900 disabled:opacity-40"
      >
        Add
      </button>
    </form>
  );
}
