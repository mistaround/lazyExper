# lazyExper

让 Agent 在实际工程里记录实验，研究者在 DSH Web 查看派生路径、关键改动、过程和报告。训练配置和曲线留在 SwanLab。实验树使用真实账本，未初始化时显示指引。

![DSH 读取两台测试主机上的实验记录](docs/agent-first.png)

## 在 DSH 中使用

按[插件安装说明](adapters/dsh/README.md)安装。WSL 通过 SSH 管理算力设备时，按[远端指南](docs/REMOTE.md)在每台机器部署同版本脚本并配置项目。使用 dsh-remote 时设置 LAZYEXPER_WORKSPACES。无需共享盘。

插件注册 [lazyexper Skill](adapters/dsh/skills/lazyexper/SKILL.md)。例如在打开的远端项目会话中告诉 Agent

> 使用 lazyexper，先确认远端主机和仓库。初始化这个项目，把当前提交登记为基线。从它派生一个学习率减半的实验，只登记，不开 worktree，不启动训练。

面板可搜索、查看时间线、下载报告、复制上下文和打开 SwanLab。页面可见时约每 30 秒刷新。写入需要 Agent 或人工调用 CLI，插件不会监听训练进程或自动采集对话。旧版 run 只生成模拟结果。

## Agent 命令示例

在已有提交的目标 Git 仓库中执行。以下假定首次登记，实际使用时读取 JSON 返回的 ID。后半段只在确认训练状态和观察结果后按实填写。

```sh
LX="$HOME/.local/share/lazyexper/lazyexper.py"
python3 "$LX" init
python3 "$LX" create --name Baseline --config-path configs/train.yaml --request-id base-01
python3 "$LX" fork E1 --name "低学习率" --change "学习率减半" --request-id trial-01
python3 "$LX" update E2 --capture-git --training-command "python train.py" --output-dir /data/results --status running
python3 "$LX" log E2 "检查高光区域的颜色"
python3 "$LX" update E2 --status completed
python3 "$LX" conclude E2 "样本不足，需要复核" --verdict unclear
python3 "$LX" report E2 --file report.md
python3 "$LX" search "高光"
python3 "$LX" context E2
```

- 用 update 的 `--swanlab-url` 保存 HTTPS 链接，用 `--checkpoint` 或 attach 记录路径。命令和链接请先移除凭据。可重复指定 --tag 和 --change，更新时替换对应列表。
- 默认只记录 HEAD 和引用，不读取配置文件内容。子实验初始提交来自父节点，在实际训练目录执行 update --capture-git 刷新。未提交的修改不会随 HEAD 保存。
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

在根目录执行 `npm ci`、`npm test`、`npm run pack:dsh`。生成的 dist/mistaround-dsh-plugin-lazyexper-0.2.0-alpha.1.tgz 可直接交给其他 DSH Web 用户，按[插件说明](adapters/dsh/README.md)安装。无需先发布到 npm。包中包含 Python CLI 和 Skill，不包含用户数据库或演示快照。

GitHub Packages 的包名为 `@mistaround/dsh-plugin-lazyexper`，预览通道为 next。使用仓库源安装时需要配置 @mistaround 对应的 https://npm.pkg.github.com 并使用具有 read:packages 权限的 GitHub 凭据。也可以直接从 [GitHub Releases](https://github.com/mistaround/lazyExper/releases) 下载 .tgz，用上面的本地包方式安装。源码目录保留 private 标记，打包命令在临时目录生成可发布的清单。
