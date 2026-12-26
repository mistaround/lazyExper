# 本地研究记忆

先按[部署指南](SERVER.md)启动服务并等待首次同步。主 Agent 决定何时调用记忆服务，选取与实验相关的少量文本。服务不监视终端，也不自动读取对话历史。实验状态、训练命令、监控链接、人工结论及正式报告仍由远端 CLI 维护。

![模拟实验的研究笔记](memory.png)

## 只使用本地数据

在 WSL 服务目录打开第二个终端。示例使用工程 PDM、主机 beta、实验 E2，请替换为工作台中的实际值。若端口不同，设置 LAZYEXPER_SERVER 指向本机 HTTP 地址。

```sh
source .venv/bin/activate
printf '%s' '边缘发灰可能与感知损失的权重有关，缺少单变量对照。' |
  python -m server remember --project PDM --experiment beta/E2 \
    --kind hypothesis --request-id beta-E2-gray-v1
printf '%s' '发灰' | python -m server recall --project PDM
printf '%s' 'beta/E2' | python -m server recall --project PDM
```

- remember 保存一条最多 600 字符的笔记。类型为 observation（默认，实测观察）、evaluation（主观评价）、hypothesis（假设）、next_step（计划）。同一实验按类型和文本去重。重试沿用原请求 ID 和内容，重复使用同一 ID 更改内容会报冲突。
- recall 默认返回最多 6 个实验的 evidence，每个实验最多 4 个片段。可传 --limit 1 到 10。无模型时 answer 为 null，建议使用短关键词或主机/实验编号。离线检索只覆盖上次成功同步的记录和本地笔记。
- remember 可加 --async。用 `python -m server job JOB_ID` 查询返回的任务编号，done 表示已保存。队列最多等待 32 项，保留最近至多 256 项状态。队列和状态在内存中，重启后请用原请求重试。已提交的笔记存入 SQLite，随服务数据库一起备份，无法从远端重建。迁移前请保留配置和备份。

## 可选的独立模型

在服务进程的环境中设置以下变量，再启动服务。Docker Compose 使用相同的环境变量，容器中的 localhost 指向容器自身。

```sh
export LAZYEXPER_MODEL_URL='https://your-provider.example/v1'
export LAZYEXPER_MODEL='your-model'
# 如需凭据，从密钥管理器注入 LAZYEXPER_API_KEY
.venv/bin/python -m server serve --config "$HOME/.config/lazyexper/fleet.json"
```

使用兼容 OpenAI Chat Completions 的接口，自动追加 /chat/completions。远程要求 HTTPS，本机回环地址也可用 HTTP。模型须能按提示返回纯 JSON 对象。仅配置环境变量不会自动调用模型。

```sh
printf '%s' '实测 PSNR 增加 0.1 dB，目测边缘仍发灰。下一轮固定学习率。' |
  python -m server remember --project PDM --experiment beta/E2 \
    --request-id beta-E2-review-v1 --model
printf '%s' '边缘发灰有哪些可能原因？' | python -m server recall --project PDM --model
python -m server usage
```

remember --model 将选定片段（上限 16000 字符）发给模型，提炼 1 至 6 条分类笔记。服务保存提炼结果与请求摘要，模型可能复述输入。recall --model 先把问题发给模型生成关键词，再在本地搜索。如有证据，再发送问题、实验编号、名称、结论和命中片段生成回答。服务检查引用编号是否出现在证据中，无法保证推断正确。请核对原文。模型未配置、输出格式错误或引用无效时会报错。

调用前会尝试遮盖网址和常见密钥格式，不能保证清除所有敏感内容。只发送获准的资料，不要传完整日志或凭据。usage 按模型汇总调用和服务商返回的 token 数。可同时设置 LAZYEXPER_INPUT_PER_MILLION、LAZYEXPER_OUTPUT_PER_MILLION 指定同一币种的每百万 token 单价。缺少计量或价格时累计费用为 null。

## 主 Agent 直接调用 HTTP

服务默认位于 http://127.0.0.1:7380 。仅供可信本机进程使用，无用户鉴权。POST 需要 Content-Type 为 application/json 和请求头 X-LazyExper 值为 1。

```sh
curl -fsS http://127.0.0.1:7380/api/remember -H 'X-LazyExper: 1' \
  -H 'Content-Type: application/json' \
  -d '{"project":"PDM","experiment":"beta/E2","request_id":"plan-1","kind":"next_step","text":"固定学习率","background":true,"use_model":false}'
curl -fsS http://127.0.0.1:7380/api/recall -H 'X-LazyExper: 1' \
  -H 'Content-Type: application/json' -d '{"project":"PDM","query":"学习率","limit":6}'
```

GET /api/jobs/{job} 查询任务，GET /api/memory/usage 查看模型计量。HTTP 直接返回结果，CLI 将结果包装为 ok 和 data。
