---
name: lazyexper
description: 在本地 Git 项目内使用 lazyExper CLI 记录模拟实验、规划学习率消融、查看重试与报告。仅模拟，无法提交真实训练。
---

## 运行环境

从仓库根目录定位 lazyexper.py，记下绝对路径 LX。命令在目标实验项目的 Git 工作目录中执行，格式为 `python3 "$LX" tree --json`。CLI 与 Experiments 面板之间通过导出的 JSON 快照交换数据。页面里临时创建的节点不会自动进入 CLI。

## 操作流程

1. 先执行 tree 查询已有实验。只有用户要求初始化时才执行 init。数据库在当前 Git 公共目录下，同项目的工作区共享。
2. 用户要记录基线时，检查 HEAD 与跟踪文件状态。使用 `create --name Baseline --config train.json --request-id baseline-01`。配置只支持平面 JSON，不要把密钥或凭据写入记录。
3. 使用返回的真实 id 替换下文 E1。用 `show E1` 确认来源。按 parent_id 回溯主路径。weights 仅为引用。
4. 先用 `fork E1 --set lr=0.0001 --set lr=0.00005 --set lr=0.00001 --dry-run` 检查三个计划与冻结提交。只有明确要求创建时才移除 --dry-run 并添加稳定的 --request-id。一次派生只改一个键，重复请求沿用同一 ID。
5. 仅在用户明确要求真实隔离工作区时附加 `--worktree /absolute/path`，预览时也传入相同路径。派生本身不执行训练。工作区文件保留原提交，配置覆盖只保存在账本内。
6. 用户要模拟时使用 `run E2`。可用 `run E2 --fail` 注入故障，检查 SIMULATED_FAILURE 及 data.id。重试同一实验，保留之前的运行。不要把模拟指标当成模型实测或收益结论。
7. 通过 log 追加观察，用 attach 记录产物引用。使用 `compare E1 E2` 查看最新运行和配置差别。用 conclude 记录用户评价，report 追加 Markdown 版本。新会话用 show 读取历史，无需重复生成。

默认输出一个 JSON 对象。检查退出码和 ok。错误时说明原因并保留已有记录。仅在用户要求同步时导出 tree，先检查路径和私有信息，避免覆盖用户的快照。对话中给出主路径、变量、运行 ID、模拟结果和待验证项。
