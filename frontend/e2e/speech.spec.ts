import { expect, test, type Page, type TestInfo } from '@playwright/test';

import { mockApi } from './api';
import { installFakeAudio } from './fakeAudio';

const overlay = (page: Page) => page.getByRole('region', { name: 'Reading aloud' });

/** Save a screenshot as e2e/screenshots/<browser>-<name>.png for a person to look at. */
async function shot(page: Page, info: TestInfo, name: string) {
  await page.screenshot({ path: `e2e/screenshots/${info.project.name}-${name}.png` });
}

test('the overlay shows while a message is read aloud, with pause, resume and stop', async ({
  page,
}, info) => {
  await page.addInitScript(installFakeAudio, 30);
  await mockApi(page, { firstPartDelayMs: 1500 });
  await page.goto('/projects/3/session');
  await expect(page.getByText('Here is a review of chapter one.')).toBeVisible();
  await shot(page, info, '0-session');

  await page.getByRole('button', { name: 'Read aloud' }).click();
  await expect(overlay(page)).toContainText('Preparing audio…');
  await expect(page.getByRole('button', { name: 'Stop reading' })).toBeVisible();
  await shot(page, info, '1-preparing');

  await expect(overlay(page)).toContainText('Reading aloud');
  await page.waitForTimeout(1500); // Let the progress line move.
  await shot(page, info, '2-reading');

  await overlay(page).getByRole('button', { name: 'Pause' }).click();
  await expect(overlay(page)).toContainText('Paused');
  await shot(page, info, '3-paused');

  await overlay(page).getByRole('button', { name: 'Resume' }).click();
  await expect(overlay(page)).toContainText('Reading aloud');

  await overlay(page).getByRole('button', { name: 'Stop' }).click();
  await expect(overlay(page)).toBeHidden();
  await expect(page.getByRole('button', { name: 'Read aloud' })).toBeVisible();
});

test('reads every part in order, then the overlay goes away', async ({ page }) => {
  await page.addInitScript(installFakeAudio, 0.5);
  const { speech } = await mockApi(page);
  await page.goto('/projects/3/session');
  await page.getByRole('button', { name: 'Read aloud' }).click();
  await expect(overlay(page)).toBeVisible();
  await expect(overlay(page)).toBeHidden({ timeout: 5000 });
  expect(speech.map((r) => new URL(r.url()).searchParams.get('part'))).toEqual(['0', '1']);
});

test('a pause holds; resume carries on into the next part', async ({ page }) => {
  await page.addInitScript(installFakeAudio, 1);
  const { speech } = await mockApi(page);
  await page.goto('/projects/3/session');
  await page.getByRole('button', { name: 'Read aloud' }).click();
  await expect(overlay(page)).toContainText('Reading aloud');
  await overlay(page).getByRole('button', { name: 'Pause' }).click();
  await page.waitForTimeout(1500); // Longer than a part: paused, it must not finish or move on.
  await expect(overlay(page)).toContainText('Paused');
  await overlay(page).getByRole('button', { name: 'Resume' }).click();
  await expect(overlay(page)).toBeHidden({ timeout: 5000 });
  expect(speech).toHaveLength(2);
});

test('unlocks audio inside the tap, before any network wait (iPhone Safari rule)', async ({
  page,
}) => {
  await page.addInitScript(installFakeAudio, 0.3);
  await mockApi(page);
  await page.goto('/projects/3/session');
  await page.getByRole('button', { name: 'Read aloud' }).click();
  await expect(overlay(page)).toBeHidden({ timeout: 5000 });
  const log = await page.evaluate(() => (window as unknown as { __audioLog: string[] }).__audioLog);
  const fromTap = log.slice(log.findIndex((line) => line.startsWith('play')));
  // iPhone only lets a page play sound it started during a tap: the silent clip must play
  // first, inside the tap, and the speech must reuse that same unlocked element.
  expect(fromTap[0]).toBe('play unlock element1 in-tap');
  expect(fromTap[1]).toBe('fetch /api/messages/2/speech/parts');
  const plays = fromTap.filter((line) => line.startsWith('play speech'));
  expect(plays).toHaveLength(2);
  expect(plays.every((line) => line.includes('element1'))).toBe(true);
});

test('speech controls are big enough to hit with a thumb', async ({ page }) => {
  await page.addInitScript(installFakeAudio, 30);
  await mockApi(page);
  await page.goto('/projects/3/session');
  const listen = page.getByRole('button', { name: 'Read aloud' });
  const sizes = [await listen.boundingBox()];
  await listen.click();
  await expect(overlay(page)).toContainText('Reading aloud');
  sizes.push(await page.getByRole('button', { name: 'Stop reading' }).boundingBox());
  for (const name of ['Pause', 'Stop'])
    sizes.push(await overlay(page).getByRole('button', { name }).boundingBox());
  for (const box of sizes) {
    expect(box!.height).toBeGreaterThanOrEqual(36);
    expect(box!.width).toBeGreaterThanOrEqual(36);
  }
});
