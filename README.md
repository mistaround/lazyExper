# lazyExper

在 DeepSeek Harness 中浏览实验树，从一个基线派生多组实验，查看配置、失败记录、模拟指标和报告。Python CLI 独立运行，使用 Git 和 SQLite。

![DSH 模拟实验室](docs/simulation.png)

## WSL 与远端服务器

见 [多服务器设置与 SSH 验证](docs/REMOTE.md)。配置 LAZYEXPER_FLEET 后，DSH 读取各台机器的独立账本，显示跨机实验树和离线状态。使用 dsh-remote 的用户可通过 [LAZYEXPER_WORKSPACES](docs/REMOTE.md) 让实验面板跟随当前会话。默认演示流程如下。

## 三分钟体验

在仓库根目录使用 Node.js 24、npm 和 Python 3.10+。

```sh
npm ci
npm run build
python3 -m http.server 8155 --bind 127.0.0.1 --directory dist
```

浏览器打开本机 8155 端口。也可以在构建后按 [DSH 安装步骤](docs/DSH-M0-RESULTS.md) 加载同一界面。

1. 选择 E4，勾选「权重来源」。E1 → E2 → E4 是主路径。虚线标记 E3 提供的权重引用。切换参考实验到 E1，可同时看到学习率和增强开关的变化。
2. 打开「运行」，检查 E4-R1 的失败原因和 E4-R2 的模拟产物。
3. 打开「消融」，预览并创建三个学习率实验。新节点默认待运行。
4. 在新节点依次点击「模拟失败」「模拟重试」，进入「报告」填写结论，生成 Markdown 并下载或复制给 Agent。

![消融实验与重试报告](docs/sweep.png)

页面读取 JSON 快照，交互只修改当前面板的内存。关闭或重新加载会清空修改，请先下载报告。示例准确率由固定公式生成，失败为主动注入。权重和 SwanLab 地址是演示引用，不会下载模型、联网提交或调用训练脚本。

## 可持久化的 CLI

在有提交的 Git 仓库中运行。将 LX 改为脚本的绝对路径。以下示例使用已有的平面 JSON 配置，例如 `{"lr":0.001,"augment":false}`。首次试用建议直接运行下方的隔离演示。

```sh
LX=/path/to/lazyExper/lazyexper.py
python3 "$LX" init
python3 "$LX" create --name Baseline --config train.json --request-id base
python3 "$LX" fork E1 --set lr=0.0005 --set lr=0.002 --dry-run
python3 "$LX" fork E1 --set lr=0.0005 --set lr=0.002 --request-id sweep
python3 "$LX" fork E2 --name Augment --set augment=true --weights E3
python3 "$LX" show E4
python3 "$LX" diff E2 E4
python3 "$LX" run E4 --fail
python3 "$LX" log E4 "检查数据后重试"
python3 "$LX" run E4
python3 "$LX" compare E2 E4
python3 "$LX" attach E4 "outputs/checkpoint.pt"
python3 "$LX" conclude E4 "模拟结果，等待真实训练"
python3 "$LX" report E4
python3 "$LX" tree --json
```

- 示例假定空项目。Agent 应使用返回的 ID。命令默认只输出一个 JSON 对象。模拟失败有意返回非零退出码，同时保留运行记录。重复报告追加版本。
- 数据存入 Git 公共目录下的 lazyexper/，同仓库多个 worktree 共享。create 冻结 HEAD，拒绝已跟踪的未提交改动。配置另存于 SQLite，不收录其他未跟踪文件。
- fork 默认只登记。附加 `--worktree /absolute/output` 会从冻结提交真实创建分离 HEAD 的 Git 工作区。配置覆盖保存在账本中，不改工作区文件。不启动任务。先用 `--dry-run` 检查。文件系统与 SQLite 不共享事务，若 Git 中途失败，请用 `git worktree list` 核对已创建目录。
- 导出会包含配置、备注、路径与链接，分享前请检查敏感信息。如需在独立页面查看自己的快照，将 tree 命令结果导出到构建后的 dist/lazyexper/tree.json，然后刷新。DSH 使用 adapters/dsh/tree.json。重新构建会用示例覆盖这两个副本。

## 可复现演示与测试

```sh
python3 examples/simulate.py
python3 -m unittest discover -s tests
npm test
npm run build
python3 tests/browser.py
```

模拟脚本在临时 Git 仓库调用 CLI，输出四节点 JSON 后释放临时数据。tests/browser.py 使用 Python Playwright 和系统 Chromium。测试用例会在临时仓库检查工作区派生、历史提交、重复请求与失败恢复。

[开发路线](docs/ROADMAP.md) · [M0 任务书](docs/DSH-M0.md) · [原始宿主验证](docs/DSH-M0-RESULTS.md)

[DSH Agent 操作指南](adapters/dsh/skills/lazyexper/SKILL.md) 可直接交给本地 Agent 阅读。当前插件只注册面板和数据路由，未自动安装这份 Skill。

## 分发 DSH 插件

在根目录执行 `npm ci`、`npm test`、`npm run pack:dsh`。生成的 dist/mistaround-dsh-plugin-lazyexper-0.1.0-alpha.2.tgz 可直接交给其他 DSH Web 用户，按[插件说明](adapters/dsh/README.md)安装。无需先发布到 npm。包中不含 Python CLI、用户数据库或本地导出副本。发布前请检查 examples/tree.json 只含演示数据。

GitHub Packages 的包名为 `@mistaround/dsh-plugin-lazyexper`，预览通道为 next。使用仓库源安装时需要配置 @mistaround 对应的 https://npm.pkg.github.com 并使用具有 read:packages 权限的 GitHub 凭据。也可以直接从 [GitHub Releases](https://github.com/mistaround/lazyExper/releases) 下载 .tgz，用上面的本地包方式安装。源码目录保留 private 标记，打包命令在临时目录生成可发布的清单。
