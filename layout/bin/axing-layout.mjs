#!/usr/bin/env node
// 命令行：把 .md 排成公众号 HTML。给 Skill / Agent 用：一条命令出结果，模型不用自己写 HTML。
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkArticle } from '../src/check.js';
import { PALETTES, getPalette } from '../src/palettes.js';
import { renderArticle } from '../src/render.js';
import { STYLES, getStyle } from '../src/themes.js';
import { MIME, buildApp } from '../tools/bundle.mjs';

const HELP = `用法：axing-layout <文章.md> [选项]

  -o, --out <文件>     正文 HTML 输出路径（默认和 .md 同目录：<文件名>_排版.html）
  -s, --style <id>     风格：${STYLES.map((s) => `${s.id}(${s.name})`).join(' ')}
  -p, --palette <id>   配色：${PALETTES.map((p) => `${p.id}(${p.name})`).join(' ')}
      --preview        同时生成预览页：浏览器打开能切换风格配色、一键复制
      --hook <文字>    头图上方的引导语，可写多次；[[蓝字]]、{{红字}}
      --head <图片>    头图（本地路径或网址）
      --tail <图片>    尾图
      --check          只检查不写文件，有问题时退出码 1
      --list           列出全部风格和配色
`;

function parseArgs(argv) {
  const a = { hook: [], style: 'airy', palette: 'axing' };
  const alias = { '-o': 'out', '-s': 'style', '-p': 'palette' };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const key = alias[k] || (k.startsWith('--') ? k.slice(2) : null);
    if (!key) { a.input = k; continue; }
    if (['preview', 'check', 'list', 'help'].includes(key)) { a[key] = true; continue; }
    const v = argv[++i];
    if (v === undefined) throw new Error(`${k} 后面要跟一个值`);
    if (key === 'hook') a.hook.push(v); else a[key] = v;
  }
  return a;
}

const expand = (p) => (p.startsWith('~/') ? join(homedir(), p.slice(2)) : p);

/** 本地图片转 data URL：宽度超过 1080 的压到 1080（macOS 用自带的 sips），GIF 原样保留。 */
export function toDataURL(file) {
  const ext = extname(file).toLowerCase();
  const raw = () => `data:${MIME[ext] || 'application/octet-stream'};base64,${readFileSync(file).toString('base64')}`;
  if (ext === '.gif' || process.platform !== 'darwin') return raw();
  try {
    const info = execFileSync('sips', ['-g', 'pixelWidth', '-g', 'hasAlpha', file], { encoding: 'utf8' });
    const width = Number((info.match(/pixelWidth:\s*(\d+)/) || [])[1]);
    const alpha = /hasAlpha:\s*yes/.test(info);
    if (!width || (width <= 1080 && statSync(file).size < 1.5e6 && ext !== '.png')) return raw();
    const keepPng = ext === '.png' && alpha && statSync(file).size < 60000;
    const tmp = mkdtempSync(join(tmpdir(), 'axl-'));
    const out = join(tmp, keepPng ? 'x.png' : 'x.jpg');
    const fmt = keepPng ? [] : ['-s', 'format', 'jpeg', '-s', 'formatOptions', '86'];
    execFileSync('sips', [...fmt, '--resampleWidth', String(Math.min(1080, width)), file, '--out', out], { stdio: 'ignore' });
    const data = readFileSync(out).toString('base64');
    rmSync(tmp, { recursive: true, force: true });
    return `data:${keepPng ? 'image/png' : 'image/jpeg'};base64,${data}`;
  } catch {
    return raw();
  }
}

/** 找出文章里引用的本地图片（含头图尾图），按原写法做 key 嵌进去。 */
export function collectImages(md, baseDir, extra = []) {
  const srcs = [...md.matchAll(/!\[[^\]]*\]\(\s*<?([^)\s>]+)/g), ...md.matchAll(/<img\s[^>]*?src=["']([^"']+)["']/gi)].map((m) => m[1]);
  const images = {};
  const missing = [];
  for (const src of [...new Set([...srcs, ...extra])]) {
    if (!src || /^(https?:|data:)/i.test(src)) continue;
    let p = src;
    try { p = decodeURIComponent(src); } catch { /* 保持原样 */ }
    const file = resolve(baseDir, expand(p));
    if (existsSync(file)) images[src] = toDataURL(file);
    else missing.push(src);
  }
  return { images, missing };
}

function main() {
  const a = parseArgs(process.argv.slice(2));
  if (a.list) {
    console.log('风格：'); for (const s of STYLES) console.log(`  ${s.id.padEnd(12)}${s.name}  ${s.desc}`);
    console.log('配色：'); for (const p of PALETTES) console.log(`  ${p.id.padEnd(12)}${p.name}  ${p.desc}`);
    return 0;
  }
  if (a.help || !a.input) { console.log(HELP); return a.help ? 0 : 1; }
  const input = resolve(expand(a.input));
  const md = readFileSync(input, 'utf8');
  const extra = [a.head, a.tail].filter(Boolean).map(expand);
  const { images } = collectImages(md, dirname(input), extra);
  const opts = { style: a.style, palette: a.palette, images, hook: a.hook, head: a.head && expand(a.head), tail: a.tail && expand(a.tail) };
  const { html, title, stats } = renderArticle(md, opts);
  const rep = checkArticle(html, stats);
  const mark = { ok: '✓', warn: '!', error: '✕' };
  console.log(`${title || basename(input)}  ·  ${getStyle(a.style).name} + ${getPalette(a.palette).name}`);
  for (const it of rep.items) console.log(`  ${mark[it.level]} ${it.text}`);
  if (a.check) return rep.ok ? 0 : 1;

  const out = resolve(expand(a.out || join(dirname(input), `${basename(input, extname(input))}_排版.html`)));
  writeFileSync(out, `${html}\n`);
  console.log(`正文 HTML：${out}`);
  if (a.preview) {
    const pv = out.replace(/\.html?$/i, '') + '_换风格_预览.html';
    const initial = { md, style: a.style, palette: a.palette, images, opts: { hook: a.hook, head: opts.head, tail: opts.tail } };
    writeFileSync(pv, buildApp({ initial }));
    console.log(`预览页：${pv}`);
  }
  return rep.ok ? 0 : 1;
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
  try { process.exitCode = main(); } catch (e) { console.error(`✕ ${e.message}`); process.exitCode = 1; }
}
