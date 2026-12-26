# lazyExper 0.5.3 本地服务

从 [服务端 ZIP](DEPLOY.md) 解压。表中的服务管理命令使用解压目录里的 ./lazyexper，轻量 npm 客户端不含服务管理功能。首次运行需联网下载 Python 依赖。Ubuntu 缺少 venv 时请安装 python3-venv。后台运行依赖 Linux 的 /proc 和 pidfd，推荐 WSL2。源码模式可用 npm ci、npm run build，再执行 python3 -I app_cli.py deploy。

| 命令 | 用途 |
|---|---|
| lazyexper deploy --port 8080 -d | 后台启动，去掉 -d 则前台运行，默认端口 7380 |
| lazyexper status | 检查 CLI 启动的进程与 URL |
| lazyexper projects | 列出本地工程 |
| lazyexper stats | 查看 SQLite 记录数和字节数 |
| lazyexper stop | 停止服务，保留数据 |
| lazyexper backup /path/new.sqlite | 在线备份，目标文件须不存在 |

数据和后台日志分别保存在 ~/.local/share/lazyexper/server.sqlite 和 service.log。数据库未加密。WSL 关闭后需要重新启动。恢复前先停止服务并妥善保管原库和 WAL 文件。lazyexper restore /path/backup.sqlite 只恢复到未使用的默认数据库路径。CLI 自动识别服务端口，显式指定的 LAZYEXPER_SERVER 优先。

Docker 可在源码根目录执行 docker compose up -d --build，默认 127.0.0.1:7380，独立数据卷保存在容器的 /data。此模式使用 Docker 管理进程和备份。无需挂载工程、SSH 密钥或配置目录。

## Agent 接口

本机免登录模式仅供可信本机进程使用，不要暴露到公网。远程模式按 [部署指南](DEPLOY.md) 配置 HTTPS，API 请求加 Authorization 头，值为 Bearer 加空格和访问密钥。访问 /docs 查看参数。只提交已获准保存的研究信息。

```sh
curl -fsS http://127.0.0.1:8080/api/record \
  -H 'Content-Type: application/json' -H 'X-LazyExper: 1' \
  -d '{"action":"create","project":"PDM","name":"Baseline","request_id":"baseline-1"}'
```

- POST /api/record 接受 create、update、log、report。create 需要 name，可选 parent，父实验必须在同一工程。其他操作用 experiment 指定已有实验。log 和 report 使用 text，报告按版本追加。记录训练信息可用 commit、training_command、job_id、tracking_url、output_dir、checkpoint、status、verdict、conclusion 等。服务不执行命令、不读取路径、不访问监控网址。
- 写入建议提供 request_id。在同一工程中，原样重试返回相同编号，使用相同请求 ID 改写内容会返回 409。未提供 ID 的重复 create 会产生新实验。
- GET /api/projects 返回工程列表。GET /api/show?project=PDM&experiment=E2 返回详情、父链和研究笔记。界面和检索结果中的 local/E2 表示当前工程的 E2。
- [研究笔记与检索](MEMORY.md) 包括 remember、recall 和可选的模型调用。模型生成的笔记不会自动改写实验结论。

## 旧版用户

升级前备份数据库。0.4 使用自己的工程清单，不会加载 LAZYEXPER_FLEET、SSH 配置或原 Git 工程。历史镜像仍可用旧版本和原配置查看。当前没有批量迁移工具。不要把空白工程列表当作历史记录已被删除。
