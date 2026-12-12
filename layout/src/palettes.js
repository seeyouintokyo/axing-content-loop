// 配色：只管颜色，不管长相。风格里用到的颜色全从这里取。
// bg 页面底色 / text 正文 / title 标题 / accent 主色 / onAccent 主色块上的字
// tint 淡色大编号 / mark 荧光笔底纹 / soft 卡片浅底 / line 细线和边框
// chip 行内代码 / code 深色代码块 / muted 图注等次要文字 / ink 深色金句卡

export const PALETTES = [
  {
    id: 'axing', name: '阿星', desc: '白底，黄色做底纹，红色点睛',
    bg: '#ffffff', text: '#333333', title: '#111111', accent: '#ff0808', onAccent: '#ffffff',
    tint: '#ffe680', mark: '#ffef99', soft: '#fffbea', line: '#efe6c6',
    chipBg: '#fff6bb', chipText: '#c80000', codeBg: '#1f1f1f', codeText: '#fff6bb', codeLabel: '#ff6b6b',
    muted: '#999999', ink: '#111111', inkText: '#fff6bb',
  },
  {
    id: 'axing-yellow', name: '阿星黄底', desc: '整篇浅黄底，白色卡片',
    bg: '#fff6bb', text: '#2b2b2b', title: '#000000', accent: '#ff0808', onAccent: '#ffffff',
    tint: '#ffe24d', mark: '#ffffff', soft: '#fffdf2', line: '#eadb94',
    chipBg: '#ffffff', chipText: '#c80000', codeBg: '#1f1f1f', codeText: '#fff6bb', codeLabel: '#ff6b6b',
    muted: '#8a7d4a', ink: '#111111', inkText: '#fff6bb',
  },
  {
    id: 'frank', name: '白底红', desc: '经典红白，正文深灰',
    bg: '#ffffff', text: '#333333', title: '#111111', accent: '#ff0808', onAccent: '#ffffff',
    tint: '#ffe1e1', mark: '#ffe4e4', soft: '#fff7f7', line: '#f2dada',
    chipBg: '#f5f5f5', chipText: '#ff0808', codeBg: '#1e293b', codeText: '#e2e8f0', codeLabel: '#94a3b8',
    muted: '#8c8c8c', ink: '#ff0808', inkText: '#ffffff',
  },
  {
    id: 'teal', name: '青灰', desc: '安静的青绿色，适合教程',
    bg: '#ffffff', text: '#2b3133', title: '#142326', accent: '#2f6f6b', onAccent: '#ffffff',
    tint: '#d6eae7', mark: '#d9eeea', soft: '#f3f8f7', line: '#d6e6e3',
    chipBg: '#eaf3f2', chipText: '#2f6f6b', codeBg: '#1d2a2c', codeText: '#e3efee', codeLabel: '#8fc2bd',
    muted: '#8a9799', ink: '#1d3b39', inkText: '#e8f4f2',
  },
  {
    id: 'navy', name: '藏蓝', desc: '偏正式，适合观点和分析',
    bg: '#ffffff', text: '#2c313a', title: '#121a2b', accent: '#1f4e9a', onAccent: '#ffffff',
    tint: '#dbe5f7', mark: '#dfe8f9', soft: '#f4f7fc', line: '#dbe3f0',
    chipBg: '#edf2fb', chipText: '#1f4e9a', codeBg: '#141c2b', codeText: '#e3e9f5', codeLabel: '#8eaee6',
    muted: '#8b93a1', ink: '#121a2b', inkText: '#e3e9f5',
  },
  {
    id: 'coffee', name: '奶咖', desc: '暖色纸张感，适合随笔',
    bg: '#fbf6ee', text: '#3b3029', title: '#2a201a', accent: '#a0522d', onAccent: '#fbf6ee',
    tint: '#ecd8c1', mark: '#f0dcc2', soft: '#f6ecdf', line: '#e6d5bf',
    chipBg: '#f3e6d6', chipText: '#a0522d', codeBg: '#2e241d', codeText: '#f3e6d6', codeLabel: '#e0a77f',
    muted: '#9a8a7c', ink: '#2e241d', inkText: '#f3e6d6',
  },
];

/** 按 id 取配色，找不到就用第一套（阿星）。 */
export function getPalette(id) {
  return PALETTES.find((p) => p.id === id) || PALETTES[0];
}
