// 知乎作品分析页「数据总览」按标签读，不按卡片顺序猜。
// 2026-12-03 在 /creator/analytics/work/pin/2111818319787512419 上看到：
// .StatisticCard 的标题是 props.title，总量是 props.number，今日是 props.subNumber。
// 展示用的第二个子节点是格式化后的字，和今日的数字都不是总量。
// 喜欢总量、分享总量不是赞同、转发。关注者转化不是这期作品的互动，也不采粉丝。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'maitian-zhihu-metrics-'));
process.env.MAITIAN_CONFIG = path.join(dir, 'config.json');
fs.writeFileSync(process.env.MAITIAN_CONFIG, '{}');
const { readZhihuStatisticCards, zhihuMetricsFromCards, zhihuPinId, collectors } = await import('../src/metrics.mjs');
test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

function card({ title, number, subNumber = 0, shown = 'shown-not-total' }) {
  const fiber = {
    memoizedProps: { className: 'StatisticCard css-1qvcnd5' },
    return: {
      memoizedProps: { number: 999 },
      return: {
        memoizedProps: { title, hint: '说明', subTitle: '今日', number, subNumber },
        return: null,
      },
    },
  };
  return {
    __reactFiber$zhihu: fiber,
    children: [
      { innerText: title },
      { innerText: shown },
      { innerText: `今日 ${subNumber}` },
    ],
  };
}

function documentOf(cards) {
  return { querySelectorAll: (sel) => (sel === '.StatisticCard' ? cards : []) };
}

const SAMPLE = [
  card({ title: '播放总量', number: 1280, subNumber: 3, shown: '1.2万' }),
  card({ title: '赞同总数', number: 46, subNumber: 1 }),
  card({ title: '喜欢总量', number: 7, subNumber: 0 }),
  card({ title: '评论总量', number: 5, subNumber: 2 }),
  card({ title: '转发总数', number: 4, subNumber: 9 }),
  card({ title: '收藏总量', number: 12, subNumber: 0 }),
  card({ title: '分享总量', number: 8, subNumber: 6 }),
  card({ title: '关注者转化', number: null, subNumber: 0, shown: '计算中' }),
];

test('按标题读总量，喜欢和分享进 extra，今日和关注者转化不算', () => {
  const cards = readZhihuStatisticCards(documentOf(SAMPLE));
  assert.deepEqual(zhihuMetricsFromCards(cards), {
    views: 1280,
    likes: 46,
    comments: 5,
    favorites: 12,
    shares: 4,
    extra: { 喜欢总量: 7, 分享总量: 8 },
  });
  const inPage = vm.runInNewContext(`(${readZhihuStatisticCards.toString()})(document)`, { document: documentOf(SAMPLE) });
  assert.deepEqual(zhihuMetricsFromCards(inPage), {
    views: 1280,
    likes: 46,
    comments: 5,
    favorites: 12,
    shares: 4,
    extra: { 喜欢总量: 7, 分享总量: 8 },
  });
});

test('读到的 0 保留，没有数就空着，不拿别的卡片凑', () => {
  const cards = readZhihuStatisticCards(documentOf([
    card({ title: '播放总量', number: 20, subNumber: 0 }),
    card({ title: '赞同总数', number: 0, subNumber: 6 }),
    card({ title: '评论总量', number: null, subNumber: 4 }),
    card({ title: '分享总量', number: 3, subNumber: 1 }),
  ]));
  assert.deepEqual(zhihuMetricsFromCards(cards), {
    views: 20,
    likes: 0,
    comments: null,
    favorites: null,
    shares: null,
    extra: { 分享总量: 3 },
  });
  assert.equal(zhihuMetricsFromCards(readZhihuStatisticCards(documentOf([
    card({ title: '关注者转化', number: 50 }),
  ]))), null);
  assert.equal(zhihuMetricsFromCards(null), null);
  assert.equal(zhihuMetricsFromCards([]), null);
});

test('从作品链接取出 pin id', () => {
  assert.equal(zhihuPinId('https://www.zhihu.com/pin/2111818319787512419'), '2111818319787512419');
  assert.equal(zhihuPinId('https://www.zhihu.com/creator/analytics/work/pin/2111818319787512419'), '2111818319787512419');
  assert.equal(zhihuPinId('https://www.zhihu.com/zvideo/2111818319787512419'), '');
  assert.equal(zhihuPinId(''), '');
  assert.equal(zhihuPinId(null), '');
});

test('采集器打开这条作品的分析页，不采粉丝', () => {
  assert.equal(typeof collectors.zhihu, 'function');
  const src = collectors.zhihu.toString();
  assert.match(src, /https:\/\/www\.zhihu\.com\/creator\/analytics\/work\/pin\//);
  assert.doesNotMatch(src, /粉丝|follower/i);
});
