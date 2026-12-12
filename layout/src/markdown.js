// 块级 Markdown 解析：标题、段落、列表、引用、提示框、代码、表格、图片、分隔线、待补素材。
// 专门照顾飞书导出的写法：列表被图片或段落隔开时，编号沿用原文，不从 1 重来。

const LIST_RE = /^(\s*)([-*+]|\d{1,4}[.)、])\s+(.*)$/;
const IMG_RE = /!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)/g;
const HTML_IMG_RE = /<img\s[^>]*?src=["']([^"']+)["'][^>]*>/gi;
const ALERTS = { NOTE: '说明', TIP: '小技巧', IMPORTANT: '重点', WARNING: '注意', CAUTION: '警告' };

const indentOf = (s) => s.match(/^\s*/)[0].length;
const isFence = (s) => /^\s{0,3}(`{3,}|~{3,})/.test(s);
const isHeading = (s) => /^\s{0,3}#{1,6}\s/.test(s);
const isHr = (s) => /^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(s);
const isQuote = (s) => /^\s{0,3}>/.test(s);
const isPlaceholder = (s) => /^\s*\[\[[^\]]+\]\]\s*$/.test(s);
const isTableDelim = (s) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(s || '');
const isTableStart = (s, next) => s.includes('|') && isTableDelim(next);
const startsBlock = (s, next) =>
  isFence(s) || isHeading(s) || isHr(s) || isQuote(s) || LIST_RE.test(s) || isPlaceholder(s) || isTableStart(s, next);

function splitRow(s) {
  let t = s.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|') && !t.endsWith('\\|')) t = t.slice(0, -1);
  return t.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));
}

/** 段落里只有图片时拆成图片块：1 张单独放，2~3 张并排。 */
function paragraphOrImages(text) {
  const imgs = [];
  const rest = text
    .replace(IMG_RE, (_, alt, src, title) => { imgs.push({ src, alt, title: title || '' }); return ''; })
    .replace(HTML_IMG_RE, (_, src) => { imgs.push({ src, alt: '', title: '' }); return ''; });
  if (!imgs.length || rest.replace(/<br\s*\/?>/gi, '').trim()) return [{ type: 'paragraph', text }];
  if (imgs.length >= 2 && imgs.length <= 3) return [{ type: 'images', items: imgs }];
  return imgs.map((im) => ({ type: 'image', ...im }));
}

/** 同一个列表里编号全一样（比如全是 1.），按顺序重排；否则沿用原文。 */
function fixNumbers(arr) {
  const nums = arr.filter((x) => x.num != null).map((x) => x.num);
  if (nums.length < 2 || nums.some((n) => n !== nums[0])) return false;
  let n = nums[0];
  for (const x of arr) if (x.num != null) x.num = n++;
  return true;
}

function parseList(lines, i) {
  const first = lines[i].match(LIST_RE);
  const base = first[1].length;
  const ordered = /\d/.test(first[2]);
  const items = [];
  let cur = null;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      let j = i + 1;
      while (j < lines.length && !lines[j].trim()) j++;
      const m = j < lines.length ? lines[j].match(LIST_RE) : null;
      if (m && (m[1].length > base + 1 || /\d/.test(m[2]) === ordered)) { i = j; continue; }
      if (!m && cur && j < lines.length && indentOf(lines[j]) > base + 1) { cur.text += '  '; i = j; continue; }
      break;
    }
    const m = line.match(LIST_RE);
    if (m) {
      const isOrd = /\d/.test(m[2]);
      const num = isOrd ? parseInt(m[2], 10) : null;
      if (m[1].length <= base + 1) {
        if (isOrd !== ordered) break;
        cur = { num, text: m[3], children: [] };
        items.push(cur);
      } else if (cur) {
        cur.children.push({ ordered: isOrd, num, text: m[3] });
      } else break;
      i++; continue;
    }
    if (cur && (indentOf(line) > base + 1 || !startsBlock(line, lines[i + 1]))) {
      const kids = cur.children;
      const target = kids.length && indentOf(line) > base + 3 ? kids[kids.length - 1] : cur;
      target.text += '\n' + line.trim();
      i++; continue;
    }
    break;
  }
  const renumbered = ordered && fixNumbers(items);
  for (const it of items) if (it.children.length) fixNumbers(it.children);
  return [{ type: 'list', ordered, items, renumbered }, i];
}

function parseQuote(buf) {
  const m = buf[0] && buf[0].match(/^\s*\[!([^\]]+)\]\s*(.*)$/);
  if (m) {
    const key = m[1].trim();
    return { type: 'callout', label: ALERTS[key.toUpperCase()] || key, title: m[2].trim(), blocks: parseBlocks(buf.slice(1)) };
  }
  return { type: 'quote', blocks: parseBlocks(buf) };
}

/** 把若干行解析成块列表（引用里的内容会递归调用它）。 */
export function parseBlocks(lines) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if (/^\s*<!--/.test(line)) { while (i < lines.length && !lines[i].includes('-->')) i++; i++; continue; }
    if ((m = line.match(/^\s{0,3}(`{3,}|~{3,})\s*(.*)$/))) {
      const fence = m[1];
      const buf = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence)) buf.push(lines[i++]);
      i++;
      out.push({ type: 'code', lang: m[2].replace(/[`~]/g, '').trim(), text: buf.join('\n') });
      continue;
    }
    if ((m = line.match(/^\s{0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/))) { out.push({ type: 'heading', level: m[1].length, text: m[2] }); i++; continue; }
    if (isHr(line)) { out.push({ type: 'hr' }); i++; continue; }
    if (isPlaceholder(line)) {
      const text = line.trim().slice(2, -2).replace(/^\s*(待补素材|待补|TODO)\s*[:：]?\s*/i, '');
      out.push({ type: 'placeholder', text }); i++; continue;
    }
    if (isTableStart(line, lines[i + 1])) {
      const head = splitRow(line);
      const align = splitRow(lines[i + 1]).map((c) => (c.startsWith(':') && c.endsWith(':') ? 'center' : c.endsWith(':') ? 'right' : 'left'));
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) rows.push(splitRow(lines[i++]));
      out.push({ type: 'table', head, align, rows });
      continue;
    }
    if (isQuote(line)) {
      const buf = [];
      while (i < lines.length && isQuote(lines[i])) buf.push(lines[i++].replace(/^\s{0,3}>\s?/, ''));
      out.push(parseQuote(buf));
      continue;
    }
    if (LIST_RE.test(line)) { const [blk, next] = parseList(lines, i); out.push(blk); i = next; continue; }
    const buf = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !startsBlock(lines[i], lines[i + 1])) buf.push(lines[i++]);
    out.push(...paragraphOrImages(buf.join('\n')));
  }
  return out;
}

/**
 * 解析整篇 Markdown。第一个一级标题当文章标题（公众号标题另填，不进正文），
 * 后面的一级标题按二级处理。开头的 YAML front matter 会跳过。
 */
export function parseMarkdown(md) {
  let lines = String(md || '').replace(/\r\n?/g, '\n').replace(/\t/g, '    ').split('\n');
  if (lines[0] && lines[0].trim() === '---') {
    const end = lines.findIndex((l, k) => k > 0 && l.trim() === '---');
    if (end > 0 && lines.slice(1, end).every((l) => !l.trim() || /^[\w-]+\s*:/.test(l))) lines = lines.slice(end + 1);
  }
  const blocks = parseBlocks(lines);
  let title = '';
  if (blocks[0] && blocks[0].type === 'heading' && blocks[0].level === 1) title = blocks.shift().text;
  for (const b of blocks) if (b.type === 'heading' && b.level === 1) b.level = 2;
  return { title, blocks };
}
