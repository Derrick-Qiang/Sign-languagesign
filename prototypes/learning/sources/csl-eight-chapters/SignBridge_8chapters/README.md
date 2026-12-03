# SignBridge · 8 章情景交互交付包

## 1. 如何查看

解压整个 ZIP 文件（不要仅移动单个 HTML）。打开任一章节的 `preview.html` 即可离线查看；无需启动服务器、无需联网。HTML 默认显示白点，鼠标移入框选区域会高亮并浮出中文句子；点击可固定选中、触发事件；手机可直接点击。右侧或下方的 6 个关卡列表也可用于检查。点击“显示全部框选”查看全部编号矩形，点击“取消选中”或按 Esc 清除选择。

`hotspot_overview.jpg` 为 8 张场景的编号矩形总览，便于快速核对。它不是正式场景素材；正式原图是每章的 `scene.png`。

## 2. 章节目录

| 章节 | 主题 | HTML 预览 | Markdown | JSON |
| --- | --- | --- | --- | --- |
| 01 | 你好，日常 | [打开](chapter_01_hello_daily/preview.html) | [说明](chapter_01_hello_daily/README.md) | [坐标](chapter_01_hello_daily/hotspots.json) |
| 02 | 我的家 | [打开](chapter_02_my_home/preview.html) | [说明](chapter_02_my_home/README.md) | [坐标](chapter_02_my_home/hotspots.json) |
| 03 | 吃吃喝喝 | [打开](chapter_03_food_drinks/preview.html) | [说明](chapter_03_food_drinks/README.md) | [坐标](chapter_03_food_drinks/hotspots.json) |
| 04 | 出发吧 | [打开](chapter_04_lets_go/preview.html) | [说明](chapter_04_lets_go/README.md) | [坐标](chapter_04_lets_go/hotspots.json) |
| 05 | 购物与手机 | [打开](chapter_05_shopping_phone/preview.html) | [说明](chapter_05_shopping_phone/README.md) | [坐标](chapter_05_shopping_phone/hotspots.json) |
| 06 | 健康与运动 | [打开](chapter_06_health_sports/preview.html) | [说明](chapter_06_health_sports/README.md) | [坐标](chapter_06_health_sports/hotspots.json) |
| 07 | 校园与职场 | [打开](chapter_07_school_work/preview.html) | [说明](chapter_07_school_work/README.md) | [坐标](chapter_07_school_work/hotspots.json) |
| 08 | 朋友与心情 | [打开](chapter_08_friends_feelings/preview.html) | [说明](chapter_08_friends_feelings/README.md) | [坐标](chapter_08_friends_feelings/hotspots.json) |

每章包含 1 张完整场景 PNG、1 个 HTML、1 份 Markdown、1 个 JSON。根目录 `all_hotspots.json` 汇总全部 48 个句子和矩形，供前后端一次性导入。章节 JSON 的 `image.path` 相对于章节文件夹，汇总 JSON 的 `image.path` 相对于交付包根目录。

## 3. 坐标规范与数据接入

- 原图尺寸：1254 × 1254 px，原图未重新编码、裁剪或挖空。
- `bbox_px`：原图坐标，字段为 `x, y, width, height`；原点是原图左上角，x 向右、y 向下。
- `bbox_normalized`：上述字段分别除以图像宽或高后的比例（0～1），用于不同尺寸的等比例显示。
- `anchor_px` / `anchor_normalized`：用于绘制白点的独立锚点。点击命中以整个 `bbox` 为准，而不是白点本身。
- `sentence_id`：沿用给定的原始句子 ID；`sentence_zh`、`gloss` 原样记录，不改写数据集 Gloss。
- `level`：本章关卡顺序 1～6；`hotspot_id`：唯一前端交互编号，例如 `ch01_lv01`。
- `region_type`：人物、物品、情景或区域；`region_description`：人读的标定说明及语义注意事项。

若原图在容器中按 `contain` 展示：

```text
s = min(containerWidth / imageWidth, containerHeight / imageHeight)
renderW = imageWidth * s
renderH = imageHeight * s
offsetX = (containerWidth - renderW) / 2
offsetY = (containerHeight - renderH) / 2
left = offsetX + bbox_normalized.x * renderW
top = offsetY + bbox_normalized.y * renderH
width = bbox_normalized.width * renderW
height = bbox_normalized.height * renderH
```

若使用 `cover`，需按实际裁剪偏移重新映射；不建议在未处理坐标的情况下裁剪原图。HTML 已采用固定宽高比容器以规避这一问题。

## 4. 点击事件示例

HTML 通过原生 `CustomEvent` 向 `window` 派发选择事件。开发时可将句子 ID 交给真实的课程接口或页面路由。以下仅为接入示例，不是已实现的后端接口：

```js
window.addEventListener('signbridge:hotspot-select', (event) => {
  const { chapter, level, sentence_id, sentence_zh, gloss } = event.detail;
  console.log(chapter, level, sentence_id, sentence_zh, gloss);
  // 按 sentence_id 查询课程、手语视频或跟练数据，然后跳转学习页。
});
```

正式 App 可直接根据 JSON 生成对应的绝对定位按钮，而不必把演示 HTML 嵌入产品。HTML 在鼠标悬停、键盘聚焦或触屏点击时显示句子及高亮，点击选中只是演示，不发送网络请求。小尺寸屏幕上个别物品框可能较小，正式 UI 可提供额外的可点击列表、放大场景或在不产生重叠的前提下调整命中面积。

## 5. 当前版本范围及需确认事项

本次使用已认可的最近一版 8 张合并图片，保留原始像素；根据图中可见对象人工标定 48 个互不重叠的矩形，未拆分透明 PNG，也未生成动图。矩形是点击命中范围而非对象的精确遮罩；如未来需要镂空、局部动画或替换素材，还需另做实例分割及背景修复。

部分抽象句子依赖情景联想（例如“谢谢”关联礼盒，“对不起”关联打翻的杯子，“我没生病，我不想吃药”关联药瓶）。第二章两张相框分别对应询问人数与回答三人；画面不能独立区分问句与答句。最终显示完整中文句子并结合对应的正式手语教学内容，避免把插画本身当成手语示范。此包未包含真实视频、动作校验或后端 API。

## 6. 验证记录

- 已逐章查看编号框选总览；48 个矩形均在原图范围内，且同一章节内不相互重叠。
- 已在 Chromium 中验证 48 个热点的鼠标悬停、点击、键盘触发及 390 px 移动视口触摸点击，核对事件返回的句子 ID、Gloss 与矩形坐标；未出现 JavaScript 异常。
- 测试环境限制了 file:// 和本机 HTTP 页面导航，因此浏览器测试使用相同 HTML 内容、仅临时将原图路径换成内嵌图片数据；交付版仍采用标准相对图片路径。已另外检查交付文件的全部相对引用及原图哈希。
- 若本机浏览器有本地文件访问限制，可在解压后的根目录运行 `python -m http.server 8000`，在浏览器打开 `http://localhost:8000/` 后选择对应章节的 `preview.html`。正常本地文件模式不需要这一步。
