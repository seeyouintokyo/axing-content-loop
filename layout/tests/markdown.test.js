import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseInline, plainText, fixPunct } from '../src/inline.js';
import { parseMarkdown } from '../src/markdown.js';

const types = (doc) => doc.blocks.map((b) => b.type);

test('第一个一级标题当文章标题，后面的一级标题降成二级', () => {
  const doc = parseMarkdown('# 文章标题\n\n正文\n\n# 第二章');
  assert.equal(doc.title, '文章标题');
  assert.deepEqual(types(doc), ['paragraph', 'heading']);
  assert.equal(doc.blocks[1].level, 2);
});

test('列表被图片隔开，编号沿用原文，不从 1 重来', () => {
  const doc = parseMarkdown('1. 第一步\n2. 第二步\n\n![](a.png)\n\n3. 第三步\n4. 第四步');
  assert.deepEqual(types(doc), ['list', 'image', 'list']);
  assert.deepEqual(doc.blocks[0].items.map((i) => i.num), [1, 2]);
  assert.deepEqual(doc.blocks[2].items.map((i) => i.num), [3, 4]);
});

test('原文编号全是 1. 时按顺序重排', () => {
  const doc = parseMarkdown('1. 甲\n1. 乙\n1. 丙');
  assert.deepEqual(doc.blocks[0].items.map((i) => i.num), [1, 2, 3]);
  assert.equal(doc.blocks[0].renumbered, true);
});

test('列表项之间空一行仍是同一个列表；嵌套一层', () => {
  const doc = parseMarkdown('- 甲\n  - 甲一\n\n- 乙\n接着写的一行');
  assert.equal(doc.blocks.length, 1);
  const [a, b] = doc.blocks[0].items;
  assert.equal(a.children[0].text, '甲一');
  assert.equal(b.text, '乙\n接着写的一行');
});

test('代码块带标签，表格带对齐，引用和提示框', () => {
  const md = '```Prompt\n帮我排版\n  缩进保留\n```\n\n| 名字 | 数量 |\n|:---:|---:|\n| 甲 | 1 |\n\n> 普通引用\n\n> [!TIP] 小提示\n> 内容';
  const [code, table, quote, callout] = parseMarkdown(md).blocks;
  assert.equal(code.lang, 'Prompt');
  assert.equal(code.text, '帮我排版\n  缩进保留');
  assert.deepEqual(table.align, ['center', 'right']);
  assert.deepEqual(table.rows, [['甲', '1']]);
  assert.equal(quote.type, 'quote');
  assert.equal(callout.label, '小技巧');
  assert.equal(callout.title, '小提示');
});

test('图片段落、并排图片、待补素材、分隔线、front matter', () => {
  const doc = parseMarkdown('---\ntitle: x\n---\n![图一](a.png) ![图二](b.png)\n\n[[待补：开头放演示视频]]\n\n---\n\n## C# 入门');
  assert.deepEqual(types(doc), ['images', 'placeholder', 'hr', 'heading']);
  assert.equal(doc.blocks[1].text, '开头放演示视频');
  assert.equal(doc.blocks[3].text, 'C# 入门');
});

test('行内：加粗、斜体、代码、高亮、下划线、链接、转义', () => {
  const nodes = parseInline('**粗** *斜* `a*b` ==亮== ++线++ [字](https://x.com) \\*不是斜体\\* snake_case_name');
  assert.deepEqual(nodes.filter((n) => n.t !== 'text').map((n) => n.t), ['strong', 'em', 'code', 'mark', 'u', 'link']);
  assert.match(plainText(nodes), /\*不是斜体\* snake_case_name$/);
});

test('中文标点：中文后的半角标点改全角，直引号改弯引号', () => {
  const ctx = { q: 0, fixes: 0 };
  assert.equal(fixPunct('你好,世界!他说"行"。it\'s 10:30,Markdown,直接 https://a.com', ctx), '你好，世界！他说“行”。it’s 10:30,Markdown，直接 https://a.com');
  assert.equal(ctx.fixes, 6);
});
