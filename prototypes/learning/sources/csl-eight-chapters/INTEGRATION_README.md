# SignBridge - 8章旅程整合版

## 使用方法

直接使用浏览器打开 `SignBridge_Journey_8Chapters.html`。8张场景图与48个交互配置已内嵌，无需额外图片文件即可浏览旅程和热点。

## 文件与对接

- `SignBridge_Journey_8Chapters.html`：完整 iOS 风格交互原型。
- `SignBridge_8chapters/`：上一版原始8章素材、48个热点的 Markdown、JSON 和独立 HTML 预览，原样保留。
- 旅程首页8章，点击进入6个热点。悬停显示对应表达，点击打开教学底部弹窗。框选开关用于调试。
- 热点选择事件：`window.addEventListener('signbridge:hotspot-select', e => console.log(e.detail))`。detail 包含 chapter、level、sentence_id、sentence_zh、gloss、hotspot_id、bbox_normalized。
- 完整的像素、归一化坐标及锚点仍在原始 all_hotspots.json 中。集成页面使用等比例正方形图像，不裁剪热点坐标。

## 边界与验证

- 8张原图保存在章节文件夹；HTML 内嵌同尺寸 WebP 压缩版本。
- 原版演示咖啡馆及点单逻辑已移除。新版使用独立本地进度键 signbridge-8chapters-v1，避免旧版关卡下标误匹配。
- 15个句子的原有签者索引与 Gloss 一致并保留；其余33个未提供对应视频索引，界面明确提示待接入。原有动画、3D 动作及反馈为示意，并非经验证的手语教学动作。真实识别服务及视频资源需按实际部署接入。
- Chromium 测试：8章48个热点、中文及 Gloss 一致、三语言切换、手语库48条、学习/理解测试返回流程以及390×844触屏视口通过；未在真实 iPhone/Safari 或后端服务环境验证。测试环境阻止直接 file:// 导航，采用同一 HTML 内容注入浏览器验证。
