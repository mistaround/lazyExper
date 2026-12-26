# lazyExper for DSH Web

需要 DSH Web 0.3.0-rc.4、Git 和 Python 3.10+。插件自带 CLI 和 lazyexper Skill，Agent 通过命令记录，Experiments 面板只读。升级前停止 DSH Web 并移除旧插件，保留远端账本。

本地安装时在压缩包所在目录执行下列命令，然后打开 DSH 输出的本机地址。

```sh
dsh plugin --profile web add "file:$PWD/mistaround-dsh-plugin-lazyexper-0.3.1-alpha.1.tgz"
dsh web --no-open
```

卸载前停止 Web 服务，再执行 `dsh plugin --profile web remove @mistaround/dsh-plugin-lazyexper`。目标宿主为 DSH Web 0.3.0-rc.4。

## WSL 远端模式

WSL 安装 Python 3.10+ 与 OpenSSH 客户端，远端准备好 Python 3.10+、Git 和源码仓库中的 lazyexper.py。按仓库 docs/REMOTE.md 配置后，在启动 DSH 的终端中指定 LAZYEXPER_FLEET 指向本地配置文件的绝对路径。Experiments 会切换到远端只读摘要，选中节点时读取详情，页面可见时约每 30 秒刷新。仅对受信任的本地用户开放该 DSH 实例。请将包内 lazyexper.py 同步到各台远端，并将实际路径告知 Agent。未配置远端时使用 DSH 当前本地 Git 工作区，也可以用 LAZYEXPER_LOCAL 指定本地仓库绝对路径。首次登记请让 Agent 确认主机和目录，再执行 init 和 create。

### 跟随 dsh-remote 工作区（可选）

使用 dsh-remote 2.1.2 时，可把 LAZYEXPER_WORKSPACES 设置为一份或多份 fleet.json 的绝对路径，在 WSL 中用冒号分隔。打开远端会话后进入 Experiments。插件根据 SSH 别名和远端目录精确选择项目，仍使用系统 OpenSSH 读取摘要。此设置优先于 LAZYEXPER_FLEET，匹配失败会显示提示。详见仓库 docs/REMOTE.md。

## 使用本地 Server

按仓库 docs/SERVER.md 单独启动 v0.3 服务。运行 dsh web 前设置 `export LAZYEXPER_SERVER=http://127.0.0.1:7380`。插件将从本地服务读取工程和报告。未设置时仍支持原 SSH 直连。LAZYEXPER_WORKSPACES 跟随模式需要服务加载同一份配置。服务本体单独分发。
