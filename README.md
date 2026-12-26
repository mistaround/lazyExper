# lazyExper

让 Agent 在实际工程里记录实验，研究者在 DSH Web 查看派生路径、关键改动、过程和报告。训练配置和曲线留在外部监控平台。实验树使用真实账本，未初始化时显示指引。

![DSH 读取两台测试主机上的实验记录](docs/project-tabs.png)

## 独立工作台与 WSL 本地同步

[v0.3 服务部署和迁移指南](docs/SERVER.md) · [工作台截图](docs/server.png)

升级远端脚本后，在源码目录运行 `npm ci && npm run build`，使用虚拟环境安装 `requirements-server.txt`，再执行 `python -m server serve --config "$HOME/.config/lazyexper/fleet.json"`。打开 http://127.0.0.1:7380 。DSH 可设置 LAZYEXPER_SERVER 指向此地址。

网页与 DSH 直接读本地 SQLite，远端按变更序号异步更新。首次同步后可离线查看报告、检索笔记和回溯父链。实验状态和报告仍由原工程的 CLI 写入。

[研究记忆指南](docs/MEMORY.md) · [侧栏截图](docs/memory.png)

DSH Agent 可通过 remember 把观察、评价、假设和下一步计划关联到实验，用 recall 检索证据。默认仅使用本机数据库，可选配独立模型提炼笔记和回答问题。用 `npm run pack:server` 构建包含 DSH 插件的离线前端包。

## 在 DSH 中使用

按[插件安装说明](adapters/dsh/README.md)安装。WSL 通过 SSH 管理算力设备时，按[远端指南](docs/REMOTE.md)在每台机器部署同版本脚本并配置项目。使用 dsh-remote 时设置 LAZYEXPER_WORKSPACES。无需共享盘。

插件注册 [lazyexper Skill](adapters/dsh/skills/lazyexper/SKILL.md)。例如在打开的远端项目会话中告诉 Agent

> 使用 lazyexper，先确认远端主机和仓库。初始化这个项目，把当前提交登记为基线。从它派生一个学习率减半的实验，只登记，不开 worktree，不启动训练。

面板可搜索、查看时间线、下载报告、复制上下文和打开实验监控网址。页面可见时约每 30 秒刷新。写入需要 Agent 或人工调用 CLI，插件不会监听训练进程或自动采集对话。旧版 run 只生成模拟结果。

## 工程与自动记录

一个工程一张实验树，可有多个基线。顶部 Tab 和 DSH 侧栏只切换工程。独立 SSH 模式以一份 fleet 配置为一个工程，跟随模式按 DSH 工作区选择。同一工程的历史记录都在同一张画布中，不按旧账本或标签再分层。可拖动画布、缩放或一键定位当前实验。

插件向 DSH 注册模型和用户均可调用的 lazyexper Skill。它会引导 Agent 在已初始化的项目中，随起实验、提交任务、续训和进度查询记录信息。模型自行选择 Skill，未调用时可以明确说“使用 lazyexper”。需要团队统一使用时，可把下列约定加入项目的 Agent 指南。

> 在本工程启动、提交、续训或跟进实验时使用 lazyexper。启动前确认父实验并登记，提交后记录任务 ID 和状态，看到关键结果时更新进度、监控地址与产物。反馈实验 ID 和最后确认的状态，记录失败不得重复提交训练。

插件没有常驻采集进程，外部终端运行的任务和无人跟进的后台变化不会自动写入。远程使用时同步更新目标机 lazyexper.py。

## Agent 命令示例

在已有提交的目标 Git 仓库中执行。以下假定首次登记，实际使用时读取 JSON 返回的 ID。后半段只在确认训练状态和观察结果后按实填写。

```sh
LX="$HOME/.local/share/lazyexper/lazyexper.py"
python3 "$LX" init
python3 "$LX" create --name Baseline --config-path configs/train.yaml --request-id base-01
python3 "$LX" fork E1 --name "低学习率" --change "学习率减半" --request-id trial-01
python3 "$LX" update E2 --capture-git --training-command "python train.py" --output-dir /data/results
python3 "$LX" update E2 --status queued --job-id "job-123"
python3 "$LX" update E2 --status running --tracking-url "http://localhost:6006/#scalars"
python3 "$LX" log E2 "检查高光区域的颜色"
python3 "$LX" update E2 --status completed
python3 "$LX" conclude E2 "样本不足，需要复核" --verdict unclear
python3 "$LX" report E2 --file report.md
python3 "$LX" search "高光"
python3 "$LX" context E2
```

- 用 `--tracking-url` 保存一个 HTTP(S) 监控网址，可指向 TensorBoard、W&B、SwanLab 或自建页面。旧 `--swanlab-url` 和 swanlab_url 数据仍可读取。插件只保存网址，浏览器点击后打开。localhost 指浏览器所在机器，远端服务请使用可访问地址或已有端口转发。优先使用 HTTPS。用 `--checkpoint` 或 attach 记录路径。命令和链接请先移除凭据。可重复指定 --tag 和 --change，更新时替换对应列表。
- 默认只记录 HEAD 和引用，不读取配置文件内容。create --parent E1 在父节点下登记当前 HEAD，fork E1 继承父节点提交，在实际训练目录执行 update --capture-git 刷新。未提交的修改不会随 HEAD 保存。
- 已有实验用 register E3 --parent E1 改挂父节点，或 register E3 --root 设为根节点，原有子树跟随，禁止覆盖跨机来源。
- report 不传文件时生成摘要，传 `--file -` 从标准输入读 Markdown。每次追加版本。archive 可用 --restore 恢复，search --all 包含归档记录。context 返回当前机器的祖先路径、最近事件及最新报告，跨机来源见 origin。
- 数据保存在 Git 公共目录下的 lazyexper/ledger.sqlite，同一仓库的 worktree 共享。仅保存必要笔记与报告，避免写入整份训练日志。

## 独立模拟演示

在仓库根目录使用 Node.js 24、npm 和 Python 3.10+。

```sh
npm ci
npm run build
python3 -m http.server 8155 --bind 127.0.0.1 --directory dist
```

浏览器打开本机 8155 端口。此演示和 DSH 插件分开运行。

1. 选择 E4，勾选「权重来源」。E1 → E2 → E4 是主路径。虚线标记 E3 提供的权重引用。切换参考实验到 E1，可同时看到学习率和增强开关的变化。
2. 打开「运行」，检查 E4-R1 的失败原因和 E4-R2 的模拟产物。
3. 打开「消融」，预览并创建三个学习率实验。新节点默认待运行。
4. 在新节点依次点击「模拟失败」「模拟重试」，进入「报告」填写结论，生成 Markdown 并下载或复制给 Agent。

![消融实验与重试报告](docs/sweep.png)

页面读取 JSON 快照，交互只修改当前面板的内存。关闭或重新加载会清空修改，请先下载报告。示例准确率由固定公式生成，失败为主动注入。权重和 SwanLab 地址是演示引用，不会下载模型、联网提交或调用训练脚本。

旧版 CLI 仍支持 --config 加载平面 JSON、--set 批量派生和 diff。使用 fork --worktree 会真实创建分离 HEAD 的工作区，请先 --dry-run。导出 tree 包含完整历史，分享前请检查敏感信息。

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

## 分发 DSH 插件

在根目录执行 `npm ci`、`npm test`、`npm run pack:dsh`。生成的 dist/mistaround-dsh-plugin-lazyexper-0.3.1-alpha.1.tgz 可直接交给其他 DSH Web 用户，按[插件说明](adapters/dsh/README.md)安装。无需先发布到 npm。包中包含 Python CLI 和 Skill，不包含用户数据库或演示快照。

GitHub Packages 的包名为 `@mistaround/dsh-plugin-lazyexper`，预览通道为 next。使用仓库源安装时需要配置 @mistaround 对应的 https://npm.pkg.github.com 并使用具有 read:packages 权限的 GitHub 凭据。也可以直接从 [GitHub Releases](https://github.com/mistaround/lazyExper/releases) 下载 .tgz，用上面的本地包方式安装。源码目录保留 private 标记，打包命令在临时目录生成可发布的清单。
