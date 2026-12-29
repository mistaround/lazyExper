# 架构与数据流

本文描述 0.6.4 开发预览版。后续工程身份识别及话题分类见[路线图](ROADMAP.md)。

```mermaid
flowchart LR
  D[WSL 中的 DSH] --> P[采集插件与离线队列]
  D --> R[已有远程工具] --> H[算力设备]
  P --> S[lazyExper Server]
  C[CLI] --> S
  U[独立工作台] --> S
  S --> I[短期收件箱]
  S --> A[长期归档与研究队列]
  A --> E[研究提炼]
  E --> M[配置的模型]
  M --> V[结构与原文校验]
  V --> T[研究草稿与实验脉络]
  S --> B[实验树与人工记录]
  B --> T
```

## 按职责查找代码

| 入口 | 位置与职责 |
|---|---|
| 安装和进程 | `app_cli.py` 管理部署、登录及命令分发，`server/__main__.py` 启动服务。轻量 CLI 的打包文件列表在 `build.mjs` |
| 网络边界 | `server/connection.py` 处理凭据与配对，`server/lan.py` 生成内网证书，`server/app.py` 做请求认证和应用生命周期管理 |
| DSH 适配 | `adapters/dsh/index.js` 注册面板数据接口和 Skill，`capture.js` 过滤并投递事件，`connection.js` 读取共享登录配置 |
| 数据层 | `server/store.py` 管理 SQLite、查询和备份，`records.py` 登记实验及父链，`memory.py` 与 `memory_api.py` 处理研究笔记和检索 |
| 会话 | `server/capture.py` 管理短期片段，`archive.py` 压缩归档并在同一事务内登记获准的提炼任务 |
| 研究 | `server/settings.py` 管理设置和试跑，`research.py` 组织提炼，`prompts/research.md` 为内置提示词，`semantic.py` 选择候选，`threads.py` 关联证据并记录审核 |
| 界面 | `ui/server/` 为独立工作台，`ui/tree/` 为共享实验树组件。服务端 ZIP 清单在 `scripts/pack_server.py` |

## 跟踪一条消息

1. DSH 插件按显式工作区映射选择工程，过滤非目标消息，写入本地有界队列。收到服务端确认后才删除。切换服务或绑定时旧队列不会自动改投。
2. 默认采集关闭。启用后走短期收件箱或长期归档其中一条路径。收件箱独立存储。长期库按工程、会话、事件序号去重。备份范围见[部署指南](DEPLOY.md)。
3. 长期归档与自动研究分别授权。后台按模型目标、工程和会话处理新增内容。每批一次结构化模型请求，可附同工程候选摘要。核对引文后，草稿与进度一起提交。试跑只计模型用量。
4. 实验脉络按明确编号与任务号关联，冲突项转待核实。语义候选需明确确认。实验详情可展示关联草稿，正式父链、手写结论和笔记保持独立。

## 下一次迁移要注意的边界

`local_projects.name` 对应 `source`。实验记录按 `source` 和实验号保存，`sources.project` 参与实验 UUID 生成。归档、研究任务、草稿、关联索引及设置还使用工程名。归档可以早于首个实验出现。迁移时若只扫描已登记实验，就可能漏掉只有会话的工程。

[采集与保留](CAPTURE.md) · [研究设置和审核](RESEARCH.md) · [笔记和模型](MEMORY.md)
