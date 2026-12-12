// 网页版排版器：左边 Markdown，中间手机预览，右边粘贴前检查。打包后是一个单文件网页。
import { checkArticle } from '../src/check.js';
import { esc } from '../src/inline.js';
import { PALETTES } from '../src/palettes.js';
import { renderArticle } from '../src/render.js';
import { STYLES } from '../src/themes.js';

const $ = (s) => document.querySelector(s);
const INIT = window.__INITIAL__ || null;
const DEMO_MD = typeof SAMPLE_MD === 'string' ? SAMPLE_MD : '';
const DEMO_IMAGES = typeof SAMPLE_IMAGES === 'object' ? SAMPLE_IMAGES : {};
const ICON = { ok: '✓', warn: '!', error: '✕' };
const store = {
  get: (k, d) => { try { return localStorage.getItem(`axl.${k}`) ?? d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(`axl.${k}`, v); } catch { /* 隐私模式或存储满了 */ } },
};
const state = {
  md: INIT ? INIT.md : store.get('md', DEMO_MD),
  style: (INIT && INIT.style) || store.get('style', 'airy'),
  palette: (INIT && INIT.palette) || store.get('palette', 'axing'),
  images: { ...DEMO_IMAGES, ...((INIT && INIT.images) || {}) },
  opts: (INIT && INIT.opts) || {},
  html: '', title: '', report: null, lastCopy: null,
};
window.__axl = state;

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove('show'), 2800);
}

function render() {
  const out = renderArticle(state.md, { style: state.style, palette: state.palette, images: state.images, ...state.opts });
  state.html = out.html;
  state.title = out.title;
  state.report = checkArticle(out.html, out.stats);
  $('#article').innerHTML = out.html;
  $('#wxTitle').textContent = out.title || '文章标题在公众号后台单独填';
  $('#report').innerHTML = state.report.items.map((it) => `<li class="${it.level}"><i>${ICON[it.level]}</i><span>${esc(it.text)}</span></li>`).join('');
  const s = STYLES.find((x) => x.id === state.style) || STYLES[0];
  const p = PALETTES.find((x) => x.id === state.palette) || PALETTES[0];
  $('#combo').textContent = `${s.name} · ${p.name}`;
  for (const b of document.querySelectorAll('#styles button')) b.classList.toggle('on', b.dataset.id === s.id);
  for (const b of document.querySelectorAll('#palettes button')) b.classList.toggle('on', b.dataset.id === p.id);
}

async function copyAll() {
  const root = $('#article').firstElementChild;
  if (!root) return;
  let ok = false;
  let method = 'clipboard';
  // 先用剪贴板接口原样写入排好的 HTML。选中再复制的老办法会丢掉最外层 section 的
  // 背景和内边距（Chrome 只把能继承的字体颜色抄给子元素），黄底配色一复制就没了。
  if (navigator.clipboard && window.ClipboardItem) {
    try {
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([state.html], { type: 'text/html' }),
        'text/plain': new Blob([root.innerText], { type: 'text/plain' }),
      })]);
      ok = true;
    } catch { ok = false; }
  }
  if (!ok) { // 老浏览器：退回选中复制
    method = 'selection';
    const sel = window.getSelection();
    try {
      const range = document.createRange();
      range.selectNode(root);
      sel.removeAllRanges();
      sel.addRange(range);
      ok = document.execCommand('copy');
    } catch { ok = false; }
    sel.removeAllRanges();
  }
  state.lastCopy = { ok, method, html: state.html, at: Date.now() };
  const btn = $('#copy');
  btn.textContent = ok ? '已复制 ✓' : '复制失败';
  btn.classList.toggle('done', ok);
  toast(ok ? '已复制全文，去公众号编辑器正文里粘贴（⌘V / Ctrl+V）' : '浏览器没让复制：在预览里全选后手动复制');
  clearTimeout(copyAll.t);
  copyAll.t = setTimeout(() => { btn.textContent = '复制全文到公众号'; btn.classList.remove('done'); }, 2500);
}

function download() {
  const name = (state.title || '公众号排版').replace(/[\\/:*?"<>|]/g, '');
  const blob = new Blob([`<!doctype html>\n<meta charset="utf-8">\n<title>${esc(name)}</title>\n${state.html}\n`], { type: 'text/html' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${name}.html`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/** 图片转成 data URL：宽度超过 1080 的压成 1080 宽的 JPEG，GIF 原样保留（转了会丢动画）。 */
async function imageToDataURL(file) {
  const raw = await new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fail; r.readAsDataURL(file); });
  if (/gif/i.test(file.type)) return raw;
  const img = await new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = raw; });
  if (img.naturalWidth <= 1080 && file.size < 1.5e6) return raw;
  const w = Math.min(1080, img.naturalWidth);
  const h = Math.round((img.naturalHeight * w) / img.naturalWidth);
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h);
  return c.toDataURL('image/jpeg', 0.86);
}

async function importFiles(files) {
  let md = null;
  const added = [];
  for (const f of files) {
    if (/\.(md|markdown|txt)$/i.test(f.name)) { if (md === null) md = await f.text(); }
    else if (/^image\//.test(f.type) || /\.(png|jpe?g|gif|webp)$/i.test(f.name)) { state.images[f.name] = await imageToDataURL(f); added.push(f.name); }
  }
  const ta = $('#md');
  if (md !== null) ta.value = md;
  else {
    // 先拖了 .md、再拖图片：文里已经引用了的图只登记，不再重复插入
    const fresh = added.filter((n) => !ta.value.includes(n));
    if (fresh.length) ta.setRangeText(`\n${fresh.map((n) => `![](${n})`).join('\n\n')}\n`, ta.selectionStart, ta.selectionEnd, 'end');
  }
  if (md === null && !added.length) return toast('没认出来：请拖 .md 文件或图片');
  state.md = ta.value;
  store.set('md', state.md);
  render();
  toast([md !== null ? '导入了 1 篇 Markdown' : '', added.length ? `${added.length} 张图片` : ''].filter(Boolean).join('，'));
}

/** 拖进来的可能是整个文件夹（飞书导出的 .md + 图片目录），递归取出所有文件。 */
function filesFromDrop(dt) {
  const entries = [...dt.items].map((it) => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return Promise.resolve([...dt.files]);
  const out = [];
  const walk = async (e) => {
    if (e.isFile) { out.push(await new Promise((ok, fail) => e.file(ok, fail))); return; }
    const reader = e.createReader();
    for (;;) {
      const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
      if (!batch.length) break;
      for (const x of batch) await walk(x);
    }
  };
  return Promise.all(entries.map(walk)).then(() => out);
}

function boot() {
  $('#styles').innerHTML = STYLES.map((s) => `<button type="button" data-id="${s.id}" title="${esc(s.desc)}">${esc(s.name)}</button>`).join('');
  $('#palettes').innerHTML = PALETTES.map((p) => `<button type="button" data-id="${p.id}" title="${esc(p.desc)}"><i style="background:${p.bg};box-shadow:inset 0 0 0 1px rgba(0,0,0,.25)"></i><i style="background:${p.accent}"></i>${esc(p.name)}</button>`).join('');
  $('#styles').onclick = (e) => { const b = e.target.closest('button'); if (b) { state.style = b.dataset.id; store.set('style', state.style); render(); } };
  $('#palettes').onclick = (e) => { const b = e.target.closest('button'); if (b) { state.palette = b.dataset.id; store.set('palette', state.palette); render(); } };
  const ta = $('#md');
  ta.value = state.md;
  ta.oninput = () => { clearTimeout(boot.t); boot.t = setTimeout(() => { state.md = ta.value; store.set('md', state.md); render(); }, 120); };
  $('#copy').onclick = copyAll;
  $('#download').onclick = download;
  $('#sample').onclick = () => { ta.value = DEMO_MD; ta.oninput(); };
  $('#clear').onclick = () => { ta.value = ''; ta.oninput(); ta.focus(); };
  $('#file').onchange = (e) => importFiles([...e.target.files]);
  $('#toggleEditor').onclick = () => document.body.classList.toggle('show-editor');
  let depth = 0;
  document.addEventListener('dragenter', (e) => { e.preventDefault(); depth++; document.body.classList.add('dragging'); });
  document.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; document.body.classList.remove('dragging'); } });
  document.addEventListener('dragover', (e) => e.preventDefault());
  document.addEventListener('drop', (e) => {
    e.preventDefault(); depth = 0; document.body.classList.remove('dragging');
    filesFromDrop(e.dataTransfer).then(importFiles);
  });
  if (INIT) { document.body.classList.add('preview-mode'); $('#sample').hidden = true; }
  render();
}

boot();
