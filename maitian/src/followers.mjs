// 粉丝采集：只读自己账号的粉丝数，每天一次。平台后台自带趋势的（B站 90 天、小红书 30 天、视频号 7 天、知乎 7 天、知识站 30 天）顺手补历史。
import { evaluate, withTab, sleep } from './driver.mjs';
import { num, TH_FOLLOWERS } from './metrics.mjs';
import { db } from './db.mjs';
import { config } from './feishu.mjs';
import { SITE } from './site.mjs';

db.exec(`CREATE TABLE IF NOT EXISTS followers (day TEXT, platform TEXT, total INTEGER, gain INTEGER, loss INTEGER, source TEXT, collected_at TEXT, PRIMARY KEY (day, platform));`);
const dayOf = (d) => { const x = new Date(d); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; };
export const today = () => dayOf(Date.now());
const get = (u) => `fetch(${JSON.stringify(u)},{credentials:'include'}).then(r=>r.json())`;
// 视频号页面在 shadow DOM 里，按文字节点读
const SHADOW_TEXT = `(()=>{const R=document.querySelector('wujie-app')&&document.querySelector('wujie-app').shadowRoot;if(!R)return '';const w=document.createTreeWalker(R,NodeFilter.SHOW_TEXT);let s=[],x;while(x=w.nextNode()){const p=x.parentElement;if(p&&/STYLE|SCRIPT/.test(p.tagName))continue;const v=x.textContent.trim().replace(/\\s+/g,' ');if(v)s.push(v)}return s.join(' | ')})()`;

// 创作者首页没有「粉丝数」这几个字。「净增粉丝量」是近 7 日净增。
// 总数在头像卡片 personalInfo.fansCnt；没有这张卡片时用等级卡 coreUserInfo.fansNum。
export function readKuaishouFans(document) {
  const count = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.round(v) : null);
  let fansNum = null;
  for (const n of document.querySelectorAll('*')) {
    const vue = n.__vue__;
    if (!vue) continue;
    const info = vue.$data && vue.$data.personalInfo;
    const fromCard = info ? count(info.fansCnt) : null;
    if (fromCard != null) return fromCard;
    const core = vue._props && vue._props.userInfo && vue._props.userInfo.coreUserInfo;
    if (fansNum == null && core) fansNum = count(core.fansNum);
  }
  return fansNum;
}

// 关注者分析页「数据总览」。2026-12-03 在 /creator/followers 上看到：
// 同一张卡片的两个兄弟节点，一个 props.title 是「关注者总数」，另一个 props.num 是总数。
// 「昨日关注者变化」「活跃关注者」也是 title + num，不是总数。作品页的「关注者转化」不是这里的数。
// 趋势在 .AnalyticsChart 的 props.data：date + totalFollow 是每天的总数，postFollow / cancelFollow 是增减。
// activeFollow、preFollow 不是总数。没有这张表就 history 为空。
export function readZhihuFollowers(document) {
  const count = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.round(v) : null);
  let total = null;
  const seen = new Set();
  for (const el of document.querySelectorAll('*')) {
    const key = Object.keys(el).find((k) => k.startsWith('__reactFiber'));
    let fiber = key ? el[key] : null;
    for (let i = 0; i < 16 && fiber && total == null; i++, fiber = fiber.return) {
      const parent = fiber.return;
      if (!parent || seen.has(parent)) continue;
      seen.add(parent);
      let sib = parent.child;
      let titled = false;
      let num = null;
      for (let g = 0; g < 8 && sib; g++, sib = sib.sibling) {
        const pr = sib.memoizedProps;
        if (!pr || typeof pr !== 'object') continue;
        if (pr.title === '关注者总数') titled = true;
        if (num == null) {
          const n = count(pr.num);
          if (n != null) num = n;
        }
      }
      if (titled && num != null) total = num;
    }
    if (total != null) break;
  }
  if (total == null) return null;
  const history = [];
  const days = new Set();
  for (const el of document.querySelectorAll('.AnalyticsChart')) {
    if (history.length) break;
    const key = Object.keys(el).find((k) => k.startsWith('__reactFiber'));
    let fiber = key ? el[key] : null;
    for (let i = 0; i < 8 && fiber && !history.length; i++, fiber = fiber.return) {
      const data = fiber.memoizedProps && fiber.memoizedProps.data;
      if (!Array.isArray(data)) continue;
      for (const row of data) {
        if (!row || typeof row.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(row.date)) continue;
        const n = count(row.totalFollow);
        if (n == null || days.has(row.date)) continue;
        days.add(row.date);
        history.push({ day: row.date, total: n, gain: count(row.postFollow), loss: count(row.cancelFollow) });
      }
    }
  }
  return { total, history };
}

// 每个采集器返回 { total, history: [{ day, total?, net?, gain?, loss? }] }；history 里只有 net 的，由 fill() 从今天的总数往回推
export const followerCollectors = {
  async bilibili() {
    const r = await withTab('https://member.bilibili.com/platform/home', (t) => evaluate(t, `Promise.all([${get('/x/web/index/stat')},${get('/x/web/data/v2/overview/stat/graph?period=2&s_locale=zh_CN&type=fan')}]).then(([a,b])=>({total:a.data&&a.data.total_fans,inc:a.data&&a.data.incr_fans,tend:(b.data&&b.data.tendency)||[]}))`));
    return r && r.total != null && { total: r.total, todayNet: r.inc || 0, history: r.tend.map(x => ({ day: dayOf(x.date_key * 1000), net: x.total_inc })) };
  },
  async douyin() {
    const n = await withTab('https://creator.douyin.com/creator-micro/home', async (t) => { await sleep(3000); return evaluate(t, `${get('/web/api/media/user/info/')}.then(x=>x.user&&x.user.follower_count)`); });
    return n != null && { total: n, history: [] };
  },
  async xhs() {
    const r = await withTab('https://creator.xiaohongshu.com/statistics/fans-data', async (t) => { await sleep(3000); return evaluate(t, `${get('/api/galaxy/creator/data/fans/overall_new')}.then(x=>{const d=x.data.thirty,m=(a)=>Object.fromEntries((a||[]).map(i=>[i.date,i.count]));const g=m(d.rise_fans_list),l=m(d.leave_fans_list);return {total:d.fans_count,list:(d.fans_list||[]).map(i=>({date:i.date,total:i.count,gain:g[i.date],loss:l[i.date]}))}})`); });
    return r && r.total != null && { total: r.total, history: r.list.map(x => ({ day: dayOf(x.date), total: x.total, gain: x.gain ?? null, loss: x.loss ?? null })) };
  },
  async kuaishou() {
    // 首页正文里的「粉丝」是「净增粉丝量」，不是总数。总数在头像卡片 personalInfo.fansCnt。
    const total = await withTab('https://cp.kuaishou.com/profile', async (t) => {
      const expr = `(${readKuaishouFans.toString()})(document)`;
      for (let i = 0; i < 8; i++) {
        const n = await evaluate(t, expr).catch(() => null);
        if (typeof n === 'number') return n;
        await sleep(1500);
      }
      return null;
    }, { wait: 2000 });
    return total != null && { total, history: [] };
  },
  async zhihu() {
    // 总数在关注者分析的「数据总览」，不是作品分析页的「关注者转化」。
    const read = await withTab('https://www.zhihu.com/creator/followers', async (t) => {
      const expr = `(${readZhihuFollowers.toString()})(document)`;
      let found = null;
      for (let i = 0; i < 8; i++) {
        const r = await evaluate(t, expr).catch(() => null);
        if (r && typeof r.total === 'number') {
          found = r;
          if (Array.isArray(r.history) && r.history.length) return r;
        }
        await sleep(1500);
      }
      return found;
    }, { wait: 2000 });
    return read && read.total != null && { total: read.total, history: Array.isArray(read.history) ? read.history : [] };
  },
  async channels() {
    const text = await withTab('https://channels.weixin.qq.com/platform/statistic/follower', async (t) => { for (let i = 0; i < 8; i++) { await sleep(2000); const s = await evaluate(t, SHADOW_TEXT).catch(() => ''); if (/关注者总数 \| \d/.test(s) && /\d{4}\/\d+\/\d+ \|/.test(s)) return s; } return evaluate(t, SHADOW_TEXT); }, { wait: 9000 });
    const total = num(((text || '').match(/关注者总数 \| ([\d,.万]+)/) || [])[1]); if (total == null) return null;
    const history = [...text.matchAll(/(\d{4})\/(\d{1,2})\/(\d{1,2}) \| (-?[\d,]+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+)/g)].map(m => ({ day: `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`, total: num(m[7]), gain: num(m[5]), loss: num(m[6]) }));
    return { total, history };
  },
  async youtube() {
    const text = await withTab('https://studio.youtube.com/', async (t) => { for (let i = 0; i < 8; i++) { await sleep(2500); const s = await evaluate(t, `document.body.innerText`).catch(() => ''); if (/当前订阅人数|Current subscribers/.test(s)) return s; } return ''; }, { wait: 9000 });
    const total = num(((text || '').match(/(?:当前订阅人数|Current subscribers)\s*\n?\s*([\d,.]+\s*[万KM]?)/) || [])[1]);
    return total != null && { total, history: [] };
  },
  async x() {
    if (!config.xHandle) return null;
    const s = await withTab(`https://x.com/${config.xHandle}`, async (t) => { for (let i = 0; i < 6; i++) { await sleep(2000); const v = await evaluate(t, `(document.querySelector('a[href$="/verified_followers"],a[href$="/followers"]')||{}).innerText||''`).catch(() => ''); if (v) return v; } return ''; }, { wait: 9000 });
    const total = num((s || '').replace(/\n/g, ' ')); return total != null && { total, history: [] };
  },
  async instagram() {   // 读自己主页上的「×× 粉丝」（接口有频率限制，不调）
    const n = await withTab('https://www.instagram.com/', async (t) => {
      let u = null;
      for (let i = 0; i < 8 && !u; i++) { await sleep(2000); u = await evaluate(t, `(()=>{const i=[...document.querySelectorAll('a[href] img[alt]')].find(i=>/的头像|profile picture/i.test(i.alt)&&i.getBoundingClientRect().x<150);return i?i.closest('a').getAttribute('href'):null})()`).catch(() => null); }
      if (!u) return null;
      await evaluate(t, `(location.href=${JSON.stringify(u)},1)`);
      for (let i = 0; i < 8; i++) { await sleep(2500); const v = await evaluate(t, `(document.body.innerText.match(/([\\d,.]+\\s*[万KM]?)\\s*(?:粉丝|位粉丝|followers)/i)||[])[1]||''`).catch(() => ''); if (v) return v; }
      return null;
    }, { wait: 6000 });
    const total = num(n); return total != null && { total, history: [] };
  },
  async threads() {   // 读自己主页上的「×× 位粉丝」（繁体界面是「×× 位粉絲」）：左侧栏「个人主页」→ /@用户名
    const n = await withTab('https://www.threads.com/', async (t) => {
      let u = null;
      for (let i = 0; i < 8 && !u; i++) { await sleep(2000); u = await evaluate(t, `(()=>{const a=[...document.querySelectorAll('a[href^="/@"]')].find(a=>/个人主页|Profile/.test((a.getAttribute('aria-label')||'')+a.innerText)||a.getBoundingClientRect().x<120);return a?a.getAttribute('href').split('/').slice(0,2).join('/'):null})()`).catch(() => null); }
      if (!u) return null;
      await evaluate(t, `(location.href=${JSON.stringify(u)},1)`);
      for (let i = 0; i < 8; i++) { await sleep(2500); const v = await evaluate(t, `(document.body.innerText.match(${TH_FOLLOWERS})||[])[1]||''`).catch(() => ''); if (v) return v; }
      return null;
    }, { wait: 6000 });
    const total = num(n); return total != null && { total, history: [] };
  },
  async zsz() {   // 知识站的「粉丝」= 注册用户
    if (!SITE || SITE.salesOnly) return null;
    const r = await withTab(SITE.admin, (t) => evaluate(t, `${get(SITE.dashboardApi)}.then(x=>({total:x.funnel.totalRegistered,trend:x.registrationTrend||[]}))`));
    return r && r.total != null && { total: r.total, todayNet: (r.trend[r.trend.length - 1] || {}).count || 0, history: r.trend.slice(0, -1).map(x => ({ day: x.date, net: x.count, gain: x.count, loss: 0 })) };
  },
};

const up = db.prepare(`INSERT INTO followers (day, platform, total, gain, loss, source, collected_at) VALUES (?,?,?,?,?,?,?)
  ON CONFLICT(day, platform) DO UPDATE SET total=excluded.total, gain=COALESCE(excluded.gain, gain), loss=COALESCE(excluded.loss, loss), source=excluded.source, collected_at=excluded.collected_at`);
const has = db.prepare(`SELECT source FROM followers WHERE day=? AND platform=?`);

// 存今天的实测值；历史只补还没有实测值的日子
export function saveFollowers(platform, r) {
  const now = new Date().toISOString(), t = today();
  up.run(t, platform, r.total, null, null, 'live', now);
  let hist = (r.history || []).filter(h => h.day < t).sort((a, b) => a.day < b.day ? 1 : -1), n = 0;
  if (hist.length && hist[0].total == null) {   // 只有每日净增：从今天的总数往回推每天结束时的总数（今天的净增取平台给的当日数，没有就按 0 算）
    let run = r.total - (r.todayNet || 0); for (const h of hist) { h.total = run; run -= h.net || 0; }
  }
  for (const h of hist) { if (h.total == null || (has.get(h.day, platform) || {}).source === 'live') continue; up.run(h.day, platform, h.total, h.gain ?? (h.net > 0 ? h.net : null), h.loss ?? null, 'backfill', now); n++; }
  return n;
}
export async function collectFollowers(only, skip = []) {
  const out = {}, off = new Set([...(config.disabled || []), ...skip]);
  const optedIn = new Set((config.batches || []).flat());
  for (const [p, fn] of Object.entries(followerCollectors)) {
    if ((p === 'kuaishou' && !optedIn.has('kuaishou')) || (p === 'zhihu' && !optedIn.has('zhihu')) || (p === 'zsz' && SITE?.salesOnly) || (only && !only.includes(p)) || off.has(p)) continue;
    try { const r = await fn(); if (!r) { out[p] = '没读到'; continue; } const n = saveFollowers(p, r); out[p] = { total: r.total, backfilled: n }; }
    catch (e) { out[p] = '出错：' + e.message.slice(0, 80); }
  }
  return out;
}
