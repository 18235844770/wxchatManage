# GroupInsight UI 1.0 开发交付包

本地优先、无 AI 的微信群聊分析桌面端。基于已确认的紫蓝轻玻璃拟态概念重新绘制，统一 10 个一级导航、1 个群聊详情二级页面。设计基准 1920×1080 CSS px。

## 目录与使用
- `design/`：11 个页面 PNG 及 1 张组件状态规范图，浏览器实际渲染，非放大原图。
- `reference/`：此前确认的 11 张概念图，仅作视觉参考；发生冲突以 design 和实施方案为准。
- `assets/`：独立矢量图标、Logo、波浪装饰、匿名头像占位，附透明 PNG 和 Windows ICO；manifest.json 列出资源及 PNG 尺寸。
- `src/`：HTML/CSS 高保真静态原型，可查看页面布局、组件结构、颜色与 SVG 示例图表；tokens.json 为设计变量。打开 index.html 或在解压目录运行 `python -m http.server 8080` 后访问 `http://localhost:8080`。
- `preview.jpg`：页面缩略总览。

## 设计规范
侧栏 264px，内容边距32px，卡片间距14px，卡片圆角16px，控件圆角8px。标题29px，卡片标题19px，正文15px，辅助文字12px。字体使用系统微软雅黑 / Noto Sans CJK SC / sans-serif，不分发字体。主色 #7958EF，成功 #0A9367，警告 #E99A34，危险 #D84C66。图标 SVG 24×24，PNG 96×96；SVG 使用 currentColor，可用 CSS mask 染色或内联。PNG 是紫色回退资源。Logo 采用重绘矢量；头像为匿名占位，不代表真实成员。背景与卡片装饰使用独立 SVG；不要把整个卡片、表格或图表当切图。

## 开发映射
Vue3 + TypeScript + Element Plus + ECharts。建议拆分 AppShell、SideNav、PageHeader、ScopeToolbar、MetricCard、ChartPanel、DataTable、StatusTag、EmptyState、SyncIndicator、FilterBar、RuleEditor。所有数据来自本地 FastAPI；图表重新绑定真实指标，不读取原型 SVG 的静态样例数值。导航路由对应 src 文件名；群聊详情实际使用 /groups/:id。输入、切换、导出、同步、删除须绑定业务接口，原型仅支持导航和原生表单状态，不执行真实业务操作。微信接入仅使用授权数据；成员互动仅使用明确引用、回复、@ 等可观察事件，不推断私聊、身份属性或关系亲密度。导出默认本地，支持匿名化。删除操作需确认范围并同步清理衍生统计。

## 状态与验收
每页应覆盖加载、空、错误、未授权、部分数据、离线六类状态；参考 components.html 和设计图12。部分数据需显示覆盖时间；无分母时显示 — 而非零。错误应保留历史数据并提供重试。页面中的示例指标仅用于视觉，不作为统计正确性的测试数据。表格应支持分页/虚拟滚动、长文本省略和详情查看；缩窄窗口时允许内容区滚动，需进一步测试 1440×900、125%/150% DPI。不得增加 AI 模块、模型配置、语义分析、云端发送等超出需求的能力。

## 验证边界
12 张设计图已使用 Chromium 渲染检查画布尺寸；没有进行真实微信连接、Vue/Electron 集成、业务交互测试或完整可访问性审计。此交付为可用于开发的高保真静态视觉基线与资源包，不是 Figma 可编辑文件或可发布的完整应用。原参考图中的部分 AI 推断、邮件发送等功能已移除或改为明确的规则统计。所有头像、消息、群名和数值均为演示。
