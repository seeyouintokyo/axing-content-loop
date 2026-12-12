// 风格：只管长相（标题、重点、引用、代码、表格怎么画），颜色一律从配色 p 里取。
// 公众号会删掉 class、id、<style>，所以全部写成内联 style。
import { MONO, esc, leaf } from './inline.js';

export const FONT = "-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif";
export const SERIF = "'Songti SC','STSong','Noto Serif SC','Source Han Serif SC',serif";
export const NUM = "'DIN Alternate','Helvetica Neue',Arial,sans-serif";

/** 装饰短线：空 section 里放一个空文字节点，免得编辑器把它当空元素删掉。 */
export function bar(w, h, color, margin) {
  const width = typeof w === 'number' ? `${w}px` : w;
  return `<section style="width:${width};height:${h}px;margin:${margin};background:${color};border-radius:${h > 2 ? h / 2 : 0}px;overflow:hidden;font-size:0;line-height:0;"><span leaf=""><br></span></section>`;
}

/** 小圆点（列表符号、分隔线用）。 */
export function dot(color, extra = '', hollow = false) {
  const fill = hollow ? `border:1.5px solid ${color};width:4px;height:4px;` : `background:${color};width:6px;height:6px;`;
  return `<span style="display:inline-block;${fill}border-radius:50%;vertical-align:middle;font-size:0;line-height:0;overflow:hidden;${extra}">.</span>`;
}

const para = (p, h) => `<p style="margin:0 0 22px;font-size:15px;line-height:1.9;letter-spacing:0.5px;color:${p.text};text-align:justify;">${h}</p>`;

export const standard = {
  id: 'standard', name: '标准', desc: '大号红编号 + 黑标题 + 短红线',
  root: (p, inner) => `<section style="margin:0;padding:${p.bg === '#ffffff' ? '0 8px' : '28px 8px 32px'};background:${p.bg};font-family:${FONT};font-size:15px;line-height:1.9;letter-spacing:0.5px;color:${p.text};text-align:left;word-wrap:break-word;">${inner}</section>`,
  inline: (p) => ({
    strong: (h) => `<strong style="color:${p.accent};font-weight:700;">${h}</strong>`,
    em: (h) => `<em style="font-style:italic;">${h}</em>`,
    del: (h) => `<span style="text-decoration:line-through;">${h}</span>`,
    mark: (h) => `<span style="background:${p.accent};color:${p.onAccent};padding:1px 6px;margin:0 2px;border-radius:4px;font-weight:700;">${h}</span>`,
    u: (h) => `<span style="border-bottom:2px solid ${p.accent};padding-bottom:1px;font-weight:600;">${h}</span>`,
    code: (t) => `<span style="font-family:${MONO};font-size:14px;background:${p.chipBg};color:${p.chipText};padding:2px 6px;margin:0 2px;border-radius:4px;">${leaf(t)}</span>`,
    link: (h) => `<span style="color:${p.accent};border-bottom:1px solid ${p.accent};">${h}</span>`,
  }),
  h2: (p, num, title, first) => `<section style="margin:${first ? 6 : 52}px 0 22px;">${num ? `<p style="margin:0;font-size:44px;line-height:1;font-weight:800;letter-spacing:-1px;color:${p.accent};font-family:${NUM};">${leaf(num)}</p>` : ''}<p style="margin:${num ? 10 : 0}px 0 0;font-size:22px;line-height:1.4;font-weight:800;letter-spacing:0.5px;color:${p.title};text-align:left;">${title}</p>${bar(36, 4, p.accent, '14px 0 0')}</section>`,
  h3: (p, h) => `<p style="margin:34px 0 14px;padding-left:10px;border-left:4px solid ${p.accent};font-size:18px;line-height:1.5;font-weight:700;color:${p.title};text-align:left;">${h}</p>`,
  h4: (p, h) => `<p style="margin:24px 0 10px;font-size:16px;line-height:1.6;font-weight:700;color:${p.accent};text-align:left;">${h}</p>`,
  para,
  statement: (p, h) => `<section style="margin:4px 0 24px;padding:14px 18px;background:${p.accent};border-radius:8px;"><p style="margin:0;font-size:16px;line-height:1.8;font-weight:700;letter-spacing:0.5px;color:${p.onAccent};text-align:left;">${h}</p></section>`,
  list: (p, items) => `<section style="margin:0 0 22px;">${items.map((it, k) => {
    const w = it.ordered ? (String(it.num).length > 1 ? '2em' : '1.5em') : '1.2em';
    const mark = it.ordered
      ? `<span style="color:${p.accent};font-weight:700;font-family:${NUM};">${leaf(`${it.num}.`)}</span>`
      : dot(p.accent, '', it.level > 0);
    return `<section style="display:flex;align-items:flex-start;margin:0 0 ${k === items.length - 1 ? 0 : 8}px ${it.level ? '1.6em' : '0'};"><section style="flex:0 0 ${w};width:${w};font-size:15px;line-height:1.9;">${mark}</section><section style="flex:1;min-width:0;font-size:15px;line-height:1.9;letter-spacing:0.5px;color:${p.text};text-align:justify;">${it.html}</section></section>`;
  }).join('')}</section>`,
  qpara: (p, h, last) => `<p style="margin:0 0 ${last ? 0 : 10}px;font-size:15px;line-height:1.85;letter-spacing:0.5px;color:${p.text};text-align:justify;">${h}</p>`,
  quote: (p, parts) => `<section style="margin:0 0 22px;padding:12px 16px;background:${p.soft};border-left:4px solid ${p.accent};border-radius:0 8px 8px 0;">${parts.join('')}</section>`,
  callout: (p, label, title, parts) => `<section style="margin:0 0 22px;border:1.5px solid ${p.line};border-radius:10px;overflow:hidden;"><section style="padding:9px 14px;border-bottom:1.5px solid ${p.line};line-height:22px;"><span style="display:inline-block;padding:0 10px;background:${p.accent};color:${p.onAccent};border-radius:11px;font-size:12px;font-weight:700;letter-spacing:1px;line-height:22px;">${leaf(label)}</span>${title ? `<span style="margin-left:8px;font-size:13px;line-height:22px;color:${p.muted};">${leaf(title)}</span>` : ''}</section><section style="padding:12px 16px;background:${p.soft};">${parts.join('')}</section></section>`,
  code: (p, label, lines) => `<section style="margin:0 0 22px;background:${p.codeBg};border-radius:10px;overflow:hidden;">${label ? `<section style="padding:12px 16px 0;line-height:1;"><span style="font-family:${MONO};font-size:12px;font-weight:700;letter-spacing:1px;color:${p.codeLabel};">${leaf(label)}</span></section>` : ''}<section style="padding:${label ? 10 : 14}px 16px 14px;">${lines.map((l) => `<p style="margin:0;font-family:${MONO};font-size:13px;line-height:1.75;letter-spacing:0;color:${p.codeText};white-space:pre-wrap;word-break:break-all;text-align:left;">${l ? leaf(l) : '<span leaf=""><br></span>'}</p>`).join('')}</section></section>`,
  table: (p, head, rows, align) => {
    const cell = (tag, h, k, hd) => `<${tag} style="padding:8px 10px;border:1px solid ${hd ? p.accent : p.line};text-align:${align[k] || 'left'};vertical-align:top;font-size:14px;line-height:1.6;${hd ? `background:${p.accent};color:${p.onAccent};font-weight:700;` : `color:${p.text};`}">${h}</${tag}>`;
    return `<section style="margin:0 0 22px;overflow-x:auto;"><table style="width:100%;border-collapse:collapse;"><thead><tr>${head.map((h, k) => cell('th', h, k, true)).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${head.map((_, k) => cell('td', r[k] || '', k, false)).join('')}</tr>`).join('')}</tbody></table></section>`;
  },
  caption: (p, h) => `<p style="margin:8px 0 22px;font-size:13px;line-height:1.6;letter-spacing:0.5px;color:${p.muted};text-align:center;">${h}</p>`,
  image(p, src, cap) {
    return `<section style="margin:0 0 ${cap ? 0 : 22}px;line-height:0;"><span leaf=""><img src="${esc(src)}" style="max-width:100%;height:auto;display:block;margin:0 auto;border-radius:6px;"></span></section>${cap ? this.caption(p, cap) : ''}`;
  },
  images: (p, srcs) => `<section style="margin:0 0 22px;display:flex;gap:8px;">${srcs.map((s) => `<section style="flex:1;min-width:0;line-height:0;"><span leaf=""><img src="${esc(s)}" style="width:100%;height:auto;display:block;border-radius:6px;"></span></section>`).join('')}</section>`,
  hr: (p) => `<section style="margin:34px 0;text-align:center;line-height:1;">${dot(p.accent, 'margin-right:10px;')}${dot(p.accent, 'margin-right:10px;')}${dot(p.accent)}</section>`,
  placeholder: (p, text) => `<section style="margin:0 0 22px;padding:22px 18px;border:1.5px dashed ${p.accent};border-radius:12px;text-align:center;"><p style="margin:0;font-size:14px;line-height:1.6;font-weight:700;letter-spacing:1px;color:${p.accent};">${leaf('待补素材')}</p><p style="margin:6px 0 0;font-size:13px;line-height:1.7;color:${p.muted};">${leaf(text)}</p></section>`,
  hook: (p, h, last) => `<p style="margin:0 0 ${last ? 14 : 2}px;font-size:13px;line-height:1.7;color:${p.muted};text-align:center;">${h}</p>`,
};
