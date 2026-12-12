// 渲染：Markdown → 选定的风格 + 配色 → 公众号可直接粘贴的 HTML（全内联样式）。
import { esc, leaf, parseInline, plainText, renderInline } from './inline.js';
import { parseMarkdown } from './markdown.js';
import { getPalette } from './palettes.js';
import { getStyle } from './themes.js';

const CN = { 一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 };
const cnToNum = (s) => (s.length === 1 ? CN[s] : s[0] === '十' ? 10 + (CN[s[1]] || 0) : s[1] === '十' ? CN[s[0]] * 10 + (CN[s[2]] || 0) : null);

/** 标题开头自带的编号（“01 选题”“1. 选题”“一、选题”）拆出来；没有就返回 null。 */
export function splitHeadingNumber(text) {
  let m = text.match(/^(\d{1,2})[.、:：)]\s*(.+)$/) || text.match(/^(0\d)\s+(.+)$/);
  if (m) return { n: parseInt(m[1], 10), title: m[2] };
  m = text.match(/^([一二三四五六七八九十]{1,3})[、.．:：]\s*(.+)$/);
  if (m && cnToNum(m[1])) return { n: cnToNum(m[1]), title: m[2] };
  return null;
}

/** 图片说明：alt 是文件名、“image”或飞书的图片 token 时不当图注。 */
export function captionOf(alt, title) {
  const t = (title || alt || '').trim();
  if (!t || /\.(png|jpe?g|gif|webp|svg|bmp)$/i.test(t) || /^(image|img|图片|截图)\s*\d*$/i.test(t) || /^[\w-]{16,}$/.test(t)) return '';
  return t;
}

function resolveImage(src, images, stats) {
  if (/^https?:/i.test(src)) { stats.remoteImages++; return src; }
  if (/^data:/i.test(src)) return src;
  let key = src;
  try { key = decodeURIComponent(src); } catch { /* 保持原样 */ }
  const base = key.split(/[\\/]/).pop();
  const hit = images[src] || images[key] || images[base];
  if (hit) return hit;
  stats.missingImages.push(key);
  return src;
}

function hookHtml(line, p) {
  return line.split(/(\[\[.+?\]\]|\{\{.+?\}\})/).filter(Boolean).map((s) => {
    if (s.startsWith('[[')) return `<span style="color:#576B95;font-weight:bold;">${leaf(s.slice(2, -2))}</span>`;
    if (s.startsWith('{{')) return `<span style="color:${p.accent};font-weight:bold;">${leaf(s.slice(2, -2))}</span>`;
    return leaf(s);
  }).join('');
}

const plainImage = (src, margin) => `<section style="margin:${margin};line-height:0;"><span leaf=""><img src="${esc(src)}" style="width:100%;height:auto;display:block;"></span></section>`;

/**
 * 把 Markdown（或 parseMarkdown 的结果）排成公众号 HTML。
 * opts.style 风格 id，opts.palette 配色 id，opts.images 本地图片 {文件名: dataURL}，
 * opts.hook 头图上方的引导语（[[蓝字]]、{{红字}}），opts.head / opts.tail 头图、尾图地址。
 * 返回 { html, title, stats }，stats 给检查报告用。
 */
export function renderArticle(input, opts = {}) {
  const doc = typeof input === 'string' ? parseMarkdown(input) : input;
  const style = getStyle(opts.style);
  const p = getPalette(opts.palette);
  const images = opts.images || {};
  const stats = { links: 0, punct: 0, lists: 0, renumbered: 0, images: 0, remoteImages: 0, missingImages: [], chars: 0 };
  const fmt = {
    ...style.inline(p),
    img: (src) => `<span leaf=""><img src="${esc(resolveImage(src, images, stats))}" style="max-width:100%;height:auto;vertical-align:middle;"></span>`,
  };
  const inl = (text) => {
    const ctx = { q: 0, fixes: 0, links: 0 };
    const nodes = parseInline(text);
    const html = renderInline(nodes, fmt, ctx);
    stats.punct += ctx.fixes;
    stats.links += ctx.links;
    stats.chars += plainText(nodes).replace(/\s/g, '').length;
    return html;
  };
  let sec = 0;

  const renderBlocks = (blocks, inQuote) => blocks.map((b, k) => {
    const last = k === blocks.length - 1;
    switch (b.type) {
      case 'heading': {
        if (b.level !== 2) return b.level === 3 ? style.h3(p, inl(b.text)) : style.h4(p, inl(b.text));
        const sp = splitHeadingNumber(b.text);
        sec = sp ? sp.n : sec + 1;
        return style.h2(p, String(sec).padStart(2, '0'), inl(sp ? sp.title : b.text), b === doc.blocks[0]);
      }
      case 'paragraph': {
        const sm = !inQuote && b.text.trim().match(/^==([^=][\s\S]*?)==$/);
        if (sm && !sm[1].includes('==')) return style.statement(p, inl(sm[1]));
        return inQuote ? style.qpara(p, inl(b.text), last) : style.para(p, inl(b.text));
      }
      case 'list': {
        if (b.ordered) stats.lists++;
        if (b.renumbered) stats.renumbered++;
        const items = [];
        for (const it of b.items) {
          items.push({ level: 0, ordered: b.ordered, num: it.num, html: inl(it.text) });
          for (const c of it.children) items.push({ level: 1, ordered: c.ordered, num: c.num, html: inl(c.text) });
        }
        return style.list(p, items);
      }
      case 'quote': return style.quote(p, [renderBlocks(b.blocks, true)]);
      case 'callout': return style.callout(p, b.label, b.title, [renderBlocks(b.blocks, true)]);
      case 'code': return style.code(p, b.lang, b.text.split('\n').map((l) => l.replace(/^ +/, (s) => '\u00a0'.repeat(s.length))));
      case 'table': return style.table(p, b.head.map(inl), b.rows.map((r) => r.map(inl)), b.align);
      case 'image': {
        stats.images++;
        const cap = captionOf(b.alt, b.title);
        return style.image(p, resolveImage(b.src, images, stats), cap ? inl(cap) : '');
      }
      case 'images':
        stats.images += b.items.length;
        return style.images(p, b.items.map((im) => resolveImage(im.src, images, stats)));
      case 'hr': return style.hr(p);
      case 'placeholder': return style.placeholder(p, b.text);
      default: return '';
    }
  }).join('');

  const parts = [];
  const hook = (opts.hook || []).filter((s) => s && s.trim());
  if (hook.length) parts.push(hook.map((line, k) => style.hook(p, hookHtml(line, p), k === hook.length - 1)).join(''));
  if (opts.head) parts.push(plainImage(resolveImage(opts.head, images, stats), '0 0 24px'));
  parts.push(renderBlocks(doc.blocks, false));
  if (opts.tail) parts.push(plainImage(resolveImage(opts.tail, images, stats), '32px 0 0'));
  return { html: style.root(p, parts.join('')), title: doc.title, stats };
}
