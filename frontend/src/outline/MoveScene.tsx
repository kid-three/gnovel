import { useState } from 'react';

import type { ProjectOutline } from '../api/client';

type Scene = ProjectOutline['chapters'][number]['scenes'][number];

/** Where a scene goes: a chapter (null = Unsorted) and a position among the others there
 * (0 = first, null = last), as the move endpoint expects. */
export type MoveTarget = { chapterId: number | null; position: number | null };

const UNSORTED = 'unsorted';

export function MoveScene({
  outline,
  scene,
  pending,
  onMove,
  onCancel,
}: {
  outline: ProjectOutline;
  scene: Scene;
  pending: boolean;
  onMove: (target: MoveTarget) => void;
  onCancel: () => void;
}) {
  const [chapter, setChapter] = useState<string>(
    outline.unsorted.some((s) => s.id === scene.id) ? UNSORTED : String(scene.chapter_id),
  );
  const [place, setPlace] = useState('end');

  const others = (
    chapter === UNSORTED
      ? outline.unsorted
      : (outline.chapters.find((c) => String(c.id) === chapter)?.scenes ?? [])
  ).filter((s) => s.id !== scene.id);

  const submit = () =>
    onMove({
      chapterId: chapter === UNSORTED ? null : Number(chapter),
      position: place === 'end' ? null : place === 'start' ? 0 : Number(place) + 1,
    });

  return (
    <div className="space-y-2 rounded-lg border border-zinc-700 bg-zinc-900 p-3 text-sm">
      <p className="font-medium">Move “{scene.title}”</p>
      <label className="block">
        <span className="text-xs text-zinc-400">Part</span>
        <select
          aria-label="Move to part"
          value={chapter}
          onChange={(event) => {
            setChapter(event.target.value);
            setPlace('end');
          }}
          className="mt-1 block w-full rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-2"
        >
          {outline.chapters.map((c, ci) => (
            <option key={c.id} value={String(c.id)}>
              Ch {ci + 1} · {c.title}
            </option>
          ))}
          <option value={UNSORTED}>Unsorted</option>
        </select>
      </label>
      <label className="block">
        <span className="text-xs text-zinc-400">Place</span>
        <select
          aria-label="Place"
          value={place}
          onChange={(event) => setPlace(event.target.value)}
          className="mt-1 block w-full rounded-lg border border-zinc-700 bg-zinc-800 px-2 py-2"
        >
          <option value="start">At the start</option>
          {others.map((s, i) => (
            <option key={s.id} value={String(i)}>
              After “{s.title}”
            </option>
          ))}
          <option value="end">At the end</option>
        </select>
      </label>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={pending}
          onClick={submit}
          className="rounded-lg bg-amber-500 px-4 py-2 font-medium text-zinc-900 disabled:opacity-40"
        >
          Move
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="rounded-lg border border-zinc-700 px-4 py-2"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
