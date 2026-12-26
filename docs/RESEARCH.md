# 独立研究 Agent · 0.6.3 预览

独立研究 Agent 在记忆服务器上运行。授权后，即使主 Agent 没有调用记录工具，后台也能从新增归档提炼研究草稿。默认关闭。草稿与人工维护的实验树分开保存，不会修改实验、执行命令或注入主 Agent 对话。

## 先用测试工程验证

先按[部署指南](DEPLOY.md)设置服务器和登录，再按[归档说明](CAPTURE.md)配置 WSL。短期收件箱不会触发研究任务。服务端需要一个支持 OpenAI Chat Completions 的接口，远程必须使用 HTTPS，本机回环可用 HTTP。自动研究的配置独立于 remember 和 recall。

在服务器上选择允许发送到该模型的工程。模型将收到该工程新归档的可见对话、任务标识和部分上文。即使过滤常见密钥格式也可能残留敏感内容。不要在未经授权的工程开启。以下为 Bash 示例，替换域名和模型名，已有服务先执行 ./lazyexper stop。

```bash
export LAZYEXPER_RESEARCH_PROJECTS='["PDM-test"]'
export LAZYEXPER_RESEARCH_URL=https://model.example.com/v1
export LAZYEXPER_RESEARCH_MODEL=your-model
read -rs -p 'Model API key: ' LAZYEXPER_RESEARCH_KEY
export LAZYEXPER_RESEARCH_KEY
export LAZYEXPER_RESEARCH_IDLE_SECONDS=30
./lazyexper deploy -d --archive --data-dir /data/lazyexper --public-url https://memory.example.com
unset LAZYEXPER_RESEARCH_KEY
```

模型密钥与 lazyExper 登录密钥分开管理。服务管理器可通过受保护的环境文件注入变量。自定义 Prompt 可在启动前设置 LAZYEXPER_RESEARCH_PROMPT 指向服务器上的 UTF-8 文件，最多 16000 字符。可从 [内置 Prompt](../server/prompts/research.md) 开始改，程序另行附加输出格式。修改后重启服务。

在 DSH 绑定到 PDM-test 的目录进行一次测试对话，例如“E3 的边缘有伪影，决定暂停。计划从 E2 派生 E4，还没提交”。等待会话空闲，进入独立工作台「会话归档」，点击会话编号并展开「研究草稿」。检查是否把计划误判为已执行，派生来源与研究动机是否区分正确。

```sh
lazyexper research --project PDM-test
lazyexper research --project PDM-test --session SESSION_ID
lazyexper archive --id 1
lazyexper usage
```

## 校验与恢复

- 默认空闲 300 秒触发，范围 1 至 86400 秒。每次处理同会话最多 16 条新消息、12000 个字符，附带最多 3 条已处理消息的末尾各 600 字。长消息分段，分段边界可能损失上下文。服务每轮处理一个批次，轮次之间等待 3 秒。调用会产生模型费用，当前没有总费用上限。
- 每批最多 8 条草稿，区分计划、已执行实验、结果、评价、决策和假设。derived_from 记录派生来源，motivated_by 记录动机来源。每条引文必须匹配该批提供的文字及归档原文，至少一条来自新增消息。程序无法证明推断正确，关系仍需人工核实。无新增信息可返回空列表。
- GET /api/research 支持 project、session 和 before。每页最多 50 条，返回模型名、Prompt 指纹、引文及消息编号。pending 统计未处理完的消息，含重试和暂停项。进度和草稿随主库备份。重复投递不重复入队，精确重复草稿去重。崩溃前未落库的请求可能再次计费。
- 请求失败或校验不通过时整批不写入，约 60 秒和 120 秒后各重试一次。连续失败三次暂停该会话，其他会话继续。检查模型和 Prompt 后执行 `lazyexper research --project PDM-test --session SESSION_ID --retry` 恢复暂停项，省略 --session 会恢复该工程匹配当前模型的所有暂停项。
- 在研究设置移除所有自动提炼工程并保存即可暂停自动提炼。管理员可设置 LAZYEXPER_RESEARCH_PROJECTS 为 [] 并重启，以禁止自动提炼和归档试跑。未授权期间的历史归档不会补发。已有队列与模型地址和名称绑定，改换模型后原队列仍计入 pending，恢复原配置可继续处理。Prompt 变更对下一次调用生效。草稿目前不自动进入 recall。

## 研究设置

0.6.1 起，独立工作台左侧的「研究设置」可配置研究 Agent。DSH 客户端无需保存模型凭据。所有持有服务访问密钥的用户都可以编辑同一套设置、测试模型和发起试跑。仅在可信环境使用，免登录模式下本机进程也可以操作。

### 登记模型

沿用上面的单模型环境变量，或者在服务端使用以下多模型配置。接口需要兼容 OpenAI Chat Completions，并且能够生成 JSON。示例中的域名和模型标识请按实际情况替换。密钥从服务器环境变量读取，不要把密钥写入 URL、提示词或画像。需要认证的接口须先配置 key_env 指定的变量。

```bash
export LAZYEXPER_RESEARCH_MODELS='{
  "日常提炼": {"url":"http://127.0.0.1:8000/v1","model":"local-model"},
  "深度分析": {"url":"https://model.example.com/v1","model":"research-pro","key_env":"RESEARCH_PRO_KEY"}
}'
export LAZYEXPER_RESEARCH_PROJECTS='["PDM-test","Color"]'
```

配置后按[部署指南](DEPLOY.md)启动服务，自动提炼需加 --archive。新增或更换服务器端地址、密钥、模型目录或工程授权限制后需要重启。浏览器只能选择已登记的模型。原有单模型变量可与目录共存，相同地址和模型标识的条目合并，目录中的配置优先。

### 使用流程

1. 在「模型与触发」选择模型并测试连接。测试发出一次不含归档的请求，要求模型返回有效 JSON。添加允许自动提炼的工程，设置空闲秒数。首次只使用多模型目录时默认不选择模型或工程。
2. 在「研究者画像」中填写全局偏好。在「Prompt 编辑器」内编辑提炼规则。选择具体工程可单独覆盖其中一项，留空继承全局值。全局 Prompt 为空时使用内置规则。画像和 Prompt 都会随请求发给模型。
3. 在「试跑」选择同一工程、同一会话的归档消息。每次最多选择当前页的 16 条消息，过滤后共 12000 字，超出会提示减少选择。列表仅显示预览。点击发送才会提交选中消息的过滤后全文，使用当前表单中尚未保存的模型、画像与 Prompt。试跑不附带额外历史上下文，不写草稿或变更任务进度。测试和试跑都会计入模型用量，可能产生费用。
4. 点击保存后设置对后续处理生效，已经发出的请求仍会完成。已有任务的触发时间不会立即重算。切换模型不会转发旧模型的积压消息。版本历史保留最近 15 次保存的完整设置，载入后检查授权范围再保存。版本与画像均写入主库并进入备份。并发编辑冲突时刷新后再编辑。

### 授权范围

环境变量 LAZYEXPER_RESEARCH_PROJECTS 限制自动提炼和手动试跑的工程范围。未设置该变量时，管理员允许工作台用户自行选择工程。空数组禁止两种操作。手动试跑可选择服务器允许但未开启自动提炼的工程。要停用所有归档分析，应显式设置空数组并重启。

首次使用旧版单模型配置时，已有工程、空闲时间和 Prompt 作为初始值。保存后以数据库中的设置为准，工程范围始终与服务端限制取交集。移除服务器登记的模型会暂停对应任务。备份恢复到另一台服务器时先禁用分析，检查模型和工程范围后再启用。

## 跨会话实验脉络

在独立工作台打开「实验脉络」，选择工程，再选实验或任务。时间线按引文中最新消息的原始时间倒排，点开证据可回到归档。显示的是模型提炼的研究草稿，仍需核对。实验树中的「记忆」和 show 的 research 字段列出该实验最近 10 条关联草稿。它们不会覆盖实验字段、改变父子关系或写入人工笔记。

例如，同一工程有三次会话。第一次记录「E1 已提交任务 8472」，第二次记录「任务 8472 的 PSNR 提升 0.2 dB」，第三次记录「暂停 E1」。如果提炼保留了这些引文与编号，三条草稿会进入 E1 的同一条时间线。即使提交记录晚于结果到达，下一次读取也会重新判断归属。

- 仅在工程内关联。实验号使用 E1、E2 等格式，须同时出现在草稿 experiment 字段和引文中。任务号须在引文中带有任务、job、task 等标记，包含数字。job_id 字段若存在，必须与引文一致。
- 实验记录中的 job_id 或标为 experiment 的提交草稿在同一句引文中同时引用实验号与任务号，可建立两者的关联。只看到任务号时先按任务分组。实验尚未登记时显示临时分组，不自动创建正式实验节点。
- 引文缺少编号、包含多组编号、任务归属冲突或记录矛盾时进入「待核实」。新证据导致任务归属不唯一时，旧关联也会撤回。不会按名字相似、时间邻近或「昨天那个」猜测。相同工程的不同集群若复用同一个任务号，请为任务号添加可区分的前缀，例如 gpuA-8472。
- 关联在服务端本地完成。首次升级会索引已有草稿，不重新请求模型。手动修改实验记录的任务号会影响后续匹配，原始归档和草稿保持不变。

```sh
lazyexper threads
lazyexper threads --project PDM
lazyexper threads --project PDM --thread E1
lazyexper threads --project PDM --thread job:8472
lazyexper threads --project PDM --thread pending
```

GET /api/threads 使用相同参数。未提供 project 时列出有草稿的工程。指定 project 返回 groups，追加 thread 返回对应 entries。每页最多 50 条，下一页传回 before 字段作为 --before 参数。临时分组因新证据变化时，请从第一页重新读取。

## 语义关联候选

0.6.3 预览版在「研究设置 → 模型与触发」增加「语义关联候选」，默认关闭。开启前确认所选模型可接收工程摘要。开关作用于当前服务中的研究提炼与试跑，包括后续处理的积压任务。建议先勾选但不保存，用试跑检查效果。

服务端按消息中的中英文词组、参数和记录更新时间筛选同一工程的已登记实验。模型请求最多携带 6 个候选，每个包含编号、名称、首项变更、最多 4 个标签、记录更新时间。消息附带原始时间。候选不包含日志、产物路径、报告、训练命令或其他会话原文。上述摘要字段也可能有敏感信息，请先检查。复用当前提炼请求，额外文本会增加 Token 消耗。

例如「昨天加了 LPIPS 的效果不好，还是回到 Ref」可能指向 LPIPS 实验，Ref 是回退目标。模型需引用会话原文中的线索和实验摘要中的连续文字。服务验证实验在候选范围内、依据只命中一个返回的候选、线索出自已校验的会话引文。计划、编号冲突、缺少证据的推测不生成语义候选。校验不能保证模型理解正确，也不能保证候选覆盖全部历史实验。

在「实验脉络 → 待核实」查看判断理由和证据，或用 CLI 查看。只有明确核实后才确认关联。以下示例假设草稿 17 提议关联 E2，请替换实际编号。

```sh
lazyexper threads --project PDM --thread pending
lazyexper review --project PDM --draft 17 --experiment E2 accept
lazyexper show --project PDM E2
```

把 accept 换成 reject 可否决，reset 可撤销决定回到待核实。决策按顺序追加，最新一条生效。POST /api/threads/review 接收 project、draft、experiment 和 decision。只允许操作指定工程的原候选。确认仅改变草稿在时间线中的归属，不修改实验记录或父子关系。试跑不产生可审核的草稿，旧草稿也不会自动重新发送。
