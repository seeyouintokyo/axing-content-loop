// 2026-12-03 创作者首页 /profile 的「粉丝」只出现在「净增粉丝量」里，那是近 7 日净增，不是总数。
// 总数在头像卡片 personalInfo.fansCnt；等级卡 coreUserInfo.fansNum 是同一个数。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'maitian-kuaishou-fans-'));
process.env.MAITIAN_CONFIG = path.join(dir, 'config.json');
process.env.MAITIAN_DB = path.join(dir, 'hub.db');
fs.writeFileSync(process.env.MAITIAN_CONFIG, '{}');
const { readKuaishouFans } = await import('../src/followers.mjs');
test.after(() => fs.rmSync(dir, { recursive: true, force: true }));

const doc = (nodes) => ({ querySelectorAll: () => nodes });
const vue = (data, props) => ({ __vue__: { $data: data, _props: props } });

test('粉丝总数读 personalInfo.fansCnt，不把净增粉丝量当成总数', () => {
  const page = doc([
    vue({}, { overviewData: { basicData: [{ name: '净增粉丝量', tab: 'PURE_INCREASE_FAN', sumCount: 0 }] } }),
    vue({ personalInfo: { fansCnt: 4, userName: '阿呆不废话' } }, {}),
  ]);
  assert.equal(readKuaishouFans(page), 4);
  const inPage = vm.runInNewContext(`(${readKuaishouFans.toString()})(document)`, { document: page });
  assert.equal(inPage, 4);
});

test('没有头像卡片时用等级卡的 fansNum，只有净增粉丝量则读不到', () => {
  assert.equal(readKuaishouFans(doc([
    vue({}, { userInfo: { coreUserInfo: { fansNum: 4 } } }),
  ])), 4);
  assert.equal(readKuaishouFans(doc([
    vue({}, { overviewData: { basicData: [{ name: '净增粉丝量', sumCount: 0 }] } }),
  ])), null);
});

test('粉丝数为 0 时保留 0，头像卡片优先于等级卡', () => {
  assert.equal(readKuaishouFans(doc([
    vue({ personalInfo: { fansCnt: 0 } }, {}),
  ])), 0);
  assert.equal(readKuaishouFans(doc([
    vue({}, { userInfo: { coreUserInfo: { fansNum: 9 } } }),
    vue({ personalInfo: { fansCnt: 4 } }, {}),
  ])), 4);
});
