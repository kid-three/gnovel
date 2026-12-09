import { expect, test } from '@playwright/test';

import { mockApi } from './api';

/**
 * Dictation in the message box, end to end in the browser: a fake microphone (Chromium's
 * test tone) and a mocked voice socket. Tap the mic, words appear while "talking", tap ✓,
 * edit, dictate more, then Send: only Send posts the message.
 */
test('dictate, pause, edit and send only when ready', async ({ page, browserName, context }) => {
  test.skip(browserName !== 'chromium', 'Fake microphone is a Chromium feature');
  await context.grantPermissions(['microphone']);
  await mockApi(page);

  const said = [['Quiero que Ximena', 'llegue de noche'], ['y que llueva']];
  let round = 0;
  let audioFrames = 0;
  const starts: unknown[] = [];
  await page.routeWebSocket(/\/ws\/sessions\/7\/voice$/, (ws) => {
    ws.onMessage((message) => {
      if (typeof message !== 'string') {
        audioFrames += 1;
        return;
      }
      const command = JSON.parse(message) as { type: string };
      if (command.type === 'start') {
        starts.push(command);
        ws.send(JSON.stringify({ type: 'listening' }));
        const words = said[round]!;
        ws.send(JSON.stringify({ type: 'transcript', text: words[0], final: true }));
        ws.send(JSON.stringify({ type: 'transcript', text: words.join(' '), final: false }));
      }
      if (command.type === 'stop') {
        const text = said[round]!.join(' ');
        round += 1;
        ws.send(JSON.stringify({ type: 'processing', text }));
        setTimeout(() => ws.send(JSON.stringify({ type: 'dictation', text, language: 'es' })), 200);
      }
    });
  });

  const posts: unknown[] = [];
  await page.route('**/api/sessions/7/messages', async (route) => {
    posts.push(route.request().postDataJSON());
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        user_message: { id: 90, role: 'user', content: 'x', created_at: '' },
        assistant_message: { id: 91, role: 'assistant', content: '¿A qué hora?', created_at: '' },
        proposals: [],
        model: 'test/live-chat',
        cost_usd: '0.002',
      }),
    });
  });

  await page.goto('/projects/3/session');
  const box = page.getByRole('textbox', { name: 'Message' });
  await page.getByRole('button', { name: 'Dictate' }).click();

  // Words show in the box while listening; nothing is sent on a pause.
  await expect(box).toHaveValue('Quiero que Ximena llegue de noche');
  await expect(page.getByText('Listening… tap ✓ when you are done')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled();
  await page.waitForTimeout(500);
  expect(audioFrames).toBeGreaterThan(0); // The fake microphone's audio went out.
  expect(posts).toEqual([]);

  await page.getByRole('button', { name: 'Done dictating' }).click();
  await expect(page.getByRole('button', { name: 'Dictate' })).toBeEnabled();
  await expect(box).toHaveValue('Quiero que Ximena llegue de noche');

  // Edit by keyboard, then dictate more: it is added after the edit.
  await box.press('End');
  await box.pressSequentially(', en Tepito');
  await page.getByRole('button', { name: 'Dictate' }).click();
  await expect(box).toHaveValue('Quiero que Ximena llegue de noche, en Tepito y que llueva');
  await page.getByRole('button', { name: 'Done dictating' }).click();
  await expect(page.getByRole('button', { name: 'Dictate' })).toBeEnabled();
  expect(starts).toEqual([
    { type: 'start', hands_free: false, mode: 'dictate' },
    { type: 'start', hands_free: false, mode: 'dictate' },
  ]);
  expect(posts).toEqual([]);

  await page.getByRole('button', { name: 'Send' }).click();
  await expect(box).toHaveValue('');
  expect(posts).toEqual([
    { content: 'Quiero que Ximena llegue de noche, en Tepito y que llueva', dictated: true },
  ]);
  await page.screenshot({ path: 'e2e/screenshots/dictation-sent.png' });
});
