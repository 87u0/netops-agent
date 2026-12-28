# NetOps Copilot — 网络故障诊断智能体

> 把网络排障的固定流程「看告警 → 查 Runbook → 查设备/接口/配置 → 验证连通性 → 给结论」做成一个可执行的 Function Calling Agent。

一个面向 **AI 应用开发 / 大模型应用开发实习** 的个人项目：用 Python 从零实现 Agent 主循环、工具注册表、网络拓扑模拟器、Runbook 检索与离线评测，支持接入任意 OpenAI 兼容模型（默认 DeepSeek）。

![NetOps Copilot 真实运行截图](docs/images/demo-s4-llm.png)

*截图：DeepSeek `deepseek-chat` 在 `s4_acl_block` 上的一次真实诊断（6 次工具调用，约 5.8 秒）。离线规则模式无需 API Key。*

**在线体验**：[ModelScope Studio](https://www.modelscope.cn/studios/huzhoajun/netops-copilot)（国内访问；在线 Demo 未配置 LLM Key，默认使用离线规则模式；上面截图是本地 DeepSeek 运行结果）。

## 为什么做这个项目

- **结合本专业**：网络工程背景 + 大模型应用，不是再写一个通用聊天机器人，而是把「网络排障」这个具体场景做成 Agent。
- **不止调一次 API**：包含工具调用循环、参数校验、工具异常回传、最大步数保护、结构化诊断输出和可复现评测。
- **零依赖核心**：Agent、模拟器、评测、测试全部使用 Python 标准库；只有 Web Demo 需要 Streamlit。
- **可离线验证**：内置规则规划器，没有 API Key 也能完整跑通并跑测试；接上真实模型后得到真实效果。

## 功能特性

- **Agent 主循环**：规划 → 调用工具 → 回填观察 → 再规划，最多 12 步，支持工具报错回传与结构化 JSON 结论。
- **8 个运维工具**：`list_alerts`、`list_devices`、`get_device_status`、`get_interface_counters`、`get_config`、`run_ping`、`test_tcp_connect`、`search_runbooks`。
- **网络拓扑模拟器**：10 台设备、10 条链路，支持 5 类故障注入；ping/traceroute 基于拓扑图 BFS，支持 ACL 拦截与 DNS 不可达。
- **Runbook 检索与引用**：中文 2-gram + 英文词项的轻量检索，结论中引用命中的 Runbook id。
- **双规划器**：`mock`（离线规则，可复现）与 `llm`（OpenAI 兼容接口，Function Calling）。
- **评测与测试**：5 个场景的离线评测脚本 + 31 个单元测试。
- **Streamlit Demo**：选择场景 → 运行 Agent → 查看工具调用轨迹与诊断结论。

## 架构

```mermaid
flowchart LR
    A[故障工单 / 告警] --> B[Agent Loop<br/>最多 12 步]
    B <-->|messages + tools| P[Planner<br/>RuleBased / OpenAI 兼容模型]
    B -->|tool_calls| T[Tool Registry<br/>参数校验 / 异常处理]
    T --> S[NetworkSim<br/>拓扑 + 故障注入]
    T --> R[RunbookIndex<br/>轻量检索]
    T -->|observation| B
    B -->|最终 JSON| D[Diagnosis<br/>根因 / 证据 / 建议 / 引用]
```

数据流：

1. 工单进入 Agent，作为 `user` 消息；
2. Planner 返回 `tool_calls`，Agent 逐个执行并回填 `tool` 消息；
3. 工具返回模拟设备状态、配置片段、ping/TCP 结果、Runbook 片段；
4. Planner 判断证据足够后输出结构化 JSON；
5. Agent 解析并产出 `Diagnosis`，同时保留完整轨迹用于评测与展示。

## 快速开始

要求：Python 3.10+（不需要安装任何第三方包即可运行核心功能）。

```powershell
cd netops-agent
python -m venv .venv
.venv\Scripts\activate

# 只有运行 Web Demo 才需要；核心 CLI / 评测 / 测试零依赖
pip install -r requirements.txt

python -m netops_agent.cli --list
python -m netops_agent.cli -s s1
python -m netops_agent.cli --all
```

运行测试与评测：

```powershell
python -m unittest discover -s tests -v
python -m netops_agent.evaluate --provider mock
```

启动 Web Demo：

```powershell
streamlit run app.py
```

### 运行效果（s4 节选）

```text
$ python -m netops_agent.cli -s s4_acl_block --provider mock

[Step 3] 调用 1 个工具
  -> run_ping({"src": "PC-USER-01", "dst": "SRV-APP-01"})
     OK: {"success": true, "loss_percent": 0, "detail": "path PC-USER-01 -> ... -> SRV-APP-01"}
[Step 4] 调用 1 个工具
  -> test_tcp_connect({"src": "PC-USER-01", "dst": "SRV-APP-01", "port": 443})
     OK: {"connected": false, "reason": "denied by FW-01 rule 5 (ACL)"}
[Step 5] 调用 1 个工具
  -> get_config({"device": "FW-01", "keyword": "acl"})
     OK: {"sections": [{"lines": ["acl 3010", " rule 5 deny tcp 10.10.20.0/24 -> SRV-APP-01 eq 443"]}]}
------------------------------------------------------------------------
根因：FW-01 的 ACL 3010 第 5 条拒绝（deny）了 10.10.20.0/24 访问 SRV-APP-01 的 443 端口；
      ICMP 不受该规则影响，因此能 ping 通但 HTTPS 打不开。
```

> Windows 下如果重定向输出时中文乱码，先执行 `chcp 65001` 或设置 `$env:PYTHONIOENCODING="utf-8"`。

### 自动运行参数

`streamlit run app.py` 后，可以用 URL 查询参数直接打开某个场景的运行结果（适合截图/录屏）：

```text
http://127.0.0.1:8501/?scenario=s4_acl_block&provider=mock&autorun=1
```

`provider` 可选 `mock` 或 `llm`；`llm` 需要 `.env` 中的 API Key。

## 接入真实模型

```powershell
copy .env.example .env
```

> `.env` 已加入 `.gitignore`，不要把它提交到 GitHub。真实模型调用会产生费用，注意额度。

编辑 `.env`，填入 `LLM_API_KEY`（默认使用 DeepSeek，也兼容其他 OpenAI 兼容接口）：

```dotenv
LLM_API_KEY=sk-your-key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

然后：

```powershell
python -m netops_agent.cli -s s1 --provider llm
python -m netops_agent.evaluate --provider llm
```

也可以直接把 `DEEPSEEK_API_KEY` 设为环境变量，代码会自动兼容。

## 内置故障场景

| 场景 | 现象 | 根因 | 重点工具 |
|---|---|---|---|
| `s1_ospf_mtu` | OSPF 邻居卡在 ExStart | 两端接口 MTU 1400/1500 不一致 | 设备状态、接口计数、配置对比 |
| `s2_interface_flap` | 上联口频繁 up/down、用户掉线 | 两端双工 full/half 不匹配，CRC 增长 | 接口计数、配置对比 |
| `s3_broadcast_storm` | CPU 93%、广播包暴涨 | 冗余链路未启用 STP，形成二层环路 | 设备状态、接口计数、STP 配置 |
| `s4_acl_block` | 能 ping 通，HTTPS 443 打不开 | 防火墙 ACL 3010 拒绝 443 | ping、TCP 探测、ACL 配置 |
| `s5_dns_unreachable` | 能 ping 通 IP，域名解析失败 | DNS 链路 L9 中断、DNS 不可达 | ping、设备状态、DNS 配置 |

所有设备、链路、告警与故障都是**合成数据**，不连接真实网络。

## 评测

```powershell
python -m netops_agent.evaluate --provider mock
```

结果保存在 [reports/eval_mock.md](reports/eval_mock.md)（离线回归）与 [reports/eval_llm.md](reports/eval_llm.md)（真实模型）。当前：5 个场景、31 个单元测试全部通过。

> **重要说明**：`mock` 使用规则规划器回放预设诊断路径，数字只能证明工具链、状态机与评测脚本正常工作，**不代表大模型能力**。真实模型效果必须用 `--provider llm` 跑出来；报告会明确标注规划器类型。

### 真实模型实测（DeepSeek `deepseek-chat`，2026-12-26）

配置 `.env` 后实际运行 `--provider llm`，连续多次评测的结果：

- 根因关键点命中：**4/5 ~ 5/5**（不同运行中个别场景的措辞/信息完整度有差异）
- Runbook 引用正确：**5/5**
- 工具召回：**100%**
- 错误数：**0**
- 单次平均耗时：约 6–8 秒
- 首次接入时曾出现 3/5 根因 + 1 次超步数（`max_steps=8`）；随后补充 `list_devices`、IP→设备名归一化、`max_steps=12`，并修正关键点同义词判定，错误清零。过程记录见 [eval_llm_run1.md](reports/eval_llm_run1.md) 与 [eval_llm_run2.md](reports/eval_llm_run2.md)。

> 注意：只有 5 个场景、单次运行、关键词/同义词匹配，样本很小；不要把它写成“模型准确率 100%”或“生产可用”。真实生产评测需要更大样本、多模型对比和人工复核。

## 项目结构

```
netops-agent/
├─ app.py                      # Streamlit 演示
├─ netops_agent/
│  ├─ agent.py                 # Agent 循环 + JSON 解析
│  ├─ planner.py               # 规则规划器 / OpenAI 兼容规划器
│  ├─ tools.py                 # 工具注册表与 JSON Schema
│  ├─ network.py               # 拓扑模拟器（状态、ping、TCP、配置）
│  ├─ runbooks.py              # Runbook 轻量检索
│  ├─ evaluate.py              # 评测脚本
│  ├─ cli.py                   # 命令行入口
│  ├─ config.py / data.py / models.py
├─ data/
│  ├─ topology.json            # 设备与链路
│  ├─ scenarios.json           # 5 个故障场景
│  └─ runbooks.json            # 7 篇 Runbook（含 2 篇干扰项）
├─ tests/                      # 31 个单元测试
├─ docs/
│  ├─ ARCHITECTURE.md          # 架构说明
│  ├─ INTERVIEW_GUIDE.md       # 面试讲解与高频问答
│  ├─ EVALUATION.md            # 评测说明
│  ├─ RESUME.md                # 简历写法
│  └─ EXTENSIONS.md            # 可做的扩展任务
└─ reports/eval_mock.md        # 评测报告
```

## 设计取舍

- **为什么用模拟器**：真实网络实验台搭建成本高，且结果不可复现。模拟器把「Agent 能力」与「设备连接」解耦；生产化时只需替换工具 handler 为 SNMP / SSH / 网管接口。
- **为什么有两个规划器**：规则规划器让 CI、测试和离线 Demo 稳定可复现；真实模型规划器用于效果评测。两者共用同一套工具与评测，避免「测试一套、线上另一套」。
- **为什么用 Function Calling 而不是让模型输出文本再解析**：工具名、参数和返回值都有结构，错误可回传；最终结论再要求严格 JSON，便于评测。
- **为什么手写 HTTP**：理解 OpenAI 兼容接口与 function calling 的协议细节，同时保持核心零依赖。

## 已知局限

- 只有 5 个场景、5 个评测样本，统计意义有限；
- 模拟器只做连通性 BFS，不模拟路由协议、NAT、负载均衡等真实转发行为；
- Runbook 检索是字符 n-gram，不是语义检索；
- 真实 LLM 的稳定性、token 成本与限流尚未做压力测试；
- 未做鉴权、审计、并发与流式输出。

这些局限在 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与 [docs/EVALUATION.md](docs/EVALUATION.md) 中有更详细的说明，也可以作为面试时的「改进方向」。

## 面试前必读

- [docs/INTERVIEW_GUIDE.md](docs/INTERVIEW_GUIDE.md)：3 分钟讲稿、25 个高频问题、演示脚本、禁忌话术；
- [docs/RESUME.md](docs/RESUME.md)：可直接改写的简历 bullets；
- [docs/EXTENSIONS.md](docs/EXTENSIONS.md)：把项目真正变成「你的项目」的 5 个动手任务。
