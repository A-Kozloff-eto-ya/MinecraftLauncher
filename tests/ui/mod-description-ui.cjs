const {chromium, launchOptions} = require('./browser.cjs');
const assert = require('node:assert/strict');
const server=require('./browser.cjs').uiServer();

const body = [
 '<div align="center"><h1>Описание мода</h1><p>Работает с <strong>Fabric</strong> &amp; друзьями.</p></div>',
 '<picture><img src="https://assets.example.org/preview.svg" alt="Баннер мода" width="1600" height="800" onload="void 0"></picture>',
 '## Настройка\n\n- **Сборка**\n- [Инструкция](/mod/guide)\n\n| Версия | Загрузчик |\n| --- | --- |\n| 1.21 | Fabric |',
 '<details><summary>Дополнительно</summary><p>Можно выключить в настройках.</p></details>',
 '<iframe src="https://www.youtube-nocookie.com/embed/ExampleVideo" title="Видео"></iframe>',
 '<script type="text/plain">Не показывать служебный текст</script><form>Не показывать форму</form><a href="file:///C:/test">Локальная ссылка</a>',
 '```html\n<p>Пример HTML-кода</p>\n```',
].join('\n\n');

(async () => {
 await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
 const browser = await chromium.launch(launchOptions);
 try {
  const page = await browser.newPage({ viewport: { width: 860, height: 600 }, reducedMotion: 'reduce' });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('https://assets.example.org/preview.svg', async route => {
   assert(!route.request().headers().referer);
   await route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="800"><rect width="100%" height="100%" fill="#36694d"/></svg>' });
  });
  await page.addInitScript(body => {
   window.fixtureLinks = [];
   const profile = { id: 'fixture', name: 'Проверка', version: '1.21.1', edition: '1.21.1 · Fabric', loader: 'fabric', installed: true };
   window.pywebview = { api: { invoke: async (method, args) => {
    let data = null;
    if (method === 'snapshot') data = { profiles: [profile], selected: profile.id, recent: [], activity: {} };
    if (method === 'activity') data = {};
    if (method === 'search') data = { hits: [{ project_id: 'fixture-mod', title: 'Проверочный мод', description: '<b>Короткий</b> текст &amp; детали' }], installed: [], total_hits: 1 };
    if (method === 'project') data = { title: 'Проверочный мод', slug: 'fixture-mod', description: '<b>Короткий</b> текст &amp; детали', body };
    if (method === 'open_catalog_link') window.fixtureLinks.push(args.url);
    return { ok: true, data };
   } } };
  }, body);
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await page.getByRole('button', { name: 'Каталог', exact: true }).click();
  await page.getByText('Короткий текст & детали', { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Проверочный мод', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Проверочный мод' });
  const text = dialog.locator('.project-copy');
  await text.getByRole('heading', { name: 'Описание мода' }).waitFor();
  await text.getByRole('heading', { name: 'Настройка' }).waitFor();
  assert.equal(await text.locator('strong').count(), 2);
  assert.equal(await text.getByRole('row').count(), 2);
  assert.equal(await text.locator('pre').textContent(), '<p>Пример HTML-кода</p>\n');
  assert.equal(await text.locator('form,script,iframe,[onload]').count(), 0);
  assert.equal(await text.getByRole('link', { name: 'Локальная ссылка' }).count(), 0);
  const video = text.getByRole('link', { name: 'Смотреть видео в браузере' });
  assert.match(await video.getAttribute('href'), /youtube-nocookie\.com/);
  const image = text.getByRole('img', { name: 'Баннер мода' });
  await image.scrollIntoViewIfNeeded();
  await page.waitForFunction(() => document.querySelector('.project-copy img').naturalWidth > 0);
  assert((await image.boundingBox()).width <= (await text.boundingBox()).width);
  await text.getByText('Дополнительно', { exact: true }).click();
  await text.getByText('Можно выключить в настройках.').waitFor();
  await text.getByRole('link', { name: 'Инструкция' }).press('Enter');
  assert.deepEqual(await page.evaluate(() => window.fixtureLinks), ['https://modrinth.com/mod/guide']);
  assert.deepEqual(errors, []);
  await text.getByRole('heading', { name: 'Описание мода' }).scrollIntoViewIfNeeded();
  await page.screenshot({path:'build/ui-tests/mod-description-ui.png',animations:'disabled'});
  console.log('PASS mixed Markdown and HTML, responsive remote images, collapsible sections, table, literal code, link handoff and inert embeds.');
 } finally { await browser.close(); server.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
