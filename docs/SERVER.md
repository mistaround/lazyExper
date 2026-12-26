# lazyExper Server 0.3.1-alpha.1

在 WSL 启动一个个人服务，独立网页和 DSH 从同一个本地 SQLite 数据库读取。网页请求不发 SSH。首次同步前只能看到主机状态，后续即使服务器离线也能浏览已经同步的时间线和报告。

![独立工作台，使用两台 SSH 测试主机的示例记录](server.png)

## 从已有的 DSH 项目升级

1. 保留原有的 fleet.json、Git 仓库及 .git/lazyexper 数据，先备份重要记录。将本版本 lazyexper.py 放到每台远端配置中 cli 指向的位置。旧脚本缺少 sync 命令，会显示读取失败。在目标机工程目录执行一次 `python3 /实际路径/lazyexper.py init`，已有项目 ID 和记录不变，并建立增量索引。以后同一工程的写入应使用新版脚本。
2. 在 WSL 准备 Python 3.11+、带 FTS5 trigram 的 SQLite 3.34+、Git、OpenSSH。按[远端指南](REMOTE.md)确认 SSH 别名、严格主机校验、密钥登录以及工程绝对路径。独立服务不依赖 DSH。
3. 在解压后的目录执行以下命令。源码版需先用 Node.js 24 执行 `npm ci && npm run build`。预构建包已包含 dist/server，可跳过 Node.js。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-server.txt
export LAZYEXPER_FLEET="$HOME/.config/lazyexper/fleet.json"
.venv/bin/python -m server serve
```

打开 http://127.0.0.1:7380 。默认 30 秒同步一次，可加 `--interval 10`，最低 2 秒。保持服务运行。若未设置环境变量，可重复传 --config 选择多份 fleet 配置，可用 --repo 读取本地已初始化的 Git 工程。工程名需唯一。

```sh
.venv/bin/python -m server serve --config /absolute/pdm.json --config /absolute/color.json
.venv/bin/python -m server serve --repo /absolute/local-repo
```

4. 如果也要在 DSH 里查看，先停止 DSH Web，再按[插件安装说明](../adapters/dsh/README.md)升级到同版本。设置连接地址后重新启动 DSH。

```sh
export LAZYEXPER_SERVER=http://127.0.0.1:7380
dsh web --no-open
```

使用 LAZYEXPER_WORKSPACES 时，保留 dsh-remote 工作区匹配规则。Server 和 DSH 必须指向相同内容的配置文件，配置字节不匹配就不展示数据。不用工作区跟随时执行 `unset LAZYEXPER_WORKSPACES`，直接展示 Server 的工程列表。未设置 LAZYEXPER_SERVER 时 DSH 仍按原方式直连。浏览器点击刷新只重读本地数据。独立网页通过 SSE 获知变更，DSH 可见面板约 30 秒重读一次。

## 数据边界与同步

- 实验数据由实际工程的 CLI 写入，Server 保存持久化副本。另有[研究记忆 API](MEMORY.md) 只写入本地笔记，备份包含这些笔记。Agent 在远端照常运行 create、update、log、report 等命令。不会将本地备份写回训练机，也不接受网页写入。多个算力设备无需共享目录。
- 远端仅维护每个实验最新的变更序号。首次按每批最多 1000 条取回实验详情，以后仅传变动的实验及其完整历史。每台主机独立同步，最多四路并发。超过 8 MiB 的暂存数据会使用临时文件。单机全批接收成功才在同一事务提交记录、全文索引和游标。中断后自动重试，离线时显示上次成功同步时间。
- 保存元信息、任务号、命令、网址、路径、事件、证据引用、结论和各版 Markdown 报告。跳过配置内容和旧模拟 runs，不读取产物文件。写入笔记和报告的文本会原样同步，请主动去掉凭据和完整日志。本地数据库含敏感研究数据，未加密。默认只允许本机访问，无账号与权限隔离，不要将端口或 DSH 实例公开到网络。
- 默认路径为 ~/.local/share/lazyexper/server.sqlite。数据库独立于旧的摘要缓存，**不受旧缓存 100 MB 上限限制**，不会自动淘汰研究记录。左下角显示数据库、WAL 和共享内存的总文件大小，包含历史配置来源。命令行 stats 可复核。
- 服务器使用项目名、SSH 别名、路径和设置区分来源，跨机关系通过项目 UUID 和实验 ID 对应。配置变更可能生成新来源并触发首次同步，旧副本不会自动删除。原地址换库会显示来源变化。若从旧快照回滚了远端库，或直接用 SQL 修改、删除了记录，请先备份并选用全新本地数据库重新导入。暂不支持删除传播、双向写入或多人协作。

## 维护与恢复

在项目根目录、已激活虚拟环境下运行。--db 是全局参数，放在子命令前。单次 sync 适用于服务停止时预导入或检查远端连接，返回每台主机状态。服务运行时由后台自动同步。

```sh
python -m server sync --config "$HOME/.config/lazyexper/fleet.json"
python -m server stats
python -m server backup "$HOME/lazyexper-backup.sqlite"
python -m server --db "$HOME/restored.sqlite" restore "$HOME/lazyexper-backup.sqlite"
python -m server --db "$HOME/restored.sqlite" serve --config "$HOME/.config/lazyexper/fleet.json"
```

备份可在线执行。恢复只写入全新路径，校验数据库完整性，已有文件不会被覆盖。请另行保存 fleet 配置和原始 Git 工程数据库。恢复后要用同一份配置才能匹配来源。

## 本地只读 API

访问 /docs 查看接口。fleet 从 0 开始，取 /lazyexper/tree.json?projects=1 中的编号。搜索返回至多 100 条结果，包含已归档实验。context 沿当前工程已同步的跨机关系返回父链、最近五条事件、引用和最新报告。missing_parent 为 true 表示证据链不完整。这些接口不调用语言模型。

```sh
BASE=http://127.0.0.1:7380
curl -fsS "$BASE/lazyexper/tree.json?projects=1"
curl -fsS "$BASE/lazyexper/tree.json?fleet=0"
curl -fsS "$BASE/lazyexper/tree.json?fleet=0&experiment=gpu-a/E1"
curl -fsSG "$BASE/api/search" --data-urlencode "q=高光"
curl -fsS "$BASE/api/context?fleet=0&experiment=gpu-a/E1"
curl -fsS "$BASE/api/storage"
```

## Docker Compose

源码目录支持 `docker compose up -d --build`。配置目录默认为 ./config，可用 LAZYEXPER_CONFIG_DIR 指定专用绝对路径。只挂载该服务需要的配置和凭据。将 fleet.json 放到此目录，ssh_config 字段使用容器路径 /config/ssh_config。OpenSSH 配置里的 IdentityFile 与 UserKnownHostsFile 也应使用 /config 下对应的路径，确保已有已验证的主机指纹。容器有独立网络，不能直接复用 WSL 的 SSH Agent 和 localhost 地址。

```sh
export LAZYEXPER_UID="$(id -u)" LAZYEXPER_GID="$(id -g)"
export LAZYEXPER_CONFIG_DIR="$HOME/.config/lazyexper-docker"
docker compose up -d --build
docker compose run --rm lazyexper stats
```

默认普通用户 UID/GID 均为 1000，数据保存在 lazyexper-data 命名卷，端口仅映射 127.0.0.1:7380。WSL 直接用原生 Python 部署时可以沿用已有 SSH 环境。

## 验证

```sh
npm test
python -m unittest discover -s tests
PYTHONPATH=.:tests python tests/browser_server.py
PYTHONPATH=. python tests/bench_server.py
```

浏览器测试需要 Python Playwright、系统 Chromium 和 sshd，以两个回环 SSH 服务验证跨机父链、后台更新、全文检索和断线后刷新页面读取报告。性能脚本使用合成数据，只测回环 HTTP 读取，不包含首次远端导入、浏览器布局或真实网络延迟。
