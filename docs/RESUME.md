# 简历写法

## 1. 推荐的项目条目

**NetOps Copilot — 网络故障诊断智能体** | 2026.12 | Python · Function Calling · Agent · Streamlit

- 实现 Function Calling Agent 主循环：规划 → 工具调用 → 观察回填 → 结构化诊断，支持最大步数保护、工具异常回传与 JSON 容错解析
- 封装 8 个运维工具（告警、设备清单、设备状态、接口计数、配置、ping、TCP 探测、Runbook 检索），基于拓扑图 BFS 实现 10 台设备、10 条链路的连通性模拟，覆盖 OSPF MTU、双工不匹配、STP 环路、ACL 拒绝、DNS 不可达 5 类故障
- 设计 5 个故障场景与 31 个单元测试，搭建离线评测，度量根因命中、Runbook 引用与工具召回；接入 OpenAI 兼容接口（DeepSeek），规则规划器保证无 Key 可演示
- 在 DeepSeek `deepseek-chat` 上实测 5 个场景：根因关键点 4/5~5/5（多次运行）、Runbook 引用 5/5、工具召回 100%、0 错误
- 使用 Streamlit 实现可视化 Demo，展示每步工具调用与证据链

以上真实模型数字来自 2026-12-26 至 2026-12-28 的多次运行；面试前请自己重跑一遍 `--provider llm` 并保留报告（**数字必须是你自己跑出来的**）。

## 2. 可以放在主简历里的表述

- 顶部链接：GitHub 仓库 `https://github.com/87u0/netops-agent`、在线 Demo `https://www.modelscope.cn/studios/huzhoajun/netops-copilot`、60 秒演示视频
- 技能栏新增：`Function Calling`、`Agent`、`JSON Schema`、`OpenAI 兼容 API`、`Streamlit`（只写你能答上来的）
- 自我评价可写：网络工程背景 + 大模型应用开发实践，能把专业场景拆成工具与流程

## 3. 不要这样写

- 不要写「熟练 / 精通 Agent」——你有一个手写项目，不等于精通；写「完成」或「实现」；
- 不要把 mock 的 100% 写成模型准确率；
- 不要写「已接入生产网络 / 支持所有厂商设备」；
- 不要写「独立开发」但面试讲不清——**讲不清会比不写更糟**。

## 4. 关于「用 AI 辅助」

- 简历不必专门写「用 AI 生成」，但面试被问时要如实说：用 AI 编程工具辅助，架构、场景、调试、验证是自己做的；
- 前提是你能讲清：`agent.py` 的循环、`tools.py` 的工具注册、`network.py` 的 BFS，以及你改过/验证过的地方；
- 面试前把 [INTERVIEW_GUIDE.md](INTERVIEW_GUIDE.md) 的 25 个问题过一遍，至少能答 20 个。

## 5. Boss 打招呼（这一项）

> HR您好，我是九江学院网络工程27届本科生胡朝俊，应聘AI应用开发实习。我做了一个网络故障诊断Agent（NetOps Copilot）：用Function Calling让模型调用8个运维工具，支持5类故障场景，有31个单元测试和离线评测，并在DeepSeek上实测过，GitHub已开源：https://github.com/87u0/netops-agent 。我熟悉Python、HTTP API、Function Calling，可立即到岗、实习6个月以上。方便发您简历和Demo吗？

可按岗位替换关键词：`Function Calling / Agent / RAG / Python`。
