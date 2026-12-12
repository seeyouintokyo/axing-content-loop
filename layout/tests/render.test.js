import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { checkArticle } from '../src/check.js';
import { PALETTES, getPalette } from '../src/palettes.js';
import { renderArticle, splitHeadingNumber } from '../src/render.js';
import { STYLES, getStyle } from '../src/themes.js';

const SAMPLE = readFileSync(new URL('../web/sample/示例文章.md', import.meta.url), 'utf8');
const IMAGES = { '示例配图.jpg': 'data:image/jpeg;base64,AAAA' };

test('5 套风格 × 6 套配色：每一种都能直接粘进公众号', () => {
  assert.equal(STYLES.length * PALETTES.length, 30);
  for (const s of STYLES) {
    for (const p of PALETTES) {
      const { html, stats } = renderArticle(SAMPLE, { style: s.id, palette: p.id, images: IMAGES });
      const rep = checkArticle(html, stats);
      const bad = rep.items.filter((i) => i.level === 'error' || i.text.includes('没包进'));
      assert.deepEqual(bad, [], `${s.name} + ${p.name}`);
      assert.ok(rep.minFont >= 12, `${s.name} + ${p.name} 最小字号 ${rep.minFont}`);
    }
  }
});

test('默认是“大气 + 阿星”：白底留白，黄色底纹、红色点睛，正文用深灰不用纯黑', () => {
  assert.equal(getStyle().id, 'airy');
  assert.equal(getPalette().id, 'axing');
  const { html } = renderArticle(SAMPLE, { images: IMAGES });
  assert.ok(html.startsWith('<section style="margin:0;padding:0 8px;background:#ffffff;'));
  for (const c of ['#ff0808', '#fff6bb', '#ffef99', '#ffe680']) assert.ok(html.includes(c), c);
  assert.match(html, /<p style="margin:0 0 24px;font-size:15px;line-height:1\.9;letter-spacing:0\.6px;color:#333333;/);
});

test('标题编号：自带编号沿用，没有就接着数', () => {
  assert.deepEqual(splitHeadingNumber('01 选题'), { n: 1, title: '选题' });
  assert.deepEqual(splitHeadingNumber('三、怎么装'), { n: 3, title: '怎么装' });
  assert.equal(splitHeadingNumber('3 个技巧'), null);
  const { html } = renderArticle('## 03 开始\n\n## 接着写', {});
  assert.ok(html.indexOf('>03<') < html.indexOf('>04<'));
  assert.ok(!html.includes('>03 开始<'));
});

test('链接只留文字；整段高亮变成色块；代码缩进保留', () => {
  const { html, stats } = renderArticle('看 [官网](https://a.com)\n\n==这句最重要==\n\n```\na\n    b\n```', {});
  assert.equal(stats.links, 1);
  assert.ok(!html.includes('href') && !html.includes('a.com'));
  assert.match(html, /background:#111111;border-radius:12px;"><p[^>]*><span leaf="">这句最重要/);
  assert.ok(html.includes('<span leaf="">    b</span>'));
});

test('图片：按文件名找本地图片，找不到的报出来；引导语蓝字红字', () => {
  const md = '![截图](img/a%20b.png)\n\n![](missing.png)';
  const { html, stats } = renderArticle(md, { images: { 'a b.png': 'data:image/png;base64,QQ==' }, hook: ['点击[[蓝字]]关注', '回复{{wb}}领取'] });
  assert.ok(html.includes('src="data:image/png;base64,QQ=="'));
  assert.deepEqual(stats.missingImages, ['missing.png']);
  assert.ok(html.includes('color:#576B95;font-weight:bold;"><span leaf="">蓝字'));
  assert.ok(html.indexOf('蓝字') < html.indexOf('data:image/png'));
});

test('检查：能抓出 class、id、div 和小字', () => {
  const rep = checkArticle('<div class="a" id="b" style="font-size:9px"><span leaf="">字</span></div>', {});
  assert.equal(rep.ok, false);
  assert.match(rep.items[0].text, /class 属性.*id 属性|<div>/);
  assert.equal(rep.minFont, 9);
});
