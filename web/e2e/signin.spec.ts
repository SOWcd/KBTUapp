import { test, expect } from './fixtures';
import { browserSession } from './gpaquest-browser';
import { signinDoor } from './signin';

test.use({ qaArgs: ['--signin'] });

test.beforeEach(async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'WebKit drops secure browser session cookies at the HTTP QA loopback address');
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'en'));
  await page.route('https://notes.example/**', (r) => r.fulfill({ contentType: 'text/html', body: '<p>Site</p>' }));
});

test('an unknown return address shows our error and never leaves', async ({ page, qa }) => {
  const sites: string[] = [];
  page.on('request', (r) => { if (!r.url().startsWith(qa.url)) sites.push(r.url()); });
  await page.goto(signinDoor(qa, 'notes', { redirect_uri: 'https://notes.example/back/' }));
  await expect(page.getByText("This sign-in link doesn't work.")).toBeVisible();
  expect(sites.filter((u) => u.includes('notes.example'))).toEqual([]);
});

test('one tap returns a code, the state untouched and our issuer; Cancel returns access_denied', async ({ page, qa, context }) => {
  await browserSession(qa, context);
  await page.goto(signinDoor(qa, 'notes'));
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL(/^https:\/\/notes\.example\/back\?/);
  const back = new URL(page.url()).searchParams;
  expect(back.get('code')).toMatch(/^[A-Za-z0-9_-]{43}$/);
  expect(back.get('state')).toBe('site state/1+=');
  expect(back.get('iss')).toBe('https://kbtu.sow.kz');
  // a yes given: no second question, still one tap
  await page.goto(signinDoor(qa, 'notes'));
  await expect(page.getByRole('button', { name: 'Continue to Study Notes' })).toBeVisible();
  await page.getByRole('button', { name: 'Cancel' }).click();
  await page.waitForURL(/^https:\/\/notes\.example\/back\?/);
  expect(new URL(page.url()).searchParams.get('error')).toBe('access_denied');
});
