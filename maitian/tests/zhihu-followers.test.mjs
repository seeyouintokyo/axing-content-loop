// 2026-12-03 关注者分析 /creator/followers 的「数据总览」。
// 同一张卡片的两个兄弟节点：一个 props.title 是「关注者总数」，另一个 props.num 是总数。
// 「昨日关注者变化」「活跃关注者」也是 title + num，不是总数。作品分析页的「关注者转化」更不是。
// 趋势在 .AnalyticsChart 的 props.data：date、totalFollow 是每天的总数，postFollow / cancelFollow 是增减。
// activeFollow 是近 30 天活跃，preFollow 是变化。没有这张表就 history 为空，不编。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'maitian-zhihu-fans-'));
process.env.MAITIAN_CONFIG = path.join(dir, 'config.json');
process.env.MAITIAN_DB = path.join(dir, 'hub.db');
fs.writeFileSync(process.env.MAITIAN_CONFIG, '{}');
const { readZhihuFollowers, followerCollectors, collectFollowers } = await import('../src/followers.mjs');
test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

function overviewCard(title, num) {
  const titleFiber = { memoizedProps: { title, hint: '' }, sibling: null, child: null };
  const numFiber = { memoizedProps: { num }, sibling: null, child: null };
  titleFiber.sibling = numFiber;
  const parent = { memoizedProps: { className: 'css-js8qof' }, child: titleFiber, sibling: null };
  titleFiber.return = parent;
  numFiber.return = parent;
  parent.return = null;
  const host = { memoizedProps: { className: 'css-zkfaav' }, return: titleFiber, sibling: null, child: null };
  return { __reactFiber$zhihu: host, innerText: `${title} ${num}` };
}

function workCard() {
  const fiber = {
    memoizedProps: { title: '关注者转化', number: 50, subNumber: 0 },
    return: null,
    sibling: null,
    child: null,
  };
  return { className: 'StatisticCard', __reactFiber$zhihu: fiber, innerText: '关注者转化 50' };
}

function chart(rows) {
  const dataFiber = {
    memoizedProps: {
      data: rows,
      lines: [
        { title: '新增关注者', dataIndex: 'postFollow' },
        { title: '减少关注者', dataIndex: 'cancelFollow' },
        { title: '关注者变化', dataIndex: 'preFollow' },
      ],
      xAxisKey: 'date',
    },
    return: null,
    sibling: null,
    child: null,
  };
  const host = { memoizedProps: { className: 'AnalyticsChart' }, return: dataFiber, sibling: null, child: null };
  return { className: 'AnalyticsChart', __reactFiber$zhihu: host };
}

function documentOf(nodes, charts = []) {
  return {
    querySelectorAll(sel) {
      if (sel === '.AnalyticsChart') return charts;
      if (sel === '*') return nodes;
      return [];
    },
  };
}

const ROWS = [
  { date: '2026-12-02', preFollow: 5, postFollow: 8, cancelFollow: 3, totalFollow: 100, activeFollow: 999 },
  { date: '2026-12-01', preFollow: 1, postFollow: 1, cancelFollow: 0, totalFollow: 95, activeFollow: 40 },
  { date: 'not-a-day', totalFollow: 1, postFollow: 1, cancelFollow: 1 },
  { date: '2026-11-30', totalFollow: null, activeFollow: 77, postFollow: 4, cancelFollow: 4 },
];

test('关注者总数读兄弟节点的 num，不读变化、活跃和关注者转化', () => {
  const page = documentOf([
    workCard(),
    overviewCard('昨日关注者变化', 0),
    overviewCard('活跃关注者', 454),
    overviewCard('关注者总数', 120),
    chart(ROWS),
  ], [chart(ROWS)]);
  assert.deepEqual(readZhihuFollowers(page), {
    total: 120,
    history: [
      { day: '2026-12-02', total: 100, gain: 8, loss: 3 },
      { day: '2026-12-01', total: 95, gain: 1, loss: 0 },
    ],
  });
  const again = documentOf([overviewCard('关注者总数', 7)], []);
  assert.deepEqual(readZhihuFollowers(again), { total: 7, history: [] });
  const inPage = vm.runInNewContext(`(${readZhihuFollowers.toString()})(document)`, { document: page });
  assert.equal(inPage.total, 120);
  assert.equal(inPage.history.length, 2);
});

test('没有关注者总数，或 num 不是数字，就读不到', () => {
  assert.equal(readZhihuFollowers(documentOf([
    workCard(),
    overviewCard('活跃关注者', 454),
    chart(ROWS),
  ], [chart(ROWS)])), null);
  assert.equal(readZhihuFollowers(documentOf([overviewCard('关注者总数', '3,486')])), null);
  assert.equal(readZhihuFollowers(documentOf([])), null);
});

test('关注者总数是 0 时保留 0，重复的趋势图不记两遍', () => {
  const one = chart([
    { date: '2026-12-02', postFollow: 0, cancelFollow: 0, totalFollow: 0, activeFollow: 4 },
  ]);
  const page = documentOf([overviewCard('关注者总数', 0), one, one], [one, one]);
  assert.deepEqual(readZhihuFollowers(page), {
    total: 0,
    history: [{ day: '2026-12-02', total: 0, gain: 0, loss: 0 }],
  });
});

test('采集器打开关注者分析页，只有 batches 写了知乎才采，小组件排在快手旁边', () => {
  const src = followerCollectors.zhihu.toString();
  assert.match(src, /https:\/\/www\.zhihu\.com\/creator\/followers/);
  assert.doesNotMatch(src, /analytics\/work/);
  assert.match(src, /readZhihuFollowers/);
  assert.match(collectFollowers.toString(), /p === 'zhihu' && !optedIn\.has\('zhihu'\)/);
  const web = fs.readFileSync(new URL('../src/web.mjs', import.meta.url), 'utf8');
  assert.match(web, /'kuaishou', 'zhihu'/);
  assert.match(web, /const sum = k => platforms\.reduce/);
});
