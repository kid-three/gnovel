import { expect, test, type Page } from '@playwright/test';

import { mockApi } from './api';

/** Every page, with something on it that shows it loaded. */
const PAGES = [
  { name: 'projects', path: '/', ready: 'Night Harbor' },
  { name: 'outline', path: '/projects/3', ready: 'El muelle de los contrabandistas' },
  { name: 'bible', path: '/projects/3/bible', ready: 'Bonifacio “El Chulo” Echeverría' },
  { name: 'session', path: '/projects/3/session', ready: 'Here is a review of chapter one.' },
  { name: 'studio', path: '/projects/3/studio', ready: 'Wide shot: the harbor in fog' },
  { name: 'usage', path: '/usage', ready: '$1.23' },
  { name: 'models', path: '/models', ready: 'anthropic/claude-sonnet-5.5' },
];

/** Elements wider than the screen, which make the page scroll sideways on a phone. */
async function overflowing(page: Page) {
  return page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const wide: string[] = [];
    for (const el of document.querySelectorAll('body *')) {
      const box = el.getBoundingClientRect();
      if (box.width === 0 || box.right <= width + 1) continue;
      // Report the outermost offender, not every child inside it.
      if (wide.some((selector) => el.parentElement?.closest(selector))) continue;
      const label = (el.textContent ?? '').trim().slice(0, 40);
      wide.push(
        `${el.tagName.toLowerCase()}${el.className ? '.' + String(el.className).split(' ').join('.') : ''}`,
      );
      wide[wide.length - 1] += ` "${label}" right=${Math.round(box.right)} > ${width}`;
    }
    return { width, scrollWidth: document.documentElement.scrollWidth, wide };
  });
}

for (const { name, path, ready } of PAGES) {
  test(`${name}: fits the screen, nothing scrolls sideways`, async ({ page }, info) => {
    const api = await mockApi(page);
    await page.goto(path);
    await expect(page.getByText(ready).first()).toBeVisible();
    await page.screenshot({
      path: `e2e/screenshots/${info.project.name}-page-${name}.png`,
      fullPage: true,
    });
    const result = await overflowing(page);
    expect(result.wide, `too wide at ${result.width}px`).toEqual([]);
    expect(result.scrollWidth).toBeLessThanOrEqual(result.width);
    expect(api.unmocked).toEqual([]);
  });
}

test('assistant replies are formatted: lists and bold, no raw Markdown marks', async ({ page }) => {
  await mockApi(page);
  await page.goto('/projects/3/session');
  const message = page.getByRole('listitem').filter({ hasText: 'Here is a review' });
  const reply = message.locator(':scope > div').first(); // The bubble, not the proposals below.
  await expect(reply.locator('strong', { hasText: 'The market scene' })).toBeVisible();
  await expect(reply.locator('ul > li')).toHaveCount(2);
  await expect(reply.locator('ol > li')).toHaveCount(2);
  await expect(reply).not.toContainText('**');
});

test('form fields: readable, and big enough text that iPhone does not zoom in', async ({
  page,
}) => {
  await mockApi(page);
  const touch = await page.evaluate(() => matchMedia('(pointer: coarse)').matches);
  for (const { path, ready } of PAGES) {
    await page.goto(path);
    await expect(page.getByText(ready).first()).toBeVisible();
    const fields = await page.evaluate(() =>
      [...document.querySelectorAll('input, select, textarea')]
        .filter(
          (el) =>
            !['checkbox', 'radio', 'range', 'file', 'hidden'].includes(
              (el as HTMLInputElement).type,
            ),
        )
        .filter((el) => (el as HTMLElement).offsetParent !== null)
        .map((el) => {
          const style = getComputedStyle(el);
          return {
            field: el.getAttribute('aria-label') ?? el.getAttribute('placeholder') ?? el.tagName,
            fontSize: parseFloat(style.fontSize),
            color: style.color,
            background: style.backgroundColor,
            scheme: style.colorScheme,
          };
        }),
    );
    for (const field of fields) {
      // Dark controls, light text: never white on a native white box.
      expect(field.scheme, `${path} ${field.field}`).toContain('dark');
      expect(field.color, `${path} ${field.field}`).not.toBe(field.background);
      if (touch) expect(field.fontSize, `${path} ${field.field}`).toBeGreaterThanOrEqual(16);
    }
  }
});
