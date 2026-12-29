# lazyExper

> **我们的目标**是让研究者连续工作一个月后，即使主 Agent 从未主动调用 lazyExper，也能打开工作台，看到一棵尽可能完整的实验树，回溯每次尝试的证据，理解当时为什么继续、放弃或改变方向。

0.6.4 开发预览版支持独立部署、HTTPS 登录和 DSH 自动采集。短期收件箱保存最近 7 天的片段，也可选择长期保存经过过滤的会话文本。可选的[独立研究 Agent](docs/RESEARCH.md)能从新归档提炼带原文引证的草稿，保留人工维护的实验树。

面向研究者和 Agent 的本地实验记忆系统。主 Agent 在实际环境中执行训练、管理代码、收集结果，按需把少量信息交给 lazyExper。工作台按工程展示实验树、时间线、笔记和报告。

在独立工作台打开「研究设置」，可切换服务器登记的模型，配置全局及工程画像、编辑 Prompt、选择归档消息试跑并恢复历史版本。[配置模型和授权范围](docs/RESEARCH.md#研究设置)

在「实验脉络」按工程回溯不同会话的提交、结果和研究决策，或使用 `lazyexper threads --project PDM --thread E1`。自动关联仅作参考，遇到编号冲突时请检查「待核实」。[关联规则和命令](docs/RESEARCH.md#跨会话实验脉络)

对于没有出现实验编号的会话，可在研究设置中开启[语义关联候选](docs/RESEARCH.md#语义关联候选)。候选核实后再归入实验时间线。

## 开发与跨设备交接

新会话先读 [AGENTS.md](AGENTS.md) 和 [当前交接记录](docs/HANDOFF.md)。可按需查阅[产品愿景](docs/VISION.md)、[架构](docs/ARCHITECTURE.md)、[设计决策](docs/DECISIONS.md)、[开发与验证](docs/DEVELOPMENT.md)和[路线图](docs/ROADMAP.md)。

## 自动采集（默认关闭）

安装 DSH 插件后，在启动 DSH 前将允许采集的会话目录映射到工程名。示例为 `export LAZYEXPER_CAPTURE='{"/home/me/pdm":"PDM"}'`。在独立工作台打开「会话收件箱」，或执行 `lazyexper inbox --project PDM` 查看。启用后片段会暂存本机并发送到所选服务，存储未加密，脱敏并不完全。只在获准的专用工作区启用。

[采集范围、离线补投与清理](docs/CAPTURE.md)

可信内网部署可用 `./lazyexper deploy --lan 私网IP --archive -d`，按[内网配对指南](docs/DEPLOY.md#内网直连与配对登录)在 WSL 运行 `lazyexper login`。

## 在 WSL2 或 Linux 上使用

远程部署请看[独立服务器与 WSL 客户端](docs/DEPLOY.md)。本机试用需 Node.js 24、npm、Python 3.11+ 和 venv。解压对应版本的服务端 ZIP，进入解压目录。源码用户可先运行 `npm ci && npm run pack:server` 在 dist 中生成 ZIP。

```sh
npm install -g ./mistaround-lazyexper-0.6.4-alpha.1.tgz
./lazyexper deploy -d --port 8080
export LAZYEXPER_SERVER=http://127.0.0.1:8080
lazyexper create --project PDM --name Baseline --request-id baseline-1
lazyexper create --project PDM --name '降低学习率' --parent E1 --change '学习率减半' --request-id lr-1
```

打开 http://127.0.0.1:8080 。首条记录自动创建工程。上述示例假设新工程从 E1 开始，实际请以返回编号为准。首次启动通过 pip 安装本机服务依赖。无需登录、Git 仓库或 SSH。无需在训练机安装任何组件。

```sh
lazyexper update --project PDM E2 --status running --job-id trial-2 --training-command 'python train.py'
printf '%s' '首轮验证结束' | lazyexper log --project PDM E2
printf '%s' '边缘偏灰可能和损失权重有关' | lazyexper remember --project PDM --experiment E2 --kind hypothesis --request-id gray-1
printf '%s' '## 结论
高光有所改善，边缘偏灰，需复测。' | lazyexper report --project PDM E2
lazyexper update --project PDM E2 --status completed --verdict unclear --conclusion '待复测'
lazyexper show --project PDM E2
printf '%s' '高光' | lazyexper recall --project PDM
```

命令、提交号、监控链接和路径均作为文本保存。工作台仅反映已提交的内容，不自动发现任务或监控进度。默认仅本地检索，可选配独立模型处理指定片段。请勿提交密钥、完整日志或训练数据。

## DSH Web

工作台可独立运行。需要 DSH 面板和 Skill 时，将单独的插件 tgz 安装到 DSH Web。先移除旧版插件，再运行以下命令。

```sh
dsh plugin --profile web add "file:$PWD/mistaround-dsh-plugin-lazyexper-0.6.4-alpha.1.tgz"
export LAZYEXPER_SERVER=http://127.0.0.1:8080
dsh web --no-open
```

在 WSL 运行记忆命令，远端操作仍交给 dsh-remote 或其他已有工具。插件默认连接本机 7380 端口。自定义端口时请在启动 DSH 前设置上述变量。

[开发计划](docs/ROADMAP.md) · [历史会话与实验补录指南](docs/HISTORY.md) · [部署与 API](docs/SERVER.md) · [研究记忆与模型配置](docs/MEMORY.md)

0.4 预览版采用本地工程目录。旧版 SSH 镜像数据保留在原数据库中，不会自动并入新工程。旧版同步、Git 和模拟工具仅保留在源码中，安装包不包含这些工具。
