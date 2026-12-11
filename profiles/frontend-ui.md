# Profile: 前端 UI 与交互（React / Vue / Web 页面）

静态 HTML/CSS 项目按页面能力验证导航、布局与响应式。类型检查、构建和请求状态按仓库实际工具与交互选用，并在报告中标明不适用项。

## 必检清单
1. **构建、类型与契约一致**：`tsc --noEmit`、`eslint`、`npm run build` 零错误；核对前端枚举/字段名/错误码与后端接口契约严格一致，API 调用走统一请求封装而非裸写散落 `fetch`。
2. **关键路径 E2E（Playwright）**：覆盖完整用户闭环与刷新持久化，不只测组件能挂载。
3. **四态完整与并发防重**：必须覆盖 **空态、加载态（防双击重复提交）、接口 4xx/5xx 报错态、超时断网态**，严禁白屏或永久 loading。
4. **零未预期异常**：全程监听 `pageerror`、`console.error` 及非预期失败网络请求，出现即判失败。
5. **输入边界与响应式**：超长文本截断/换行、XSS 特殊字符安全渲染、键盘提交；在桌面（`1280x800`）与移动（`390x844`）视口核查关键按钮无遮挡且可点击。
6. **反偷懒项**：禁止用固定 `waitForTimeout` 掩盖竞态；失败用例必须保留截图或 trace。

## 常用命令
按仓库已安装的依赖和已审阅的 scripts 选择对应命令。缺少工具时记录待安装项。

- `npm run lint` 和 `./node_modules/.bin/tsc --noEmit` 分别执行
- `./node_modules/.bin/vitest run`（或 `npm test`）
- `./node_modules/.bin/playwright test --reporter=list`
