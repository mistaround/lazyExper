# WSL 管理多台独立服务器

> v0.3 用户可按[独立服务指南](SERVER.md)启用本地同步和离线报告。下文的按需查询及缓存上限适用于未设置 LAZYEXPER_SERVER 的直连模式。

![两个 OpenSSH 服务的实验树](agent-first.png)

WSL 上的 DSH Web 通过系统 OpenSSH 按需读取摘要。每台服务器有各自的 Git 仓库和 SQLite 账本。无需共享目录、对外 HTTP 服务或常驻远端 Agent。当前面板只读，创建和跨机派生由命令行完成。未设置 LAZYEXPER_FLEET 和 LAZYEXPER_WORKSPACES 时查看当前本地 Git 工作区或初始化指引。

## 准备环境

1. WSL 和两台服务器都要有 Python 3.10+。WSL 使用标准 OpenSSH 客户端，远端需要 Git。在 WSL 的 ~/.ssh/config 中配置 gpu-a、gpu-b 两个别名。先独立核对两台机器的主机指纹并完成登录。插件使用严格主机校验、非交互登录，不转发 SSH Agent。支持通过已配置的跳板机连接。
2. 把仓库里的 lazyexper.py 放在各自机器上的工具目录。两台机器的仓库应已有共同基线提交。不要复制 .git/lazyexper 数据库。下面以 /home/research/tools 为例，在各自远端的项目目录执行。已有账本只需更新脚本，init 可重复运行。

```sh
python3 /home/research/tools/lazyexper.py init
```

在 gpu-a 已有提交时登记基线。记下返回的实际 ID，下面示例假定为 E1。

```sh
python3 /home/research/tools/lazyexper.py create --name Baseline --config-path configs/train.yaml --request-id base-01
```

3. 在 WSL 将 [配置样例](../examples/fleet.json) 另存到 ~/.config/lazyexper/fleet.json，修改别名、远端仓库和脚本的绝对路径。每份配置聚合一个逻辑项目，每个 SSH 别名映射一个远端仓库。可选 ssh_config 指向本地 OpenSSH 配置文件的绝对路径。仅使用本人信任的配置。不要在文件里保存密码或私钥。

## 在 WSL 使用

从 lazyExper 源码根目录执行。控制器与插件读取同一个配置变量。

```sh
export LAZYEXPER_FLEET="$HOME/.config/lazyexper/fleet.json"
F=adapters/dsh/fleet.py
python3 "$F" tree
python3 "$F" show gpu-a/E1
python3 "$F" fork gpu-a/E1 --to gpu-b --name "低学习率" --change "学习率减半" --request-id trial-01
```

最后一条只预览。跨机派生的预览和执行都会经 WSL 内存向目标机发送基线配置（只登记路径时配置对象为空，旧版 --config 会传递全部配置）、来源 UUID、项目 ID 和提交号。请提前确认配置不含密钥、目标机器有权访问这些内容，且其中的数据路径在目标机可用。不会自动同步代码、数据集、权重或工作区。show 会将单个实验的完整内容输出到终端，不写摘要缓存。

```sh
python3 "$F" fork gpu-a/E1 --to gpu-b --name "低学习率" --change "学习率减半" --request-id trial-01 --apply
```

执行后在 gpu-b 登记逻辑子实验。重复提交同一请求返回原结果。可重复传入同一个键的 --set 来批量派生。目标机缺少来源提交时操作失败，需先用自己的 Git 流程同步提交。不会启动训练或创建工作区。若 SSH 超时导致写入结果不明，重连后用同一个请求 ID 重试。

安装本地插件后，在设置了上述环境变量的终端执行 `dsh web --no-open`。已运行的 DSH 需要重启。插件读取摘要，按选中节点查询 detail。面板可见时约每 30 秒刷新，也可手动刷新。仅向受信任用户开放这个 DSH 实例。状态和结论由 Agent 按实更新。超过 150 个节点时只绘制所选节点最近 40 层主路径，按别名、名称或 ID 搜索，候选框最多列出 200 项。

## 跟随 dsh-remote 工作区（从 alpha.2 开始）

![在 beta 工作区查看实验](dsh-remote-follow.png)

适用于在 WSL 用 dsh-remote 切换项目的场景。沿用前面的准备步骤，每个逻辑项目一份配置。项目可有多个 SSH 主机。先在 dsh-remote 内用与配置相同的 SSH config 别名打开远程仓库根目录，确保在启动 DSH 的 WSL 用户下也能用 OpenSSH 非交互登录。仅保存在 dsh-remote 中的登录密码不会被读取。

在同一个终端里选择要允许跟随的配置。已有单个项目时仅设置第一行。多个项目时用冒号分隔文件绝对路径。

```sh
export LAZYEXPER_WORKSPACES="$HOME/.config/lazyexper/fleet.json"
# export LAZYEXPER_WORKSPACES="$HOME/.config/lazyexper/pdm.json:$HOME/.config/lazyexper/dehalo.json"
dsh web --no-open
```

1. 在 DSH 打开某个远程工作区的会话，再点击 Experiments。面板顶部显示项目名和 dsh-remote 主机别名。若项目配置含多台服务器，仍会读取同项目的全部主机，优先选中当前主机的实验。
2. 客户端传递主会话所属的工作区 ID，查看详情时另传实验 ID。服务端通过 DSH Workspace Registry 取回本地镜像目录，在 dshRemote API v1 的 listRemoteProjects() 中匹配。SSH 别名和远端目录必须同时、完全匹配一份本地配置，不按同名目录或最后登录的机器猜测。工作区 ID 切换时会清空上个面板并取消旧请求的显示。
3. 如果打开的是普通本地目录、只打开项目子目录、重复绑定、未安装兼容插件或没有选中会话，面板会提示无法匹配。此时不会显示其他项目或改用默认主机。修改配置或重新绑定同一工作区后点击刷新。
4. 若要恢复独立模式，执行 `unset LAZYEXPER_WORKSPACES`，再设置 LAZYEXPER_FLEET 并重启 DSH。控制器的 tree、show 和 fork 命令始终通过 --config 或 LAZYEXPER_FLEET 指定项目，不跟随浏览器会话。

跟随模式仅复用工作区信息。dsh-remote 2.1.2 的公开宿主 API v1 不提供通用命令执行接口。插件不读取其凭据、不修改其配置，也不代管工作树。仅对可信用户开放此 DSH 实例，工作区选择不是多用户权限隔离机制。

## 离线与空间控制

- 同名 E1 以 gpu-a/E1 和 gpu-b/E1 区分。跨机来源由远端账本项目 UUID 和短 ID 生成的稳定 UUID 匹配。来源离线且无缓存时，子节点会显示来源不可用，不会误连到同名节点。
- 在线查询始终优先。连接异常或超时可回退到最近一次成功的快照，面板显示时间。远端脚本报错时显示读取失败。缓存从不用于派生。SSH 别名改指其他机器前先清缓存。
- ~/.cache/lazyexper/summaries/ 只保留压缩摘要，包括名称、谱系、提交号、标签、首条改动摘要、状态和结论分类。缓存不含日志、报告、完整配置、代码、对话或模型。摘要仍可能有敏感名称，不宜共享。
- 默认 7 天过期，在缓存操作时清理。cache_bytes 限制该目录托管的压缩文件总字节数，最高 100000000，超额先淘汰最近最少访问的文件。设为 0 禁用。所有配置共用此目录，较小的预算也会淘汰其他项目的缓存。文件系统块、npm、浏览器与 DSH 自身存储另计。
- 以下命令只统计或清理 WSL 摘要，不会删除远端记录。

```sh
python3 "$F" stats
python3 "$F" clear
```

## 验证范围

在 Linux 云环境中用两个回环 OpenSSH 端口、独立 Git 克隆和 SQLite 账本验证。两端共享同一测试机的操作系统和用户身份，未使用真实 WSL 或外部算力设备。DSH Web 0.3.0-rc.4 实测了跨机路径、离线缓存和重新连接。另在 dsh-remote 2.1.2 中用两个测试镜像按 alpha → beta → alpha 切换会话，确认面板分别只显示对应主机的 E1。

仓库根目录执行 `python3 -m unittest discover -s tests -v`。SSH 集成测试使用临时密钥和绑定回环地址的 sshd。系统缺少 sshd 时会跳过此项。容量测试使用 1 万条合成摘要，随机 UUID 和提交号使每次压缩大小略有差异。

## 工程标签页与画布

打开 Experiments 后，可在左侧「实验工程」或顶部标签页切换。窄侧栏使用顶部标签。按住画布或节点拖动可以平移，单击节点查看详情，点「定位当前实验」返回选中节点。切换工程只改变查看范围，Agent 执行命令仍需确认会话对应的主机和目录。

- 跟随模式按 DSH 工作区展示，仍需精确匹配 LAZYEXPER_WORKSPACES 中的配置。不匹配的工作区仅显示提示。
- 独立模式下，每个工程一个配置，同一工程的多台机器保留在同一份配置。WSL 可设置 `export LAZYEXPER_FLEET="$HOME/.config/lazyexper/pdm.json:$HOME/.config/lazyexper/color.json"`，重启 DSH。此时使用控制器请用 `python3 adapters/dsh/fleet.py --config "$HOME/.config/lazyexper/pdm.json" tree` 明确指定单个配置。
- 每个工程只显示一张画布。更新各机器的 lazyexper.py 后，Agent 可在实际训练目录执行 `update E2 --job-id 123 --status queued`，确认运行后再记录运行状态及 `--tracking-url`。插件不代建端口转发，不会向网址发送请求。
