// 把 src/ 和 web/ 打成一个自带一切的 HTML：网页版（dist/index.html）和命令行生成的预览页都用它。
// 不依赖任何 npm 包：按固定顺序拼接模块，去掉 import / export，包进一个函数作用域。
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const ORDER = ['src/inline.js', 'src/palettes.js', 'src/styles.js', 'src/themes.js', 'src/markdown.js', 'src/render.js', 'src/check.js', 'web/app.js'];
export const MIME = { '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp' };

// 内联进 <script> 时，字符串里的 </script> 和 <!-- 会提前截断脚本，先转义
const safe = (s) => s.replace(/<\/(script)/gi, '<\\/$1').replace(/<!--/g, '<\\!--');
const stripModule = (code) => code
  .replace(/^import[^;]+;[ \t]*$/gm, '')
  .replace(/^export\s+(?=(async\s+)?(function|const|let|class)\b)/gm, '');

function sampleImages() {
  const dir = join(ROOT, 'web/sample');
  const out = {};
  for (const f of readdirSync(dir)) {
    const mime = MIME[extname(f).toLowerCase()];
    if (mime) out[f] = `data:${mime};base64,${readFileSync(join(dir, f)).toString('base64')}`;
  }
  return out;
}

/**
 * 拼出单文件网页。
 * initial 不为空时是“预览页”：带上文章 Markdown、图片和选好的风格，不带示例。
 */
export function buildApp({ initial = null } = {}) {
  const tpl = readFileSync(join(ROOT, 'web/template.html'), 'utf8');
  const css = readFileSync(join(ROOT, 'web/app.css'), 'utf8');
  const demo = !initial;
  const head = `const SAMPLE_MD = ${JSON.stringify(demo ? readFileSync(join(ROOT, 'web/sample/示例文章.md'), 'utf8') : '')};\nconst SAMPLE_IMAGES = ${JSON.stringify(demo ? sampleImages() : {})};`;
  const body = ORDER.map((f) => `// ---- ${f}\n${stripModule(readFileSync(join(ROOT, f), 'utf8'))}`).join('\n');
  const js = `(function () {\n'use strict';\n${head}\n${body}\n})();`;
  const init = initial ? `<script>window.__INITIAL__ = ${safe(JSON.stringify(initial))};</script>` : '';
  return tpl
    .replace('/*__CSS__*/', () => css)
    .replace('<!--__INITIAL__-->', () => init)
    .replace('/*__APP__*/', () => safe(js));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  mkdirSync(join(ROOT, 'dist'), { recursive: true });
  const html = buildApp();
  writeFileSync(join(ROOT, 'dist/index.html'), html);
  console.log(`dist/index.html  ${Math.round(html.length / 1024)} KB`);
}
