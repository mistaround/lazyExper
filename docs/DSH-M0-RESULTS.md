# M0 验证记录

## 环境与复现

Linux x64，Node.js 24.22.3，DSH Web 0.3.0-rc.4，pnpm 11.25.0。插件通过宿主提供的 React 和 Cordis 接口运行。未使用独立 SDK。只在临时 HOME 和 DSH_HOME 中加载，未修改宿主源码。

在已装好该版本 DSH、pnpm 和 Python 的开发机，从仓库根目录执行以下命令。建议在独立测试账号运行。以下是 Web profile，桌面版尚未验证。

```sh
npm ci
npm run build
npm test
dsh plugin --profile web add "link:$PWD/adapters/dsh"
dsh web --no-open
```

使用终端给出的本机入口，关闭首次启动提示，打开 Experiments。链接安装依赖当前目录，卸载前保留仓库。修改组件后重新构建，停止并重启 Web，再刷新页面。修改清单或 Cordis patch 时先移除再重新添加。

```sh
dsh plugin --profile web remove @mistaround/dsh-plugin-lazyexper
```

云端没有预装 DSH。测试用临时 npm 目录安装了 @deepseek-ai/dsh@0.3.0-rc.4，使用 legacy-peer-deps 后补装了包声明的缺失必需 peer 依赖。该环境仅用于验证 Web 插件。宿主提示无法创建默认工作区，未配置模型或执行训练。

## 能力记录

| 能力 | 实现与依据 | 结果 |
| --- | --- | --- |
| 注册 | dsh.bundle.patch 和 cordis.patch.yml 插入宿主插件，dsh.client 声明 Web 模块 | 仅 link 安装时曾被识别为普通依赖。补充 bundle 并重装后侧栏出现 Experiments |
| 面板 | 参考官方 packages/client/ui-plugin-manager/src/client/index.ts，sidebar.panellist 的 id 与 main 的 key 相同 | Web 宿主已渲染四个节点 |
| 读取 | ctx.webServer.register 注册 exact 资源，保留默认鉴权，仅返回打包目录下的 tree.json | 从 DSH 成功读取。直接读取固定文件，省去模拟 CLI 子进程。真实 CLI 尚未验证 |
| 项目上下文 | 明示演示项目 | 双目录切换未验证，未读取真实项目 |
| 右侧栏、卡片、对话注入 | 后续探索 | 未验证 |

## M1 建议

保留原生面板与独立树组件。先让 Python CLI 在临时项目里生成同一份 JSON，再将宿主读取替换为受限查询。接入真实实验前验证工作区权限和切换行为，切换时取消旧请求并清空选择。当前布局仅针对四节点示例，差异按单层标量比较，长分支、跨层连线与嵌套配置需另做测试。

## 实测结果

![DSH Web 中选中 E4 并展开权重来源](dsh-m0.png)

- `npm test` 通过 5 项。覆盖祖先路径、配置增删、环、缺失父节点和临时目录中资源缺失、内容更新与注册清理。
- `python3 tests/browser.py` 在独立页面通过。DSH Web 也用同一 exercise 函数验证。初始四节点三实线，选 E3 再选 E4，只有 augment 变化。展开后显示 E3 权重引用，收起后主路径不变。
- 浏览器拦截刷新响应，把 E2 名称替换成带 HTML 标签的文本，验证按字面显示。再次拦截并返回损坏的 JSON，出现重试提示。取消拦截后重试恢复四节点。该测试使用合成响应，文件读取另有适配器测试。
- 在首次启动提示选择 Continue，关闭 Get started 即可试用，无需提供 API Key。切换到 Plugins 后再打开 Experiments，刷新整个宿主页面后仍只有一个入口，四节点可见。未单独验证运行时插件热更新。
- 卸载后重启 DSH，确认 Plugins 仍可见，Experiments 入口及启动模块均已消失。已停止测试服务。
