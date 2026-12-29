# 开发与验证

跨设备接手请先读 [HANDOFF.md](HANDOFF.md)。下面的命令在源码仓库根目录执行。运行服务端 ZIP 的步骤见 [DEPLOY.md](DEPLOY.md)。

## 准备环境

推荐 Linux 或 WSL2、Git、Node.js 24、npm、Python 3.11+、venv。内网配对测试需要 OpenSSL。SQLite 需提供 FTS5 和 trigram 分词。测试额外使用 HTTPX。首次安装需要能访问依赖源。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-server.txt 'pydantic>=2,<3' 'httpx<1'
npm ci
npm run build
```

## 回归检查

```sh
npm test
python -m unittest discover -s tests
git diff --check
```

| 变更范围 | 重点验证 |
|---|---|
| 网络与配对 | `tests/test_connection.py`、`tests/test_lan.py`。未认证、错误指纹、密钥轮换和重启 |
| 插件与归档 | `tests/capture.test.mjs`、`tests/test_capture.py`、`tests/test_archive.py`。离线重试、上限、恢复、绑定隔离 |
| 研究 Agent | `tests/test_research.py`、`tests/test_settings.py`、`tests/test_threads.py`。证据、设置、审核及冲突撤回 |
| GUI 与打包 | 重建前端，检查工作台和 DSH 面板。用实际 ZIP 和两个 TGZ 分别检验服务端、CLI 和插件 |

## 隔离试用

在已激活的开发环境中使用临时数据库。示例不启用采集、归档或模型。服务保持前台运行，用 Ctrl+C 停止。

```sh
demo=$(mktemp -d)
python -m server --db "$demo/server.sqlite" serve --port 17380
```

等到服务输出 Uvicorn running 后，在第二个终端进入仓库，为当前终端明确指定测试地址，避免指向已登录的生产服务。

```sh
source .venv/bin/activate
export LAZYEXPER_SERVER=http://127.0.0.1:17380
unset LAZYEXPER_TOKEN
python -I app_cli.py status
python -I app_cli.py create --project Demo --name Baseline --request-id demo-base
python -I app_cli.py show --project Demo E1
```

访问 http://127.0.0.1:17380 查看实验树。涉及配对时另按部署指南验证，普通回环测试不覆盖内网 TLS。

## 交付

`npm run pack:server` 在 dist 生成服务端 ZIP、轻量 CLI 和 DSH 插件。ZIP 文件清单在 `scripts/pack_server.py`，CLI 和插件的文件清单在 `build.mjs`。新增模块要检查安装包中能否导入。更新版本时核对 `app_cli.py`、`server/app.py`、`adapters/dsh/package.json` 与安装示例。

推送 main、打版本标签、发布 npm 包、创建 Release 和更新运行中的服务是独立动作。发布前检查 .github/workflows 下的实际触发条件。交接记录不应包含真实密钥、内部主机名、私有会话或本机临时文件链接。
