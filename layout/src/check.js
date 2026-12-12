// 粘贴前检查：公众号会过滤的写法、手机上看不清的小字、文字有没有包好、列表编号、外链和图片。

const RULES = [
  [/<style[\s>]/i, '<style> 标签'], [/<script[\s>]/i, '<script> 标签'], [/<\/?div[\s>]/i, '<div>'],
  [/<link[\s>]/i, '外部 <link>'], [/\sclass\s*=/i, 'class 属性'], [/\sid\s*=/i, 'id 属性'],
  [/position\s*:\s*(fixed|absolute|sticky)/i, 'position 定位'], [/float\s*:/i, 'float 浮动'],
  [/@media|@keyframes|@import/i, '@media / @keyframes'], [/display\s*:\s*grid/i, 'display:grid'],
  [/var\s*\(\s*--/i, 'CSS 变量'],
];
const HAN = /[㐀-鿿]/;

/**
 * 检查排好的 HTML 能不能直接粘进公众号。
 * stats 是 renderArticle 返回的统计。返回 { ok, items: [{ level: ok|warn|error, text }], minFont, kb }。
 */
export function checkArticle(html, stats = {}) {
  const items = [];
  const add = (level, text) => items.push({ level, text });
  const body = html.replace(/src="data:[^"]*"/g, 'src=""'); // 图片数据不参与检查

  const bad = RULES.filter(([re]) => re.test(body)).map(([, name]) => name);
  if (bad.length) add('error', `有公众号会过滤的写法：${bad.join('、')}`);
  else add('ok', '没有 style 标签、class、id、div 这些会被公众号删掉的写法');

  const sizes = [...body.matchAll(/font-size:\s*(\d+(?:\.\d+)?)px/g)].map((m) => +m[1]).filter((n) => n > 0);
  const minFont = sizes.length ? Math.min(...sizes) : 0;
  if (minFont && minFont < 12) add('warn', `最小字号 ${minFont}px，手机上会看不清`);
  else add('ok', `最小字号 ${minFont}px，手机上看得清`);

  const outside = body.replace(/<span leaf="">[\s\S]*?<\/span>/g, '').replace(/<[^>]+>/g, '');
  if (HAN.test(outside)) add('warn', `有文字没包进公众号的文字节点：“${outside.match(/[㐀-鿿][^<]{0,10}/)[0]}”`);
  else add('ok', `文字都包进了公众号的文字节点（${(body.match(/<span leaf="">/g) || []).length} 处）`);

  if (stats.lists) {
    const extra = stats.renumbered ? `；有 ${stats.renumbered} 个列表原文编号全一样，已按顺序重排` : '';
    add('ok', `${stats.lists} 个编号列表，编号沿用原文${extra}`);
  }
  if (stats.links) add('warn', `${stats.links} 个链接：公众号正文不能放外链，已改成普通文字`);
  if (stats.punct) add('ok', `自动改了 ${stats.punct} 处中文标点（半角改全角、直引号改弯引号）`);
  const missing = stats.missingImages || [];
  if (missing.length) {
    const names = missing.slice(0, 3).join('、') + (missing.length > 3 ? ' 等' : '');
    add('warn', `${missing.length} 张图片没找到：${names}（网页版把图片和 .md 一起拖进来；命令行按 .md 所在目录找）`);
  }
  if (stats.remoteImages) add('warn', `${stats.remoteImages} 张网络图片：粘贴后公众号会尝试转存，个别图床会失败，发之前看一眼`);

  const kb = Math.round(new TextEncoder().encode(html).length / 1024);
  add('ok', `${stats.chars || 0} 字，${stats.images || 0} 张图，HTML 约 ${kb} KB`);
  return { ok: !items.some((i) => i.level === 'error'), items, minFont, kb };
}
