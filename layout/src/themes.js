// 另外三套风格：都在“标准”的基础上改几个组件，颜色照样从配色里取。
import { MONO, esc, leaf } from './inline.js';
import { FONT, NUM, SERIF, bar, standard } from './styles.js';

export const card = {
  ...standard,
  id: 'card', name: '卡片', desc: '标题做成色块，引用和图片带边框',
  h2: (p, num, title, first) => `<section style="margin:${first ? 6 : 48}px 0 22px;padding:14px 18px 16px;background:${p.accent};border-radius:12px;">${num ? `<p style="margin:0;font-size:13px;line-height:1.4;font-weight:700;letter-spacing:3px;color:${p.onAccent};font-family:${NUM};">${leaf(num)}</p>` : ''}<p style="margin:${num ? 4 : 0}px 0 0;font-size:20px;line-height:1.45;font-weight:800;color:${p.onAccent};text-align:left;">${title}</p></section>`,
  h3: (p, h) => `<p style="margin:30px 0 14px;line-height:1.6;text-align:left;"><span style="display:inline-block;padding:3px 14px;border-radius:999px;background:${p.chipBg};color:${p.chipText};font-size:16px;font-weight:700;line-height:1.7;">${h}</span></p>`,
  quote: (p, parts) => `<section style="margin:0 0 22px;padding:16px 18px;border:1.5px solid ${p.line};border-radius:12px;background:${p.soft};"><p style="margin:0 0 6px;height:22px;overflow:hidden;font-size:44px;line-height:0.9;font-weight:700;font-family:Georgia,'Times New Roman',serif;color:${p.accent};">${leaf('“')}</p>${parts.join('')}</section>`,
  image(p, src, cap) {
    return `<section style="margin:0 0 22px;padding:6px;border:1.5px solid ${p.line};border-radius:12px;"><section style="line-height:0;"><span leaf=""><img src="${esc(src)}" style="max-width:100%;height:auto;display:block;margin:0 auto;border-radius:8px;"></span></section>${cap ? `<p style="margin:8px 0 2px;font-size:13px;line-height:1.6;letter-spacing:0.5px;color:${p.muted};text-align:center;">${cap}</p>` : ''}</section>`;
  },
  hr: (p) => `<section style="margin:34px auto;width:48px;">${bar(48, 3, p.accent, '0')}</section>`,
};

export const magazine = {
  ...standard,
  id: 'magazine', name: '杂志', desc: '居中衬线标题，像杂志内页',
  inline: (p) => ({
    ...standard.inline(p),
    strong: (h) => `<strong style="font-weight:700;color:${p.title};border-bottom:1.5px solid ${p.accent};">${h}</strong>`,
  }),
  h2: (p, num, title, first) => `<section style="margin:${first ? 6 : 56}px 0 26px;text-align:center;">${num ? `<p style="margin:0;font-size:13px;line-height:1;font-weight:700;letter-spacing:4px;color:${p.accent};font-family:${NUM};text-align:center;">${leaf(`— ${num} —`)}</p>` : ''}<p style="margin:${num ? 12 : 0}px 0 0;font-size:22px;line-height:1.5;font-weight:700;letter-spacing:1px;color:${p.title};font-family:${SERIF};text-align:center;">${title}</p><section style="margin:16px auto 0;width:40px;">${bar(40, 1, p.title, '0')}</section></section>`,
  h3: (p, h) => `<p style="margin:32px 0 14px;font-size:17px;line-height:1.6;font-weight:700;letter-spacing:1px;color:${p.title};font-family:${SERIF};text-align:center;">${h}</p>`,
  qpara: (p, h, last) => `<p style="margin:0 0 ${last ? 0 : 10}px;font-size:17px;line-height:1.9;letter-spacing:0.5px;font-style:italic;font-family:${SERIF};color:${p.title};text-align:center;">${h}</p>`,
  quote: (p, parts) => `<section style="margin:6px 0 26px;padding:0 12px;"><section style="margin:0 auto 14px;width:24px;">${bar(24, 2, p.accent, '0')}</section>${parts.join('')}<section style="margin:14px auto 0;width:24px;">${bar(24, 2, p.accent, '0')}</section></section>`,
  hr: (p) => `<p style="margin:32px 0;font-size:14px;line-height:1;letter-spacing:10px;color:${p.accent};text-align:center;">${leaf('···')}</p>`,
};

export const minimal = {
  ...standard,
  id: 'minimal', name: '极简', desc: '少装饰，只留编号和细线',
  inline: (p) => ({
    ...standard.inline(p),
    strong: (h) => `<strong style="font-weight:700;color:${p.title};">${h}</strong>`,
  }),
  h2: (p, num, title, first) => `<section style="margin:${first ? 6 : 46}px 0 20px;padding:0 0 10px;border-bottom:1px solid ${p.line};"><p style="margin:0;font-size:20px;line-height:1.5;font-weight:700;color:${p.title};text-align:left;">${num ? `<span style="margin-right:10px;color:${p.accent};font-family:${NUM};">${leaf(num)}</span>` : ''}${title}</p></section>`,
  h3: (p, h) => `<p style="margin:30px 0 12px;font-size:17px;line-height:1.6;font-weight:700;color:${p.title};text-align:left;">${h}</p>`,
  quote: (p, parts) => `<section style="margin:0 0 22px;padding:2px 0 2px 14px;border-left:2px solid ${p.line};">${parts.join('')}</section>`,
  hr: (p) => `<section style="margin:32px 0;">${bar('100%', 1, p.line, '0')}</section>`,
};

// “大气”：参考杂志排版的留白——段落之间空得开，标题上压一个淡色大编号，
// 重点用荧光笔底纹而不是满屏红字，卡片用浅底和细线。默认就用它。
export const airy = {
  ...standard,
  id: 'airy', name: '大气', desc: '大留白、淡色大编号，读起来有呼吸感',
  root: (p, inner) => `<section style="margin:0;padding:${p.bg === '#ffffff' ? '0 8px' : '30px 8px 36px'};background:${p.bg};font-family:${FONT};font-size:15px;line-height:1.9;letter-spacing:0.6px;color:${p.text};text-align:left;word-wrap:break-word;">${inner}</section>`,
  inline: (p) => ({
    ...standard.inline(p),
    strong: (h) => `<strong style="font-weight:800;color:${p.title};background:linear-gradient(180deg,transparent 58%,${p.mark} 58%);padding:0 2px;">${h}</strong>`,
    mark: (h) => `<span style="background:${p.accent};color:${p.onAccent};font-weight:700;padding:2px 7px;margin:0 2px;border-radius:4px;">${h}</span>`,
    u: (h) => `<span style="border-bottom:2px solid ${p.accent};padding-bottom:1px;">${h}</span>`,
    link: (h) => `<span style="color:${p.accent};border-bottom:1px dashed ${p.accent};">${h}</span>`,
  }),
  para: (p, h) => `<p style="margin:0 0 24px;font-size:15px;line-height:1.9;letter-spacing:0.6px;color:${p.text};text-align:justify;">${h}</p>`,
  h2: (p, num, title, first) => `<section style="margin:${first ? 10 : 76}px 0 30px;">${num ? `<p style="margin:0 0 0 -2px;height:56px;overflow:hidden;font-size:64px;line-height:1;font-weight:900;letter-spacing:-1px;color:${p.tint};font-family:${NUM};white-space:nowrap;">${leaf(num)}</p>` : ''}<p style="margin:${num ? -16 : 0}px 0 0 2px;font-size:23px;line-height:1.45;font-weight:900;letter-spacing:1px;color:${p.title};text-align:left;">${title}</p>${bar(36, 4, p.accent, '16px 0 0 2px')}</section>`,
  h3: (p, h) => `<p style="margin:44px 0 16px;font-size:18px;line-height:1.5;font-weight:800;letter-spacing:0.5px;color:${p.title};text-align:left;"><span style="display:inline-block;width:8px;height:8px;margin:0 10px 0 0;border-radius:2px;background:${p.accent};vertical-align:middle;font-size:0;line-height:0;overflow:hidden;">.</span>${h}</p>`,
  statement: (p, h) => `<section style="margin:10px 0 30px;padding:20px 22px;background:${p.ink};border-radius:12px;"><p style="margin:0;font-size:17px;line-height:1.8;font-weight:800;letter-spacing:1px;color:${p.inkText};text-align:left;">${h}</p></section>`,
  qpara: (p, h, last) => `<p style="margin:0 0 ${last ? 0 : 10}px;font-size:15px;line-height:1.9;letter-spacing:0.6px;color:${p.text};text-align:justify;">${h}</p>`,
  quote: (p, parts) => `<section style="margin:6px 0 30px;padding:20px 22px 20px;background:${p.soft};border-radius:14px;"><p style="margin:0 0 4px;height:26px;overflow:hidden;font-size:52px;line-height:0.95;font-weight:900;font-family:Georgia,'Times New Roman',serif;color:${p.accent};">${leaf('“')}</p>${parts.join('')}</section>`,
  callout: (p, label, title, parts) => `<section style="margin:6px 0 30px;border:1px solid ${p.line};border-radius:14px;overflow:hidden;"><section style="padding:12px 18px;border-bottom:1px solid ${p.line};line-height:24px;"><span style="display:inline-block;padding:0 12px;background:${p.ink};color:${p.inkText};border-radius:12px;font-size:12px;font-weight:800;letter-spacing:1.5px;line-height:24px;">${leaf(label)}</span>${title ? `<span style="margin-left:10px;font-size:13px;line-height:24px;color:${p.muted};">${leaf(title)}</span>` : ''}</section><section style="padding:16px 18px;background:${p.soft};">${parts.join('')}</section></section>`,
  code: (p, label, lines) => `<section style="margin:6px 0 30px;border:1px solid ${p.line};border-radius:14px;overflow:hidden;background:${p.soft};">${label ? `<section style="padding:14px 18px 0;line-height:22px;"><span style="display:inline-block;padding:0 10px;border-radius:11px;background:${p.accent};color:${p.onAccent};font-family:${MONO};font-size:12px;font-weight:700;letter-spacing:1px;line-height:22px;">${leaf(label)}</span></section>` : ''}<section style="padding:${label ? 10 : 16}px 18px 16px;">${lines.map((l) => `<p style="margin:0;font-family:${MONO};font-size:13px;line-height:1.85;letter-spacing:0;color:${p.text};white-space:pre-wrap;word-break:break-all;text-align:left;">${l ? leaf(l) : '<span leaf=""><br></span>'}</p>`).join('')}</section></section>`,
  table: (p, head, rows, align) => {
    const cell = (tag, h, k, hd) => `<${tag} style="padding:10px 12px;text-align:${align[k] || 'left'};vertical-align:top;font-size:14px;line-height:1.65;${hd ? `background:${p.soft};color:${p.title};font-weight:800;border-bottom:2px solid ${p.accent};` : `color:${p.text};border-bottom:1px solid ${p.line};`}">${h}</${tag}>`;
    return `<section style="margin:6px 0 30px;overflow-x:auto;"><table style="width:100%;border-collapse:collapse;"><thead><tr>${head.map((h, k) => cell('th', h, k, true)).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${head.map((_, k) => cell('td', r[k] || '', k, false)).join('')}</tr>`).join('')}</tbody></table></section>`;
  },
  caption: (p, h) => `<p style="margin:10px 0 30px;font-size:13px;line-height:1.6;letter-spacing:0.5px;color:${p.muted};text-align:center;">${h}</p>`,
  image(p, src, cap) {
    return `<section style="margin:4px 0 ${cap ? 0 : 30}px;line-height:0;"><span leaf=""><img src="${esc(src)}" style="max-width:100%;height:auto;display:block;margin:0 auto;border-radius:10px;"></span></section>${cap ? this.caption(p, cap) : ''}`;
  },
  hr: (p) => `<section style="margin:46px 0;text-align:center;line-height:1;font-size:0;"><span style="display:inline-block;width:28px;height:1px;background:${p.line};vertical-align:middle;overflow:hidden;">.</span><span style="display:inline-block;width:5px;height:5px;margin:0 10px;border-radius:50%;background:${p.accent};vertical-align:middle;overflow:hidden;">.</span><span style="display:inline-block;width:28px;height:1px;background:${p.line};vertical-align:middle;overflow:hidden;">.</span></section>`,
};

export const STYLES = [airy, standard, card, magazine, minimal];

/** 按 id 取风格，找不到就用第一套（大气）。 */
export function getStyle(id) {
  return STYLES.find((s) => s.id === id) || STYLES[0];
}
