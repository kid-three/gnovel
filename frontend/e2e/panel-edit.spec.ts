import { expect, test } from '@playwright/test';

import { mockApi } from './api';

/**
 * Editing a panel by voice: tap Edit, dictate what to change, see the suggested text, refine
 * by typing, tweak by hand and save. Nothing is saved before "Save panel".
 */
test('dictate a change to a panel, refine it and save', async ({
  page,
  browserName,
  context,
}, info) => {
  test.skip(browserName !== 'chromium', 'Fake microphone is a Chromium feature');
  await context.grantPermissions(['microphone']);
  await mockApi(page);

  await page.routeWebSocket(/\/ws\/projects\/3\/dictate$/, (ws) => {
    ws.onMessage((message) => {
      if (typeof message !== 'string') return;
      const command = JSON.parse(message) as { type: string };
      const text = 'que Ximena suene más enojada';
      if (command.type === 'start') {
        ws.send(JSON.stringify({ type: 'listening' }));
        ws.send(JSON.stringify({ type: 'transcript', text, final: true }));
      }
      if (command.type === 'stop') {
        ws.send(JSON.stringify({ type: 'processing', text }));
        ws.send(JSON.stringify({ type: 'dictation', text, language: 'es' }));
      }
    });
  });

  const suggestions: unknown[] = [];
  const replies = ['¡¿Y ahora qué, güey?! ¡Nadie vino por mí!', '¡Nadie vino por mí, güey!'];
  await page.route('**/api/panels/31/suggest', async (route) => {
    suggestions.push(route.request().postDataJSON());
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        description: 'Close on Ximena stepping off the boat, duffel bag on her shoulder.',
        dialogue: replies[suggestions.length - 1],
        dialogue_en: '',
        note: 'Made her line angrier.',
        cost_usd: '0.0009',
      }),
    });
  });
  const saved: unknown[] = [];
  await page.route('**/api/panels/31', async (route) => {
    if (route.request().method() !== 'PATCH') return route.fallback();
    saved.push(route.request().postDataJSON());
    await route.fulfill({ contentType: 'application/json', body: '{}' });
  });

  await page.goto('/projects/3');
  await page
    .getByRole('button', { name: 'Edit panel 2 of El muelle de los contrabandistas' })
    .click();
  const editor = page.getByRole('region', { name: 'Edit panel 2' });
  await editor.getByRole('button', { name: 'Dictate' }).click();
  const box = editor.getByRole('textbox', { name: 'What to change' });
  await expect(box).toHaveValue('que Ximena suene más enojada');
  await editor.getByRole('button', { name: 'Done dictating' }).click();
  await expect(editor.getByRole('button', { name: 'Dictate' })).toBeEnabled();
  await editor.getByRole('button', { name: 'Send' }).click();

  const dialogue = editor.getByRole('textbox', { name: /^Dialogue/ });
  await expect(dialogue).toHaveValue('¡¿Y ahora qué, güey?! ¡Nadie vino por mí!');
  await expect(editor.getByText('Made her line angrier.', { exact: false })).toBeVisible();
  await expect(editor.getByText('¿Y ahora qué, güey? Nadie vino por mí.')).toBeVisible(); // Old.
  expect(suggestions[0]).toEqual({
    instruction: 'que Ximena suene más enojada',
    dictated: true,
    draft: null,
  });
  expect(saved).toEqual([]);
  await page.screenshot({ path: `e2e/screenshots/${info.project.name}-panel-edit.png` });

  // Refine by typing: the model edits the suggestion, not the saved panel.
  await editor.getByRole('textbox', { name: 'What else to change' }).fill('más corto');
  await editor.getByRole('button', { name: 'Send' }).click();
  await expect(dialogue).toHaveValue('¡Nadie vino por mí, güey!');
  expect(suggestions[1]).toMatchObject({
    instruction: 'más corto',
    dictated: false,
    draft: { dialogue: '¡¿Y ahora qué, güey?! ¡Nadie vino por mí!' },
  });

  await dialogue.fill('¡Nadie vino por mí, güey! ¡Nadie!');
  await editor.getByRole('button', { name: 'Save panel' }).click();
  await expect(editor).toBeHidden();
  expect(saved).toEqual([
    {
      description: 'Close on Ximena stepping off the boat, duffel bag on her shoulder.',
      dialogue: '¡Nadie vino por mí, güey! ¡Nadie!',
      dialogue_en: '',
    },
  ]);
});
