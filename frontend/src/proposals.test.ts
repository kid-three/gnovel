import { describe, expect, it } from 'vitest';

import type { ProjectOutline } from './api/client';
import { describeOperation, operationDetails, outlineNames } from './proposals';

const outline = {
  id: 3,
  title: 'Night Harbor',
  logline: '',
  created_at: '',
  updated_at: '',
  chapters: [
    {
      id: 10,
      project_id: 3,
      position: 0,
      title: 'Arrival',
      summary: '',
      scenes: [
        {
          id: 20,
          chapter_id: 10,
          position: 0,
          title: 'The Pier',
          summary: '',
          panels: [
            { id: 30, scene_id: 20, position: 0, description: '', dialogue: '', dialogue_en: '' },
          ],
        },
      ],
    },
  ],
  unsorted: [{ id: 21, chapter_id: 99, position: 0, title: 'Someday', summary: '', panels: [] }],
} satisfies ProjectOutline;

describe('describeOperation', () => {
  const names = outlineNames(outline);

  it('names existing items from the outline', () => {
    expect(describeOperation({ op: 'add_scene', chapter_id: 10, title: 'Storm' }, names)).toBe(
      'Add scene “Storm” to “Arrival”',
    );
    expect(
      describeOperation({ op: 'update_panel', panel_id: 30, description: 'Wide' }, names),
    ).toBe('Edit panel 1 of “The Pier” (ch 1): description → “Wide”');
  });

  it('describes scene moves and the Unsorted bin', () => {
    expect(
      describeOperation(
        { op: 'move_scene', scene_id: 21, chapter_id: 10, after_scene_id: 20 },
        names,
      ),
    ).toBe('Move scene “Someday” after “The Pier” in “Arrival”');
    expect(
      describeOperation({ op: 'move_scene', scene_id: 20, chapter_id: 10, at_start: true }, names),
    ).toBe('Move scene “The Pier” to the start of “Arrival”');
    expect(describeOperation({ op: 'move_scene', scene_id: 20, chapter_id: null }, names)).toBe(
      'Move scene “The Pier” to Unsorted',
    );
    expect(describeOperation({ op: 'add_scene', title: 'Idea' }, names)).toBe(
      'Add scene “Idea” to Unsorted',
    );
  });

  it('falls back to ids for unknown items', () => {
    expect(describeOperation({ op: 'add_panel', scene_id: 99, description: 'Gulls' })).toBe(
      'Add panel to scene #99: Gulls',
    );
  });

  it('summarises nested content', () => {
    const op = {
      op: 'add_chapter' as const,
      title: 'Storm',
      summary: 'Everything floods',
      scenes: [{ title: 'Surge', summary: '', panels: [] }],
    };
    expect(describeOperation(op)).toBe('Add chapter “Storm” with 1 scene');
    expect(operationDetails(op)).toEqual(['Everything floods', 'Scene “Surge”']);
  });
});
