# lazyExper

> **我们的目标**是让研究者连续工作一个月后，即使主 Agent 从未主动调用 lazyExper，也能打开工作台，看到一棵尽可能完整的实验树，回溯每次尝试的证据，理解当时为什么继续、放弃或改变方向。

0.5 实现第一步，按授权自动保存 DSH 会话片段，服务恢复后补投。会话片段保存在独立收件箱，尚不会自动生成实验树或长期结论。

面向研究者和 Agent 的本地实验记忆系统。主 Agent 在实际环境中执行训练、管理代码、收集结果，按需把少量信息交给 lazyExper。工作台按工程展示实验树、时间线、笔记和报告。

## 自动采集（默认关闭）

安装 DSH 插件后，在启动 DSH 前将允许采集的会话目录映射到工程名。示例为 `export LAZYEXPER_CAPTURE='{"/home/me/pdm":"PDM"}'`。在独立工作台打开「会话收件箱」，或执行 `lazyexper inbox --project PDM` 查看。启用后可见对话片段会以明文写入本机，脱敏并不完全。只在获准的专用工作区启用。

[采集范围、离线补投与清理](docs/CAPTURE.md)

## 在 WSL2 或 Linux 上使用

准备 Node.js、npm、Python 3.11+ 和 venv。下载预发布的 tgz 后，在文件所在目录执行以下命令。

```sh
npm install -g ./mistaround-dsh-plugin-lazyexper-0.5.0-alpha.1.tgz
lazyexper deploy -d --port 8080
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

工作台可独立运行。需要 DSH 面板和 Skill 时，将同一个 tgz 安装到 DSH Web。先移除旧版插件，再运行以下命令。

```sh
dsh plugin --profile web add "file:$PWD/mistaround-dsh-plugin-lazyexper-0.5.0-alpha.1.tgz"
export LAZYEXPER_SERVER=http://127.0.0.1:8080
dsh web --no-open
```

在 WSL 运行记忆命令，远端操作仍交给 dsh-remote 或其他已有工具。插件默认连接本机 7380 端口。自定义端口时请在启动 DSH 前设置上述变量。

[开发计划](docs/ROADMAP.md) · [历史会话与实验补录指南](docs/HISTORY.md) · [部署与 API](docs/SERVER.md) · [研究记忆与模型配置](docs/MEMORY.md)

0.4 预览版采用本地工程目录。旧版 SSH 镜像数据保留在原数据库中，不会自动并入新工程。旧版同步、Git 和模拟工具仅保留在源码中，安装包不包含这些工具。
