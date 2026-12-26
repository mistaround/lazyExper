# 独立服务器与 WSL 客户端

0.6.3 预览版分发独立服务 ZIP、轻量客户端 TGZ 和 DSH 插件 TGZ。ZIP 包也含两个 TGZ。训练机器无需安装。下面示例将 HTTPS 交给同一台服务器上的 Caddy，服务自身仅监听回环地址。需要可访问的域名和有效 TLS 证书。

## 1. 服务器

安装 Python 3.11+ 和 venv。解压 ZIP 并进入包含 app_cli.py 的目录。以普通用户操作。新建专用数据目录，首次运行 init 生成仅当前用户可读的 api.key。请保管好文件，不要把它发到对话或提交仓库。

```sh
./lazyexper init --data-dir /data/lazyexper
./lazyexper deploy --data-dir /data/lazyexper --port 7380 --public-url https://memory.example.com -d
```

首次启动需通过 pip 获取依赖。每次启动沿用同一数据目录与公开地址。将示例域名换成真实域名。反向代理配置示例（Caddyfile）

```
memory.example.com {
    reverse_proxy 127.0.0.1:7380
}
```

代理须保留 Host、Authorization 和 SSE 流。只开放 HTTPS。限制到可信内网或 VPN，避免记录认证头和请求正文。不要将未认证的本地模式代理到网络。浏览器访问公开地址使用 Basic 认证，用户名 lazyexper，密码为 api.key 中的值。所有访问者共享同一个账户，具有全部研究资料的读写权限。

本机免登录使用 `./lazyexper deploy -d --port 8080`，无需 init 或反向代理。若指定目录已有 api.key，回环请求也需要认证。默认数据目录为 ~/.local/share/lazyexper。每个系统用户只管理一个后台实例。

## 2. WSL

安装 Node.js 24 和 Python 3.11+，只需标准库。下载对应版本的客户端并安装。在终端隐藏输入提示中粘贴服务器密钥。login 先请求服务验证，通过后再原子保存。服务地址仅允许 HTTPS 根地址，或本机回环 HTTP。

```sh
npm install -g ./mistaround-lazyexper-0.6.3-alpha.1.tgz
unset LAZYEXPER_SERVER LAZYEXPER_TOKEN
lazyexper login https://memory.example.com
lazyexper status
lazyexper projects
```

若同机还安装过 0.5.0 全局组合包，请先用 npm uninstall -g @mistaround/dsh-plugin-lazyexper 移除旧的全局命令。旧版 DSH 插件需在 DSH 单独移除。安装新插件后重新启动 DSH，插件读取同一用户下的 ~/.config/lazyexper/connection.json。此文件以 0600 权限保存明文凭据。环境变量 LAZYEXPER_SERVER 与 LAZYEXPER_TOKEN 可成对覆盖，显式地址不会复用登录密钥。

```sh
dsh plugin --profile web add "file:$PWD/mistaround-dsh-plugin-lazyexper-0.6.3-alpha.1.tgz"
dsh web --no-open
```

独立工作台与 DSH 面板均可使用。自动采集仍需另行[开启](CAPTURE.md)，使用远程服务时保留登录配置，不要覆盖为本机地址。已授权的会话片段会发送至选定服务，切换服务或登出前先确认待投递队列为空，切换后重启 DSH。如需长期归档，服务启动时追加 `--archive --archive-max-mib 10240`，WSL 在启动 DSH 前执行 `export LAZYEXPER_ARCHIVE=1` 并配置 LAZYEXPER_CAPTURE。详见[归档与配额](CAPTURE.md#长期归档)。

## 3. 日常管理

- 客户端执行 `lazyexper logout` 移除本机登录文件。此操作不撤销服务器密钥，环境变量凭据需自行取消。
- 服务器执行 `./lazyexper rotate-key --data-dir /data/lazyexper` 替换密钥。新请求立即使用新密钥。已建立的流连接需要重启服务才能全部断开。重新登录所有客户端。
- 服务器执行 `./lazyexper backup --data-dir /data/lazyexper /backup/new.sqlite` 备份长期库，目标文件须不存在。收件箱和密钥不包含在备份里。停止服务用 `./lazyexper stop`。
