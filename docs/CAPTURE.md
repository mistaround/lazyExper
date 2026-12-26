# DSH 会话采集 · 0.5 预览

目标是主 Agent 即使没有调用记录工具，也能留下可追溯的研究线索。默认只做采集和查看。另行启用[独立研究 Agent](RESEARCH.md)后，所选工程的新归档将提交给指定模型。长期研究记录仍由 create、update、report、remember 等命令维护。

![DSH 测试会话中的用户评价、任务编号和回复](inbox.png)

## 启用

需要 Node.js 24、同版本的 lazyExper 服务及 DSH Web 插件。按 [安装说明](../README.md) 安装。默认关闭。确认可以采集所选工程对话后，在启动 DSH 的终端中执行以下命令。示例项目和目录需替换成实际值。

```sh
# 仅在使用本机 8080 时执行下一行。远程登录后跳过此行。
export LAZYEXPER_SERVER=http://127.0.0.1:8080
export LAZYEXPER_CAPTURE='{"/home/me/pdm":"PDM","/home/me/color":"Color"}'
dsh web --no-open
```

- 映射键是 DSH 会话的绝对工作目录，严格匹配，不递归。可在相应本地目录用 pwd -P 查看实际路径。匹配的是会话目录，和工具执行命令中的 cd 无关。若 DSH 的 workspace-root/change 事件含 host，使用事件中的主机 ID 和绝对路径，如 gpu-a:/data/pdm。不同远程插件可能报告不同的目录，先用无敏感信息的测试对话确认。
- 绑定范围内的新对话内容都可能被采集，包括与研究无关的内容。只在专用研究工作区开启。子 Agent、旁支会话、系统和开发者消息、注入提示、推理块与附件不采集。工具结果只匹配部分任务标识，如 Submitted batch job 324。短期收件箱中用户和助手的可见文本最多保留 2000 字符。网址、常见密钥格式、长编码串尽量遮盖，不能保证完全脱敏。不要在已开启采集的会话中输入敏感信息。
- 关闭时在启动 DSH 的终端执行 unset LAZYEXPER_CAPTURE 并重启 DSH。不会自动删除先前保存的片段。插件没有开启或未运行期间，不回读历史消息。修改配置后要重启 DSH。

## 检查

发送一轮测试消息，打开独立工作台的「会话收件箱」。点击会话编号可筛选同一工程的同一会话。列表按接收顺序倒排，每页 50 条。页面每 5 秒刷新。

```sh
lazyexper capture
lazyexper inbox --project PDM
lazyexper inbox --project PDM --session SESSION_ID
```

capture 返回本机所有映射的 pending 待投递数、bytes 有效载荷字节数、dropped 超出队列或单条消息上限被拒的累计数量。pending 为零只说明没有积压。inbox 从服务读取已确认片段，返回 before 时可使用 --before NUMBER 翻页。若主机端口不同，CLI 和 DSH 应指向同一 LAZYEXPER_SERVER。

## 可靠性与存储

- 插件逐条写入 WSL 用户目录 ~/.local/share/lazyexper/outbox.sqlite。每轮结束、插件启动以及每 5 秒按映射尝试投递，每批最多 32 条。服务落盘并确认后才从队列删除。恢复投递要求 DSH 插件重新启用相同的服务地址、目录和工程绑定。投递失败不阻止对话。队列中的未确认片段不会自动过期，16 MiB 有效载荷满后拒收新增片段并警告。磁盘故障、进程在入队前退出、采集未开启或宿主未发出的事件仍可能遗漏。
- 服务端以工程、会话和事件序号去重。短期片段在服务数据库旁独立保存为 server.inbox.sqlite，不进入 lazyexper backup。按接收时间最多展示 7 天，服务启动和运行期间每小时清理过期记录。32 MiB 有效载荷满时先移除最早片段，evicted 表示因此清理的条数。SQLite 索引、空闲页和文件头另占空间，清理后空间可复用。去重限于保留期内。
- 队列与服务端存储均未加密。仅在可信单用户环境使用，服务无账户隔离。彻底清空短期内容时，先停止 DSH 和 lazyExper 并确认无需保留未送达的片段，再单独移除上述两个缓存文件。保留 server.sqlite，它包含长期实验和研究记忆。
- 通用接口为 POST /api/capture 和 GET /api/inbox，参数见本机 /docs。其他 Agent 可提交同样的事件格式，须在发送前自行过滤敏感信息。会话 ID 应在同一工程下唯一，源事件序号须稳定。

## 长期归档

适合在大容量服务器保存研究证据。先按[部署指南](DEPLOY.md)初始化密钥并配置代理。在服务端启动时允许归档写入，以下示例设置 10 GiB 压缩正文配额。已运行的服务需先停止。

```sh
./lazyexper deploy -d --data-dir /data/lazyexper --public-url https://memory.example.com --archive --archive-max-mib 10240
```

在 WSL 完成 login 和插件安装后，执行以下命令。仅绑定允许长期保存对话的工程。归档模式下所有绑定都改投归档，不再向收件箱重复写入。切换模式前用 lazyexper capture 确认 pending 为零，原队列只能在原模式和原绑定下补投。

```sh
export LAZYEXPER_CAPTURE='{"/home/me/pdm":"PDM"}'
export LAZYEXPER_ARCHIVE=1
dsh web --no-open
```

在独立工作台打开「会话归档」，点击会话编号筛选，长消息可展开全文。也可以运行 `lazyexper archive --project PDM` 查看每条消息前 240 字，用 `lazyexper archive --id 1` 读取对应编号的归档正文。支持 --before 和 --session。归档暂不参与 recall。

- 每条用户或助手消息最多 1,048,576 个 Unicode 码点。超限整条拒收并警告。保留上文的脱敏和内容过滤，工具输出仍只留匹配到的任务标识。需要完整网址时请用 update --tracking-url 单独登记。
- POST /api/archive 每次提交一个事件，格式沿用 capture 的 events 数组。相同工程、会话和序号重复投递只存一次，内容冲突返回 409。未启用写入返回 403。GET /api/archive 和 GET /api/archive/{id} 在停写后仍可访问已有数据。
- 压缩正文和预览保存在 server.sqlite，长期保留，随主库备份恢复。压缩不提供加密。服务器配额默认 0 表示不限，统计不含预览、索引、WAL 或备份。达到配额返回 507，保留已有记录，本机继续重试。增加配额后重启服务，避免离线队列达到 16 MiB 导致后续记录丢失。定期检查剩余磁盘。
