# 架构说明

## 1. 目标与边界

本项目要回答的问题是：**能不能让大模型不止「聊天」，而是像运维工程师一样，按步骤调用工具、收集证据、给出可追溯的排障结论？**

边界：

- 故障场景、设备状态、配置片段全部是**合成数据**；
- 不连接真实网络设备，不执行真实变更；
- 重点在 Agent 主循环、工具抽象、评测与可复现性，而不是设备模拟的精度。

## 2. 组件

```mermaid
flowchart TB
    subgraph 入口
        CLI[cli.py]
        WEB[app.py]
        EVAL[evaluate.py]
    end

    subgraph 核心
        RT[runtime.py<br/>组装]
        AG[agent.py<br/>循环 + 解析]
        PL[planner.py<br/>规则 / LLM]
        TR[tools.py<br/>Tool Registry]
        RB[runbooks.py<br/>RunbookIndex]
        SIM[network.py<br/>NetworkSim]
    end

    subgraph 数据
        TOPO[topology.json]
        SCEN[scenarios.json]
        RUNB[runbooks.json]
    end

    CLI --> RT
    WEB --> RT
    EVAL --> RT
    RT --> AG
    RT --> TR
    RT --> PL
    TR --> SIM
    TR --> RB
    SIM --> TOPO
    SIM --> SCEN
    RB --> RUNB
    AG <--> PL
```

## 3. 模块职责

| 文件 | 职责 |
|---|---|
| `netops_agent/agent.py` | Agent 主循环；把工具结果回填为 `tool` 消息；解析最终 JSON；`max_steps` 保护 |
| `netops_agent/planner.py` | 两种 Planner：`RuleBasedPlanner`（离线）与 `OpenAICompatiblePlanner`（函数调用） |
| `netops_agent/tools.py` | 工具 Schema（JSON Schema）、工具执行、参数错误与未知工具处理 |
| `netops_agent/network.py` | 拓扑与故障注入；设备状态、接口计数、配置片段、ping/traceroute/TCP 探测 |
| `netops_agent/runbooks.py` | Runbook 检索（中文字符 2-gram + 英文词项） |
| `netops_agent/evaluate.py` | 逐场景跑 Agent，计算根因命中、Runbook 引用、工具召回等 |
| `netops_agent/runtime.py` | 按 provider 组装 Sim + Tools + Planner + Agent |
| `netops_agent/config.py` | 读取 `.env` 与 OpenAI 兼容配置 |
| `netops_agent/data.py` | 加载 `data/` 下 JSON，场景支持前缀匹配 |

## 4. Agent 主循环

```
run(ticket):
    messages = [system, user("故障工单：" + ticket)]
    for step in 1..max_steps:
        response = planner.complete(messages, tools.openai_tools())
        if response.tool_calls:
            messages.append(assistant_message)
            for call in response.tool_calls:
                result = tools.execute(call)
                messages.append(tool_message(call.id, result))
        else:
            return parse_diagnosis(response.content)
    error("超过最大步数")
```

关键点：

- **工具调用与最终结论分离**：有 `tool_calls` 就继续循环；没有就按最终诊断解析。
- **错误可回传**：工具异常被包装成 `{"error": "..."}` 作为 observation，模型可以重试或换工具。
- **步数保护**：`max_steps` 默认 12，防止模型死循环。
- **结构化输出**：最终要求 JSON；`parse_diagnosis` 容忍 ```json 代码块与前后说明文字，解析失败降级为低置信度文本。

## 5. 工具

| 工具 | 参数 | 返回 |
|---|---|---|
| `list_alerts` | — | 告警列表 |
| `list_devices` | — | 设备清单：设备名、角色、管理 IP |
| `get_device_status` | `device` | CPU、内存、接口状态、OSPF 邻居、最近日志 |
| `get_interface_counters` | `device`, `interface` | 状态、MTU、双工、CRC、flap、广播速率、STP |
| `get_config` | `device`, `keyword?` | 按配置块返回的片段（如 `mtu` / `acl` / `stp` / `dns`） |
| `run_ping` | `src`, `dst` | 是否连通、丢包率、RTT、路径 |
| `test_tcp_connect` | `src`, `dst`, `port` | 连接结果、拒绝原因（ACL / 端口未监听 / 不可达） |
| `search_runbooks` | `query`, `top_k?` | Runbook id、标题、分数、摘要 |

工具参数都使用 JSON Schema；LLM 只负责选择工具与参数，实际执行由 `ToolRegistry` 完成。`get_device_status` / `get_interface_counters` / `get_config` 同时接受设备名与管理 IP（内部归一化为设备名），减少模型把 IP 当设备名传参的问题。**模型不能直接执行任意命令**——这是生产化的安全底线。

## 6. 网络模拟器

- 拓扑：`data/topology.json` 定义 10 台设备（交换机/路由器/防火墙/服务器/终端）和 10 条链路。
- 故障注入：`scenarios.json` 的 `faults` 支持：
  - `down_links`：链路中断；
  - `interfaces`：MTU、双工、CRC、flap、广播速率、STP 开关；
  - `cpu`：设备 CPU；
  - `ospf_neighbors`：OSPF 邻居状态；
  - `acl_deny`：防火墙拒绝规则；
  - `dns`：DNS 服务器可达性。
- `ping`：在「两端接口均 up」的链路上做 BFS；路径上存在 `flap_count >= 3` 时返回 67% 丢包；DNS 不可达时域名解析失败。
- `test_tcp_connect`：先 `ping`；再用源 IP 匹配 ACL 的 `src_cidr`、目的与端口；最后检查目的设备 `services` 是否监听该端口。
- `get_config`：按接口块、OSPF 块、DHCP 块、ACL 块组织，支持关键字过滤；接口块带 `mtu/duplex/stp` 上下文。

> 这是「够用于 Agent 演示」的模拟，不是路由协议仿真器。真实项目中，这些方法应替换为 SNMP / Telemetry / SSH / 网管平台 API。

## 7. 双 Planner

| | 离线规则规划器 | OpenAI 兼容规划器 |
|---|---|---|
| 用途 | Demo、单元测试、评测回归基线 | 真实模型效果 |
| 决策方式 | 工单关键词 → 预设调用序列 → 预设结论 | 模型根据工具返回自主决定下一步 |
| 需要 API Key | 否 | 是 |
| 结果可复现 | 完全可复现 | 受模型、温度、网络影响 |
| 指标解释 | **只能证明工具链与状态机正常** | 反映端到端诊断效果 |

规则规划器的 `match` 规则在 `planner.py` 的 `_PLANS` 中，按顺序匹配工单关键词；未命中时走 fallback（只查告警与 Runbook，输出低置信度结论）。

真实模型规划器通过 `POST {base_url}/chat/completions` 发送：

```json
{
  "model": "deepseek-chat",
  "messages": [...],
  "tools": [/* 工具 JSON Schema */],
  "tool_choice": "auto",
  "temperature": 0.0
}
```

返回中的 `tool_calls` 被转成内部 `ToolCall`；多轮工具调用后，最终 `content` 按 JSON 解析。设置 `temperature=0` 是为了降低随机性，但**不能保证完全可复现**。

## 8. 评测指标

- **根因命中**：`ground_truth.key_points` 中的每个关键词都出现在诊断的 `root_cause` 中（大小写不敏感）。
- **Runbook 引用正确**：期望的 `runbook_id` 出现在 `cited_runbooks` 中。
- **工具召回**：`|调用的工具 ∩ 期望工具| / |期望工具|`。
- **平均工具调用数 / 平均耗时 / 错误数**。

局限：样本只有 5 个；关键词匹配是粗糙代理；没有 LLM-as-judge；没有重复多次取均值。真实评测应扩大场景、人工标注、多次运行并报告方差。详见 [EVALUATION.md](EVALUATION.md)。

## 9. 生产化路径

1. **替换模拟器**：`NetworkSim` 改为适配真实网管（SNMP/Telemetry/SSH/厂商 API），保持工具 Schema 不变。
2. **只读优先**：生产诊断 Agent 先只开放只读工具；涉及配置变更必须人工确认（human-in-the-loop）。
3. **安全**：API Key 放密钥管理；工具调用白名单；命令参数校验；不把原始设备输出无限制回灌给模型（防提示注入）。
4. **可观测性**：记录每一步工具调用、token、耗时、错误率；为每次诊断生成 trace id。
5. **记忆与多轮**：当前每次诊断独立；生产可加会话状态、历史 ticket 与变更记录检索。
6. **评测体系**：扩大场景集，加入真实故障工单脱敏样本、多模型对比、LLM-as-judge 与人工复核。
7. **成本与限流**：缓存告警/配置快照、限制上下文长度、对模型调用做限流与超时。

## 10. 设计权衡

- **模拟器 vs 真实设备**：牺牲真实度，换取可复现、低成本、可测试；通过工具边界保留替换空间。
- **规则规划器 vs 纯 LLM**：多写一套规则，换来稳定的离线 Demo 与回归基线；明确不把它的成绩当模型效果。
- **手写 HTTP vs SDK**：多写 ~50 行，换来核心零依赖，也更能讲清协议细节。
- **单 Agent vs 多 Agent**：当前任务链固定（告警→手册→设备→验证），单 Agent + 工具足够；多 Agent 会引入路由、通信与成本复杂度，暂不引入。
