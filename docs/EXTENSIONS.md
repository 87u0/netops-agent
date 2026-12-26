# 5 个扩展任务（把项目变成「你的项目」）

按难度排序。每完成一个，你就能在面试里多说一句「这个是我自己加的，我改的是 X，验证结果是 Y」。

---

## 任务 1：新增第 6 个故障场景（DNS 配置错误）

**为什么**：现在的 `s5` 是 DNS 链路中断；再做一个「DNS 服务器活着，但 DHCP 下发错了地址」的场景，能把「链路问题」和「配置问题」区分开，也练习改场景、改规则、改测试。

**改哪里**：

1. `data/scenarios.json` 加 `s6_dns_misconfig`：
   - 工单写成：`办公区能 ping 通 DNS 服务器 10.0.0.53，但终端解析域名失败，怀疑 DHCP 下发的 DNS 配置有问题。`
   - `faults`：`dns: {"server": "10.0.0.54", "reachable": false}`（不设 `down_links`）
   - `ground_truth.runbook_id` 仍为 `dns-unreachable`
2. `netops_agent/planner.py` 的 `_PLANS` **最前面**加一条 `match: ("DNS 配置", "下发", "10.0.0.54")`，调用：
   - `list_alerts`
   - `search_runbooks`（query 可用 `DNS misconfigured DHCP`）
   - `run_ping` 到 `10.0.0.53`（成功）
   - `run_ping` 到 `10.0.0.54`（失败）
   - `run_ping` 到 `www.example.com`（DNS 解析失败）
   - `get_config` `SW-CORE-01` `dns`（看到 `dns-server 10.0.0.54`）
   - `get_device_status` `DNS-01`（正常）
3. 在 `tests/test_agent.py` 的循环会自动覆盖新场景；再补一个 `test_s6` 断言 `dns.misconfig` 的关键词。
4. 跑 `python -m netops_agent.evaluate --provider mock`，确认变成 6 个场景且通过。

**验收**：`python -m netops_agent.cli -s s6` 能输出正确根因；评测 6/6；单测全绿。

**面试可讲**：我能区分「DNS 服务器宕机/链路断」和「DNS 配置错误」，通过 ping 两个 IP 与配置对比定位。

---

## 任务 2：把 Runbook 检索换成 BM25

**为什么**：当前字符 n-gram 检索不懂词频，规模大了效果差；BM25 是检索里最经典的基线，能体现你理解「检索质量」。

**改哪里**：`netops_agent/runbooks.py`，保持 `search(query, top_k)` 的接口不变：

1. 对每篇文档做分词（英文按词、中文按 2-gram 或接入 jieba，任选且写进 README）；
2. 计算 BM25（k1=1.5、b=0.75 即可）；
3. 用同一组查询比较旧算法与 BM25 的 top1 是否一致；
4. 在 `tests/test_runbooks.py` 增加一个断言，确保 5 个查询仍命中期望 id。

**验收**：5 个查询 top1 不变；README 或 `docs/EVALUATION.md` 里增加一段「改造前后对比」。

**面试可讲**：为什么 BM25 比字符 n-gram 好、什么情况下还不如向量检索、如何评估检索质量（Recall@k / MRR）。

---

## 任务 3：支持多轮追问

**为什么**：当前每次诊断独立。真实运维会追问「为什么不是路由问题？」「如果改 MTU 会不会影响别的业务？」；多轮需要会话记忆。

**改哪里**：`netops_agent/agent.py`：

1. `run()` 增加 `history` 参数（或新增 `run_chat()`），把上一轮的消息保留；
2. 只保留最近 N 轮或做摘要，避免 token 膨胀；
3. `cli.py` 增加 `--chat` 交互模式：输入工单 → 输出结论 → 继续追问；
4. 注意：规则 Planner 不支持追问，`--chat` 只对 `--provider llm` 生效，或为规则模式写死「当前不支持」。

**验收**：真实模型下，先诊断 `s1`，再追问「为什么不是路由丢包」，模型能引用上一轮证据；`--all` 行为不变。

**面试可讲**：多轮上下文怎么控制、为什么不能无限拼接、如何避免旧证据干扰新问题。

---

## 任务 4：抽真实设备适配层

**为什么**：现在 `ToolRegistry` 直接依赖 `NetworkSim`。真实项目要接 SNMP/SSH/Telemetry。抽一个 Protocol，是工程化的关键一步。

**改哪里**：

1. 新增 `netops_agent/adapters.py`：
   - 定义 `NetOpsAdapter(Protocol)`，包含 6 个方法（`list_alerts`、`device_status`、`interface_counters`、`get_config`、`ping`、`tcp_connect`）；
   - `SimAdapter` 内部持有 `NetworkSim` 实现该 Protocol；
   - `SshAdapter` 只放骨架与 TODO（不要求真连设备）。
2. `ToolRegistry` 的类型改为 `NetOpsAdapter`；
3. 保证所有测试仍通过（`runtime.py` 改为用 `SimAdapter`）。

**验收**：替换适配器不需要改 `ToolRegistry`/`Agent`；测试全绿。

**面试可讲**：依赖倒置、为什么接口边界选这 6 个方法、生产化时如何做只读与审计。

---

## 任务 5：加 trace / token / 成本观测

**为什么**：Agent 上线后最常被问「一次诊断花多少 token、慢在哪、成功率多少」。现在只有耗时，没有 token。

**改哪里**：

1. `OpenAICompatiblePlanner` 的返回里解析 `usage`（`prompt_tokens` / `completion_tokens` / `total_tokens`），写入 `PlannerResponse`；
2. `AgentRun` 增加 `token_usage` 字段并累加；
3. `cli.py --json` 与 `evaluate.py` 报告输出 token 与估算成本（单价放 `.env`，不要写死）；
4. 每次诊断生成一个 `trace_id`，用 `logging` 或 JSONL 落盘；注意不要把 API Key 写进日志。

**验收**：真实模型跑一次能看到 token；mock 模式 token 为 0；评测报告多一列 token。

**面试可讲**：可观测性三件套（日志、指标、trace）、如何控成本、为什么只在真实模式统计 token。

---

## 做完之后

- 更新 `README.md` 的「功能特性」与「已知局限」；
- 在简历写：`在 xx 上自测，根因命中 X/5`（只写真实跑出来的）；
- 把每次改动都 `git commit`，commit message 用「feat: ... / fix: ...」；
- 面试时展示 `git log`，比口头说「我做过」可信得多。
