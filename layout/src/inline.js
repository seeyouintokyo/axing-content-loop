// 行内 Markdown：先解析成节点，再交给风格渲染成公众号能用的 HTML。
// 公众号编辑器认 <span leaf="">，所以每一段文字都包在它里面。

export const MONO = "Menlo,Consolas,Monaco,'Courier New',monospace";
const CJK = /[㐀-鿿豈-﫿　-〿＀-￯]/;
const FULL = { ',': '，', ';': '；', '!': '！', '?': '？', ':': '：' };

/** 转义 HTML 特殊字符。 */
export function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** 把一段纯文字包成公众号的文字节点。 */
export function leaf(text) {
  return `<span leaf="">${esc(text)}</span>`;
}

/**
 * 中文标点修正：直引号换成弯引号，挨着中文的半角 , ; ! ? : 换成全角（“Markdown,直接”也算）。
 * ctx.q 记住双引号开合状态，ctx.fixes 记改了几处。
 */
export function fixPunct(text, ctx = { q: 0, fixes: 0 }) {
  let out = '';
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const prev = i ? text[i - 1] : (ctx.last || '');
    if (ch === '"') {
      out += ctx.q ? '”' : '“';
      ctx.q ^= 1;
      ctx.fixes++;
    } else if (ch === "'") {
      out += /[A-Za-z0-9㐀-鿿]/.test(prev) ? '’' : '‘';
      ctx.fixes++;
    } else if (FULL[ch] && (CJK.test(prev) || (CJK.test(text[i + 1] || '') && /\S/.test(prev)))) {
      out += FULL[ch];
      ctx.fixes++;
    } else {
      out += ch;
    }
  }
  if (text) ctx.last = text[text.length - 1];
  return out;
}

const PAIRS = [
  ['**', 'strong'], ['__', 'strong'], ['~~', 'del'], ['==', 'mark'], ['++', 'u'],
];
const TAGS = { b: 'strong', strong: 'strong', i: 'em', em: 'em', u: 'u', mark: 'mark', s: 'del', del: 'del' };

/** 把一行 Markdown 解析成行内节点数组。 */
export function parseInline(src) {
  const nodes = [];
  let buf = '';
  const flush = () => { if (buf) { nodes.push({ t: 'text', v: buf }); buf = ''; } };
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    const rest = src.slice(i);
    if (ch === '\\' && i + 1 < src.length && /[\\`*_~=+[\]()#!|<>-]/.test(src[i + 1])) {
      buf += src[i + 1]; i += 2; continue;
    }
    if (ch === '\n') {
      const hard = /( {2,}|\\)$/.test(buf);
      if (hard) { buf = buf.replace(/( {2,}|\\)$/, ''); flush(); nodes.push({ t: 'br' }); }
      else if (!(CJK.test(buf.slice(-1)) && CJK.test(src[i + 1] || ''))) buf += ' ';
      i++; continue;
    }
    if (ch === '`') {
      const tick = rest.match(/^`+/)[0];
      const end = src.indexOf(tick, i + tick.length);
      if (end > 0) { flush(); nodes.push({ t: 'code', v: src.slice(i + tick.length, end).trim() }); i = end + tick.length; continue; }
    }
    let m = rest.match(/^<br\s*\/?>/i);
    if (m) { flush(); nodes.push({ t: 'br' }); i += m[0].length; continue; }
    m = rest.match(/^<(b|strong|i|em|u|mark|s|del)(\s[^>]*)?>([\s\S]*?)<\/\1>/i);
    if (m) { flush(); nodes.push({ t: TAGS[m[1].toLowerCase()], c: parseInline(m[3]) }); i += m[0].length; continue; }
    m = rest.match(/^<\/?[a-zA-Z][^>]*>/);
    if (m) { i += m[0].length; continue; } // 其他 HTML 标签：去掉标签，留文字
    m = rest.match(/^!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)/);
    if (m) { flush(); nodes.push({ t: 'img', alt: m[1], src: m[2] }); i += m[0].length; continue; }
    m = rest.match(/^\[([^\]]+)\]\(\s*<?([^)\s>]*)>?(?:\s+"[^"]*")?\s*\)/);
    if (m) { flush(); nodes.push({ t: 'link', href: m[2], c: parseInline(m[1]) }); i += m[0].length; continue; }
    const pair = PAIRS.find(([d]) => rest.startsWith(d));
    if (pair) {
      const [d, t] = pair;
      const end = src.indexOf(d, i + d.length);
      if (end > i + d.length && !/\s/.test(src[i + d.length])) {
        flush(); nodes.push({ t, c: parseInline(src.slice(i + d.length, end)) }); i = end + d.length; continue;
      }
    }
    if ((ch === '*' || ch === '_') && src[i + 1] && !/[\s*_]/.test(src[i + 1])) {
      const wordBefore = /[A-Za-z0-9]/.test(src[i - 1] || '');
      const end = src.indexOf(ch, i + 1);
      if (end > i + 1 && !/\s/.test(src[end - 1]) && !(ch === '_' && (wordBefore || /[A-Za-z0-9]/.test(src[end + 1] || '')))) {
        flush(); nodes.push({ t: 'em', c: parseInline(src.slice(i + 1, end)) }); i = end + 1; continue;
      }
    }
    buf += ch; i++;
  }
  flush();
  return nodes;
}

/** 取节点里的纯文字（用来判断“整段都是高亮”这类情况）。 */
export function plainText(nodes) {
  return nodes.map((n) => (n.t === 'text' || n.t === 'code' ? n.v : n.c ? plainText(n.c) : '')).join('');
}

/**
 * 按风格的行内格式把节点渲染成 HTML。
 * f 是风格给的格式函数：text/strong/em/del/mark/u/code/link/br/img。
 * ctx 记录这一块里的标点修正、链接数、引号状态。
 */
export function renderInline(nodes, f, ctx) {
  let html = '';
  for (const n of nodes) {
    if (n.t === 'text') html += leaf(fixPunct(n.v, ctx));
    else if (n.t === 'br') html += '<br>';
    else if (n.t === 'code') html += f.code(n.v);
    else if (n.t === 'img') html += f.img ? f.img(n.src, n.alt) : leaf(n.alt || '');
    else if (n.t === 'link') { ctx.links = (ctx.links || 0) + 1; html += f.link(renderInline(n.c, f, ctx), n.href); }
    else html += f[n.t](renderInline(n.c, f, ctx));
  }
  return html;
}
