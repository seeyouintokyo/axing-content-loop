// 快手作品管理页没有 short-video 链接，也没有「播放」「点赞」这几个字。
// 2026-12-03 在 cp.kuaishou.com/article/manage/video 上看到：数字在 .video-item 的 videoInfo 里，
// 页面裸数字从左到右是播放、评论、点赞，不是播放、赞、评。转发不在这张卡片上，
// 在作品数据详情「互动效果」的 trendList 项 enName=SHARE_CNT。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'maitian-kuaishou-metrics-'));
process.env.MAITIAN_CONFIG = path.join(dir, 'config.json');
fs.writeFileSync(process.env.MAITIAN_CONFIG, '{}');
const { readKuaishouVideoCards, kuaishouMetricsFromCards, kuaishouShareJs } = await import('../src/metrics.mjs');
test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

function cover(src) {
  return { getAttribute: (k) => (k === 'src' ? src : null), src };
}
function card({ info, text = '3,015 0 4', img = null }) {
  return {
    __vue__: info ? { videoInfo: info } : null,
    querySelector: (sel) => (sel === 'img.video-item__cover__img' ? img : null),
    innerText: text,
  };
}
function documentOf(cards, extra = []) {
  const all = [...cards, ...extra];
  return { querySelectorAll: (sel) => (sel === '.video-item' ? cards : sel === '*' ? all : []) };
}

const ORCA = {
  workId: '3xb422cix9puwcu',
  playCount: 3015,
  likeCount: 4,
  commentCount: 0,
  title: '用 AI 写代码',
};

test('按 workId 读 videoInfo 的播放、赞、评，不按裸数字从左到右猜', () => {
  const cards = readKuaishouVideoCards(documentOf([
    card({ info: { workId: '3x2nsivjix7xh6a', playCount: 22, likeCount: 1, commentCount: 2 }, text: '22 2 1' }),
    card({ info: ORCA, text: '已发布 3,015 0 4' }),
  ]));
  const m = kuaishouMetricsFromCards(cards, '3xb422cix9puwcu');
  assert.deepEqual(m, { views: 3015, likes: 4, comments: 0 });
  const inPage = vm.runInNewContext(`(${readKuaishouVideoCards.toString()})(document)`, { document: documentOf([card({ info: ORCA })]) });
  assert.deepEqual(kuaishouMetricsFromCards(inPage, '3xb422cix9puwcu'), { views: 3015, likes: 4, comments: 0 });
});

test('没有 videoInfo.workId 时用封面 clientCacheKey，页面文字里的数字不算', () => {
  const src = 'https://example.test/cover.jpg?clientCacheKey=3xffx8ebt4j6yfy_cccev2.jpg';
  const cards = readKuaishouVideoCards(documentOf([
    card({ info: { playCount: 2322, likeCount: 2, commentCount: 0 }, text: '播放 1 点赞 9', img: cover(src) }),
  ]));
  assert.equal(cards[0].workId, '3xffx8ebt4j6yfy');
  assert.deepEqual(kuaishouMetricsFromCards(cards, '3xffx8ebt4j6yfy'), { views: 2322, likes: 2, comments: 0 });
});

test('对不上作品 id 时不拿别的卡片，缺字段保持空而不是 0', () => {
  const cards = readKuaishouVideoCards(documentOf([
    card({ info: { workId: '3x3h68bxrw65hz6', playCount: 2991 } }),
  ]));
  assert.equal(kuaishouMetricsFromCards(cards, '3xb422cix9puwcu'), null);
  assert.deepEqual(kuaishouMetricsFromCards(cards, '3x3h68bxrw65hz6'), { views: 2991, likes: null, comments: null });
});

test('分享只认互动效果里的 SHARE_CNT，播放量和其他 sumCount 不算转发', async () => {
  let trendList = [{ name: '播放量', enName: 'PLAY_CNT', sumCount: 3015 }];
  const core = { __vue__: { _props: { workOverview: { get trendList() { return trendList; } } } } };
  const tab = {
    className: 'tab',
    textContent: '互动效果',
    children: [],
    click() {
      trendList = [
        { name: '点赞量', enName: 'LIKE_CNT', sumCount: 4 },
        { name: '评论量', enName: 'COMMENT_CNT', sumCount: 0 },
        { name: '分享量', enName: 'SHARE_CNT', sumCount: 0 },
        { name: '近7日点赞', tab: 'LIKE', sumCount: 99 },
      ];
    },
  };
  const document = {
    querySelectorAll(sel) {
      if (sel === '.tab') return [tab];
      if (sel === '*') return [tab, core];
      return [];
    },
  };
  const shares = await vm.runInNewContext(kuaishouShareJs, { document, setTimeout });
  assert.equal(shares, 0);
});
