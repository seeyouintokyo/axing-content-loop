import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const CLI = fileURLToPath(new URL('../bin/axing-layout.mjs', import.meta.url));
const IMG = fileURLToPath(new URL('../web/sample/示例配图.jpg', import.meta.url));
const run = (args) => execFileSync('node', [CLI, ...args], { encoding: 'utf8' });

test('命令行：本地图片嵌进正文，生成能切换风格的预览页', () => {
  const dir = mkdtempSync(join(tmpdir(), 'axl-test-'));
  copyFileSync(IMG, join(dir, '图 1.jpg'));
  writeFileSync(join(dir, '文章.md'), '# 标题\n\n## 开始\n\n![配图](图%201.jpg)\n\n1. 甲\n1. 乙\n');
  const out = run([join(dir, '文章.md'), '--preview', '-p', 'frank']);
  assert.match(out, /大气 \+ 白底红/);
  assert.match(out, /原文编号全一样，已按顺序重排/);
  const html = readFileSync(join(dir, '文章_排版.html'), 'utf8');
  assert.match(html, /src="data:image\/jpeg;base64,/);
  assert.ok(!html.includes('图%201.jpg'));
  const pv = readFileSync(join(dir, '文章_排版_换风格_预览.html'), 'utf8');
  assert.match(pv, /window\.__INITIAL__ = /);
  assert.equal((pv.match(/<\/script>/g) || []).length, 2, '预览页里只能有两个 </script>');
});

test('命令行：宽图压到 1080，--check 有问题时退出码 1', { skip: process.platform !== 'darwin' }, () => {
  const dir = mkdtempSync(join(tmpdir(), 'axl-test-'));
  execFileSync('sips', ['--resampleWidth', '2160', IMG, '--out', join(dir, 'big.jpg')], { stdio: 'ignore' });
  writeFileSync(join(dir, 'a.md'), '![](big.jpg)\n');
  run([join(dir, 'a.md'), '-o', join(dir, 'a.html')]);
  const b64 = readFileSync(join(dir, 'a.html'), 'utf8').match(/base64,([^"]+)/)[1];
  writeFileSync(join(dir, 'back.jpg'), Buffer.from(b64, 'base64'));
  const info = execFileSync('sips', ['-g', 'pixelWidth', join(dir, 'back.jpg')], { encoding: 'utf8' });
  assert.match(info, /pixelWidth: 1080/);
  assert.throws(() => execFileSync('node', [CLI, '--check', join(dir, 'missing.md')], { stdio: 'ignore' }));
});
