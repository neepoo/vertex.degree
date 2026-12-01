const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const http = require('node:http');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

const navigationTimeout = 180000;

async function inspect(context, url, stacked) {
  const page = await context.newPage();
  const pageErrors = [];
  const networkRequests = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('request', request => {
    if (/^https?:/.test(request.url()) && request.url() !== url) {
      networkRequests.push(request.url());
    }
  });
  await page.goto(url + '#beginning--isomorphism', { timeout: navigationTimeout });
  const results = await page.evaluate(async () => {
    await MathJax.startup.promise;
    await reader.ready;
    // Whole-book checks run over the static document and every page template;
    // the mounted page is a copy of one template, so it is left out.
    const stage = document.getElementById('stage');
    const templates = Array.from(document.querySelectorAll('template[data-page]'), node => node.content);
    const everywhere = selector => [
      ...Array.from(document.querySelectorAll(selector)).filter(node => !stage.contains(node)),
      ...templates.flatMap(content => Array.from(content.querySelectorAll(selector))),
    ];
    const ids = everywhere('[id]').map(node => node.id);
    const known = new Set(ids);
    const overflow = document.documentElement.scrollWidth > innerWidth;
    const definition = document.querySelector('#beginning--isomorphism .defn');
    const firstPair = definition.querySelector('.parallel');
    const english = firstPair?.querySelector(':scope > .parallel-en');
    const chinese = firstPair?.querySelector(':scope > .parallel-zh');
    const pairBox = node => {
      if (!node) return null;
      const box = node.getBoundingClientRect();
      return {
        lang: node.lang,
        text: node.textContent.slice(0, 90),
        x: box.x,
        y: box.y,
        width: box.width,
        height: box.height,
      };
    };
    const definitionInlineMath = Array.from(definition.querySelectorAll('.math.inline'))
      .filter(node => {
        const width = node.querySelector('mjx-container > svg')?.getBoundingClientRect().width;
        return width > 0 && width <= 64;
      });
    return {
      chapterCount: everywhere('article.book-page').length,
      mountedPages: stage.children.length,
      coverHidden: getComputedStyle(document.querySelector('.cover')).display === 'none',
      formulas: document.querySelectorAll('mjx-container').length,
      unrenderedFormulas: stage.querySelectorAll('.math:not(:has(> mjx-container))').length,
      errors: Array.from(document.querySelectorAll('[data-mjx-error]'), node => ({
        error: node.getAttribute('data-mjx-error'),
        chapter: node.closest('article')?.id,
      })),
      embeddedImages: everywhere('img[src^="data:"]').length,
      imagesInLanguageColumns: everywhere('.parallel img').length,
      repeatedIds: ids.length - known.size,
      brokenLinks: everywhere('a[href^="#"]')
        .map(node => decodeURIComponent(node.getAttribute('href').slice(1)))
        .filter(id => !known.has(id)),
      overflow,
      prosePairs: everywhere('.parallel:has(> .parallel-en):has(> .parallel-zh)').length,
      firstDefinitionPair: { english: pairBox(english), chinese: pairBox(chinese) },
      firstDefinitionShortInlines: definitionInlineMath.length,
      firstDefinitionShortWithScrollers: definitionInlineMath.filter(node => getComputedStyle(node).overflowX !== 'visible').length,
      wideInlineMath: document.querySelectorAll('.math.inline.math-scroll').length,
      overflowSamples: overflow ? Array.from(document.querySelectorAll('main *'))
        .filter(node => {
          if (node.getBoundingClientRect().right <= innerWidth + 1) return false;
          for (let parent = node.parentElement; parent; parent = parent.parentElement) {
            if (getComputedStyle(parent).overflowX !== 'visible') return false;
          }
          return true;
        })
        .slice(0, 12)
        .map(node => ({
          tag: node.tagName,
          className: node.getAttribute('class'),
          width: node.getBoundingClientRect().width,
          page: node.closest('article')?.id,
        })) : [],
    };
  });
  console.log(JSON.stringify({
    url,
    ...results,
    pageErrors,
    networkRequests,
  }, null, 2));
  assert.ok(results.formulas > 0, 'Expected offline formula rendering');
  assert.equal(results.mountedPages, 1, 'Only the page being read should be in the document');
  assert.ok(results.coverHidden, 'The cover should give way to the page being read');
  assert.equal(results.unrenderedFormulas, 0, 'Every formula on the mounted page should be typeset');
  assert.equal(results.embeddedImages, 494, 'The original figures and cover should appear once');
  assert.equal(results.imagesInLanguageColumns, 0, 'Figures should be shared by both languages');
  assert.equal(pageErrors.length, 0);
  assert.equal(networkRequests.length, 0);
  assert.equal(results.repeatedIds, 0);
  assert.equal(results.brokenLinks.length, 0);
  assert.equal(results.overflow, false);
  assert.ok(results.prosePairs > 5000, 'Expected aligned bilingual prose throughout the book');
  const { english, chinese } = results.firstDefinitionPair;
  assert.ok(english?.width > 0 && chinese?.width > 0, 'Both versions of Definition 2.1 must be visible');
  assert.equal(english.lang, 'en');
  assert.equal(chinese.lang, 'zh-CN');
  assert.match(english.text, /Definition\s+2\.1/);
  assert.match(chinese.text, /定义\s*2\.1/);
  if (stacked) {
    const [first, second] = [english, chinese].sort((a, b) => a.y - b.y);
    assert.ok(second.y >= first.y + first.height - 1, 'Mobile paragraphs should stack vertically');
    assert.ok(Math.abs(first.x - second.x) < 2, 'Stacked paragraphs should start at the same horizontal position');
  } else {
    const [first, second] = [english, chinese].sort((a, b) => a.x - b.x);
    assert.ok(second.x >= first.x + first.width - 1, 'Desktop paragraphs should sit side by side');
    assert.ok(Math.abs(first.y - second.y) < 2, 'Paired paragraphs should start on the same row');
  }
  assert.ok(results.firstDefinitionShortInlines > 10);
  assert.equal(results.firstDefinitionShortWithScrollers, 0, 'Normal inline formulas must remain on the text baseline without scroll boxes');
  assert.equal(results.errors.length, 0);
  return page;
}

async function main() {
  const filename = path.resolve(process.argv[2]);
  const contents = await fs.readFile(filename);
  const server = http.createServer((_, response) => {
    response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    response.end(contents);
  });
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
  });
  try {
    const offline = await browser.newContext({ offline: true, viewport: { width: 1280, height: 900 } });
    const desktop = await inspect(offline, pathToFileURL(filename).href, false);
    if (process.argv.includes('--screenshots')) {
      const definition = desktop.locator('#beginning--isomorphism .defn').first();
      await definition.evaluate(node => node.scrollIntoView({ block: 'start' }));
      await desktop.screenshot({ path: path.join(__dirname, 'desktop-check.png') });
    }
    await desktop.locator('.wordmark').click();
    await desktop.waitForFunction(() => location.hash === '#top' && !document.getElementById('stage').children.length);
    await desktop.locator('.cover-actions .primary').click();
    await desktop.waitForFunction(() => location.hash.startsWith('#beginning--examples'));
    const figureRef = '#beginning--examples--fig:switzerland-map';
    await desktop.locator(`a.booklink[href="${figureRef}"]`).first().click();
    await desktop.waitForFunction(hash => location.hash === hash, figureRef);
    const question = desktop.locator('article.book-page details.qa').first();
    await question.locator('summary').click();
    assert.equal(await question.getAttribute('open'), '');
    // A link into another chapter mounts that chapter in place of this one.
    await desktop.locator('.chapter-end a', { hasText: '→' }).click();
    await desktop.waitForFunction(() => document.querySelector('#stage > #beginning--isomorphism'));
    assert.equal(await desktop.locator('#stage > *').count(), 1);
    await desktop.goBack();
    await desktop.waitForFunction(() => document.querySelector('#stage > #beginning--examples'));
    const deepLink = '#connectivity--flows--counting-iterations';
    if (await desktop.evaluate(id => !!document.querySelector('template[data-page="connectivity--flows"]')
      ?.content.getElementById(id), deepLink.slice(1))) {
      await desktop.goto(pathToFileURL(filename).href + deepLink, { timeout: navigationTimeout });
      await desktop.evaluate(() => reader.ready);
      assert.equal(await desktop.locator('#nav-connectivity--flows').getAttribute('aria-current'), 'location');
      const heading = await desktop.locator(deepLink).boundingBox();
      assert.ok(heading.y >= 0 && heading.y < 300, 'Deep-linked heading should be near the top of the viewport');
    }
    await offline.close();

    if (process.argv.includes('--proof')) return;
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const mobile = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await inspect(mobile, `http://127.0.0.1:${server.address().port}/books/graph-theory/`, true);
    if (process.argv.includes('--screenshots')) {
      await page.locator('#beginning--isomorphism .defn').first().evaluate(node => node.scrollIntoView({ block: 'start' }));
      await page.screenshot({ path: path.join(__dirname, 'mobile-check.png') });
    }
    await page.locator('.nav-shell > summary').click();
    await page.locator('#nav-beginning--examples').click();
    await page.waitForFunction(() => location.hash === '#beginning--examples');
    assert.equal(await page.locator('.nav-shell').getAttribute('open'), null);
    assert.equal(await page.locator('#nav-beginning--examples').getAttribute('aria-current'), 'location');
    await page.setViewportSize({ width: 320, height: 844 });
    await page.evaluate(() => { location.hash = '#beginning--isomorphism'; });
    await page.evaluate(() => reader.ready);
    await page.waitForFunction(() => document.documentElement.scrollWidth <= innerWidth);
    assert.ok(await page.locator('.math.inline.math-scroll').count(), 'Wide inline equations should scroll locally at a narrow viewport');
    console.log('Offline desktop and static-host mobile navigation passed.');
  } finally {
    server.close();
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
