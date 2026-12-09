import type { ProjectOutline, Schemas } from './api/client';

export type Operation = Schemas['ProposalRead']['operations'][number];

type Names = {
  chapters: Map<number, string>;
  scenes: Map<number, string>;
  panels: Map<number, string>;
};

/** id → label lookups so proposals can say "scene “The Pier”" instead of "scene 20". */
export function outlineNames(outline: ProjectOutline | undefined): Names {
  const names: Names = { chapters: new Map(), scenes: new Map(), panels: new Map() };
  outline?.chapters.forEach((chapter, ci) => {
    names.chapters.set(chapter.id, `“${chapter.title}”`);
    chapter.scenes.forEach((scene) => {
      names.scenes.set(scene.id, `“${scene.title}”`);
      scene.panels.forEach((panel, pi) => {
        names.panels.set(panel.id, `panel ${pi + 1} of “${scene.title}” (ch ${ci + 1})`);
      });
    });
  });
  outline?.unsorted.forEach((scene) => {
    names.scenes.set(scene.id, `“${scene.title}”`);
    scene.panels.forEach((panel, pi) => {
      names.panels.set(panel.id, `panel ${pi + 1} of “${scene.title}” (Unsorted)`);
    });
  });
  return names;
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}

/** One readable line per operation. */
export function describeOperation(op: Operation, names: Names = outlineNames(undefined)): string {
  const chapter = (id: number | null | undefined) =>
    id == null ? 'Unsorted' : (names.chapters.get(id) ?? `chapter #${id}`);
  const scene = (id: number) => names.scenes.get(id) ?? `scene #${id}`;
  const panel = (id: number) => names.panels.get(id) ?? `panel #${id}`;
  const changed = (fields: Record<string, unknown>) =>
    Object.entries(fields)
      .filter(([, value]) => value !== undefined && value !== null)
      .map(([field, value]) => `${field} → “${String(value)}”`)
      .join(', ');

  switch (op.op) {
    case 'update_project':
      return `Project: ${changed({ title: op.title, logline: op.logline })}`;
    case 'add_chapter': {
      const scenes = op.scenes?.length ? ` with ${plural(op.scenes.length, 'scene')}` : '';
      return `Add chapter “${op.title}”${scenes}`;
    }
    case 'update_chapter':
      return `Chapter ${chapter(op.chapter_id)}: ${changed({ title: op.title, summary: op.summary })}`;
    case 'add_scene': {
      const panels = op.panels?.length ? ` with ${plural(op.panels.length, 'panel')}` : '';
      return `Add scene “${op.title}” to ${chapter(op.chapter_id)}${panels}`;
    }
    case 'update_scene':
      return `Scene ${scene(op.scene_id)}: ${changed({ title: op.title, summary: op.summary })}`;
    case 'move_scene': {
      const where =
        op.after_scene_id != null
          ? `after ${scene(op.after_scene_id)} in ${chapter(op.chapter_id)}`
          : `to the ${op.at_start ? 'start' : 'end'} of ${chapter(op.chapter_id)}`;
      return op.chapter_id == null && op.after_scene_id == null
        ? `Move scene ${scene(op.scene_id)} to Unsorted`
        : `Move scene ${scene(op.scene_id)} ${where}`;
    }
    case 'add_panel':
      return `Add panel to ${scene(op.scene_id)}: ${op.description || op.dialogue || '(empty)'}`;
    case 'update_panel':
      return `Edit ${panel(op.panel_id)}: ${changed({
        description: op.description,
        dialogue: op.dialogue,
        English: op.dialogue_en,
      })}`;
    case 'upsert_character':
      return `Character ${op.name}: ${op.description ?? ''}`;
    case 'upsert_location':
      return `Location ${op.name}: ${op.description ?? ''}`;
    case 'add_world_rule':
      return `World rule: ${op.rule}`;
    case 'set_style_notes':
      return `Style notes → “${op.style_notes}”`;
  }
}

/** Extra lines for nested content (scene summaries, panels), shown under the main line. */
export function operationDetails(op: Operation): string[] {
  switch (op.op) {
    case 'add_chapter':
      return [
        ...(op.summary ? [op.summary] : []),
        ...(op.scenes ?? []).map((s) => `Scene “${s.title}”${s.summary ? `: ${s.summary}` : ''}`),
      ];
    case 'add_scene':
      return [
        ...(op.summary ? [op.summary] : []),
        ...(op.panels ?? []).map((p, i) => `Panel ${i + 1}: ${p.description || p.dialogue || ''}`),
      ];
    case 'add_panel':
      return op.description && op.dialogue ? [`Dialogue: ${op.dialogue}`] : [];
    default:
      return [];
  }
}
