import type { ReactNode } from 'react';

import type { ProjectOutline } from '../api/client';

type Scene = ProjectOutline['chapters'][number]['scenes'][number];

const iconButton =
  'flex h-9 min-w-9 items-center justify-center rounded border border-zinc-700 px-2 text-xs disabled:opacity-30';

/** One scene in the outline: a title row that collapses, with ↑ ↓ and Move. */
export function SceneItem({
  scene,
  label,
  collapsed,
  onToggle,
  canUp,
  canDown,
  onUp,
  onDown,
  onMove,
  busy,
  moveForm,
  children,
}: {
  scene: Scene;
  label: string;
  collapsed: boolean;
  onToggle: () => void;
  canUp: boolean;
  canDown: boolean;
  onUp: () => void;
  onDown: () => void;
  onMove: () => void;
  busy: boolean;
  moveForm: ReactNode;
  children: ReactNode;
}) {
  const panels = scene.panels.length;
  return (
    <li className="space-y-2" data-testid={`scene-${scene.id}`}>
      <div className="flex items-start gap-1">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          className="mr-auto min-w-0 flex-1 py-1 text-left text-sm"
        >
          <span className="block text-xs text-zinc-500">
            <span aria-hidden className="inline-block w-4">
              {collapsed ? '▸' : '▾'}
            </span>
            {label}
          </span>
          <span className="block pl-4 font-medium">{scene.title}</span>
          {collapsed && (
            <span className="block truncate pl-4 text-xs text-zinc-500">
              {panels} panel{panels === 1 ? '' : 's'}
              {scene.summary ? ` · ${scene.summary}` : ''}
            </span>
          )}
        </button>
        <button
          type="button"
          aria-label={`Move ${scene.title} up`}
          disabled={!canUp || busy}
          onClick={onUp}
          className={iconButton}
        >
          ↑
        </button>
        <button
          type="button"
          aria-label={`Move ${scene.title} down`}
          disabled={!canDown || busy}
          onClick={onDown}
          className={iconButton}
        >
          ↓
        </button>
        <button type="button" disabled={busy} onClick={onMove} className={iconButton}>
          Move…
        </button>
      </div>
      {moveForm}
      {!collapsed && children}
    </li>
  );
}
