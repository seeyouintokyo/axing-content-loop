# 圆润卡通动效与版式（09-codex 验证版）

默认保留 `theme-v4.css + engine-v4.js` 的冲击力。除非用户明确要求安静、柔和，否则不要改成只有淡入上浮的弱化版。

## 1. 入场必须分层

给元素显式加类，不要让大多数元素落入默认 `soft`：

| 元素 | 类 | 效果 |
|---|---|---|
| 大标题、大数字、核心结论 | `big` / `huge` / `mega` | slam：2.4 倍砸入、短暂模糊、衰减回弹 |
| 列表、聊天气泡、对比条 | `row` | 左右交替甩入，带回弹 |
| 截图卡、终端、文档、网格卡 | `card` | 从下方弹起，带轻微旋转落位 |
| 节点、标签、印章 | `chip` | 2 倍弹出，带角度回弹 |
| 辅助线、次要说明 | 不加上述类 | soft，避免全屏都在抢戏 |

相邻列表项间隔约 0.08–0.12 秒；需要快速铺满的网格可缩到 0.02–0.04 秒。必须保证镜头结束前所有关键元素已完整落位，不让观众看到半屏空格。

## 2. 入场后加一层常驻微动

在 `scenes.js` 的 `TICK(t, scene, jobs)` 中实现；等入场结束 0.4–0.5 秒后再启动。幅度要小，避免画面发晕：

```js
const st = document.getElementById('stampA');
if (st && t > S(25.6) + 0.5)
  st.style.transform = `rotate(${(Math.sin(t * 2.3) * 3).toFixed(2)}deg)`;

const pill = document.getElementById('pillA');
if (pill && t > S(58.5) + 0.4)
  pill.style.transform = `translateY(${(Math.sin(t * 2.1) * 6).toFixed(2)}px)`;

const key = document.getElementById('neq');
if (key && t > S(6.05) + 0.4)
  key.style.transform = `scale(${(1 + 0.018 * Math.sin(t * 3.1)).toFixed(4)})`;
```

时间换成当前镜头实际源片时间。一个镜头最多突出 1–2 个常驻微动对象。

## 3. 图形和数据要真的动起来

不要只让整张卡片入场：

- 对比条在 `TICK` 中从 0 长到目标宽度，两条错开 0.2–0.35 秒。
- 流程节点依次出现；异常节点后变红、打叉，后续节点降级为灰色。
- 终端逐行输出；容器设 `min-height`，避免文字增加时窗口跳高。
- 照片序列通过 `TICK` 换帧，并把 `img.decode()` 放进 `jobs`。

## 4. 奶油黄卡片规范

```css
:root {
  --ink: #111111;
  --paper: #FFF6BB;
  --red: #FF0808;
  --yellow: #FFE36E;
  --card: #FFF7CA;
  --fill: #EFDFA9;
  --fill2: #F8EFCD;
}
```

卡片不要用纯白 `#fff`。正文占位条用 `#E4D29E` / `#F0E3B6`，与背景拉开层次。红底上的字用白色；普通强调词用 `#FF0808`。

## 5. 避免引擎覆盖定位

`engine-v4.js` 会重写元素的 `transform`。需要水平居中的元素，不要依赖自身的 `translateX(-50%)`，否则入场后会偏心：

```html
<div style="position:absolute;left:0;right:0;top:400px;text-align:center">
  <div class="timer card" style="position:relative;margin:0 auto" data-t="17.24">…</div>
</div>
```

常驻微动也要作用于没有关键定位 transform 的元素，或把定位放到外层。

## 6. 素材的叙事分工

- 讲用户痛点、抽象现象、失败过程：优先用 HTML/CSS 画收藏夹、流程线、终端、文档缺口、评论区、倒计时，不拿产品截图当比喻。
- 讲自己的产品、服务、成果：再用真实课程界面、现场照片、群聊和回放缩略图作证明。
- 卡片标签写观众能理解的事实，如「往期现场」「课程原稿」；禁止写「照片动效」「素材展示」等制作术语。
- 截图上屏前裁掉烧录字幕、水印和无关大字；同一张大截图可裁成多个真实缩略图，但不能编造没做过的功能。

## 7. 样帧验收

至少检查：每个镜头的中点和结束前 0.2 秒，另抽开头、转场和结尾。

- 没有只剩标题或大片无意义空白的镜头。
- 没有文字叠字、出界、被头像遮挡；红底白字完整可见。
- 卡片不是纯白，且与奶油黄背景仍能分清边界。
- 网格和列表在镜头结束前已铺满。
- 人物、字幕、截图三者的层级清楚。

完整实现参考：`制作/09-codex线上工作坊/v3/page.html`、`scenes.js`。通用组件样式见 `template/cartoon-components.css`。
