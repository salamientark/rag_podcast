/**
 * Browser smoke test of the episode pages, on fixtures.
 *
 *   PODCAST_DATA_SOURCE=fixtures pnpm build && pnpm start -p 3217 &
 *   pnpm smoke
 *
 * Uses the system Chrome through playwright-core (no browser download).
 */
import { chromium } from 'playwright-core';

const BASE = process.env.SMOKE_BASE_URL ?? 'http://localhost:3217';
const CHROME = process.env.CHROME_PATH ?? '/usr/sbin/google-chrome-stable';
const ALIGNED = '/podcasts/les-ondes-numeriques/42';
const UNALIGNED = '/podcasts/cafe-des-sciences/14';
const NO_TRANSCRIPT = '/podcasts/cafe-des-sciences/12';

const failures = [];
const check = (name, ok, detail = '') => {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` (${detail})` : ''}`);
  if (!ok) failures.push(name);
};
const near = (value, target, tolerance = 4) =>
  typeof value === 'number' && Math.abs(value - target) <= tolerance;

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ['--autoplay-policy=no-user-gesture-required', '--mute-audio'],
});
const errors = [];
const watch = (page) => {
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
};
const audioOf = (page) =>
  page.evaluate(() => {
    const audio = document.querySelector('audio');
    return audio ? { t: audio.currentTime, paused: audio.paused } : null;
  });
const activeCue = async (page) =>
  Number(
    await page
      .locator('[aria-current="true"]')
      .getAttribute('data-cue', { timeout: 3000 })
      .catch(() => Number.NaN),
  );

try {
  const page = await browser.newPage();
  watch(page);

  // Home: rotating title, podcast strip that sets the scope, ask box.
  await page.goto(BASE);
  const heroName = page.getByTestId('hero-name');
  const firstName = await heroName.innerText();
  await page.waitForTimeout(3200);
  check(
    'home title rotates podcast names',
    (await heroName.innerText()) !== firstName,
  );
  const chip = page.getByTestId('podcast-chip').nth(1);
  const chipName = (await chip.locator('span').innerText()).trim();
  await chip.click();
  check(
    'clicking a podcast scopes the question',
    (await page.getByTestId('ask-scope').innerText()).includes(chipName),
  );
  check(
    'the title shows the chosen podcast',
    (await heroName.innerText()) === chipName,
  );
  await page.waitForTimeout(3200);
  check(
    'the title stops rotating once chosen',
    (await heroName.innerText()) === chipName,
  );
  await chip.click();
  check(
    'clicking again clears the scope',
    (await page.getByTestId('ask-scope').innerText()).includes(
      'Tous les podcasts',
    ),
  );
  await page.getByLabel('Votre question').fill('Une question');
  await page.keyboard.press('Enter');
  check(
    'asking is acknowledged',
    await page.getByTestId('ask-notice').isVisible(),
  );

  // Podcasts -> podcast -> episode, by clicking.
  await page.getByRole('link', { name: 'Podcasts', exact: true }).click();
  const cards = page.getByTestId('podcast-card');
  await cards.first().waitFor();
  check('catalog lists two podcasts or more', (await cards.count()) >= 2);
  await cards.first().click();
  await page.getByTestId('episode-row').first().waitFor();
  check('podcast page lists episodes', true);
  await page.getByTestId('episode-row').first().click();
  await page.getByTestId('transcript').waitFor();
  check(
    'episode page shows a summary',
    await page.getByTestId('summary').isVisible(),
  );
  check(
    'no player bar before playing',
    (await page.getByTestId('player-bar').count()) === 0,
  );

  // Click a turn: the audio seeks there and the turn is highlighted.
  await page.locator('[data-cue="10"]').click();
  await page.waitForTimeout(1500);
  let audio = await audioOf(page);
  check('click on a turn seeks', near(audio?.t, 101), `t=${audio?.t}`);
  check('audio is playing', audio?.paused === false);
  check('the clicked turn is current', (await activeCue(page)) === 10);
  check(
    'player bar is shown',
    await page.getByTestId('player-bar').isVisible(),
  );

  // Client navigation keeps the audio playing.
  await page.getByRole('link', { name: 'Podcasts', exact: true }).click();
  await page.getByTestId('podcast-card').first().waitFor();
  await page.waitForTimeout(1000);
  const afterNav = await audioOf(page);
  check(
    'audio survives navigation',
    afterNav?.paused === false && afterNav.t > audio.t,
    `t=${afterNav?.t}`,
  );

  // Back through the player bar: the current turn is highlighted again.
  await page.getByTestId('player-bar').getByRole('link').click();
  await page.getByTestId('transcript').waitFor();
  audio = await audioOf(page);
  check('player bar links back to the episode', page.url().endsWith(ALIGNED));
  check(
    'audio still playing on return',
    audio?.paused === false && audio.t > afterNav.t,
  );
  const current = await activeCue(page);
  check(
    'current turn follows playback',
    current === Math.floor(audio.t / 10),
    `cue=${current}`,
  );

  // Search inside the transcript, without accents.
  await page.getByLabel('Rechercher dans la transcription').fill('ecran');
  const hits = await page.locator('[data-cue]').count();
  const marks = await page.locator('[data-cue] mark').allInnerTexts();
  check('search filters the turns', hits > 0 && hits < 66, `hits=${hits}`);
  check(
    'search highlights the accented word',
    marks.length >= hits && marks.every((m) => m.toLowerCase() === 'écran'),
  );
  await page.getByLabel('Rechercher dans la transcription').fill('zzzz');
  check(
    'no match is reported',
    (await page.locator('[data-cue]').count()) === 0,
  );

  // Deep link on a cold load.
  const cold = await browser.newPage();
  watch(cold);
  await cold.goto(`${BASE}${ALIGNED}?t=600`);
  await cold.waitForTimeout(2500);
  const deep = await audioOf(cold);
  check('?t=600 starts near 600 s', near(deep?.t, 602, 5), `t=${deep?.t}`);
  check('?t=600 highlights the turn', (await activeCue(cold)) === 60);

  // Back to a ?t= page must not take over what is playing.
  await cold.locator('header a[href="/podcasts"]').click();
  await cold.waitForURL(`${BASE}/podcasts`);
  await cold.evaluate(() => {
    document.querySelector('audio').currentTime = 30;
  });
  await cold.goBack();
  await cold.waitForURL(/t=600/);
  await cold.waitForTimeout(1500);
  const back = await audioOf(cold);
  check(
    'Back to ?t=600 does not seek again',
    near(back?.t, 31, 5),
    `t=${back?.t}`,
  );

  // Unaligned audio is labelled, missing transcript is explained, 404 works.
  await cold.goto(`${BASE}${UNALIGNED}`);
  check(
    'unaligned audio is labelled approximate',
    await cold.getByTestId('approximate-note').isVisible(),
  );
  check(
    'unaligned turns show approximate times',
    (await cold.locator('[data-cue="1"]').innerText()).includes('≈'),
  );
  await cold.goto(`${BASE}${NO_TRANSCRIPT}`);
  check(
    'episode without transcript still renders',
    await cold.getByTestId('listen').isVisible(),
  );
  check(
    'and has no transcript list',
    (await cold.getByTestId('transcript').count()) === 0,
  );
  const before = errors.length;
  const missing = await cold.goto(`${BASE}/podcasts/inconnu/1`);
  check('unknown episode answers 404', missing?.status() === 404);
  const bad = await cold.goto(`${BASE}${ALIGNED}abc`);
  check('non-numeric episode answers 404', bad?.status() === 404);
  errors.length = before; // the browser logs the two expected 404s

  check('no console error', errors.length === 0, errors.join(' | '));
} finally {
  await browser.close();
}

if (failures.length > 0) {
  console.error(`\n${failures.length} check(s) failed.`);
  process.exit(1);
}
console.log('\nSmoke test passed.');
