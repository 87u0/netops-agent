"""Planner（规划器）：决定每一步调用什么工具，或输出最终诊断。

本项目提供两种实现：
- RuleBasedPlanner：离线规则规划器，保证 Demo/测试可复现，不代表模型能力；
- OpenAICompatiblePlanner：通过 HTTP 调用任意 OpenAI 兼容接口（DeepSeek 等）做 function calling。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .config import LLMConfig
from .models import PlannerResponse, ToolCall

SYSTEM_PROMPT = """你是 NetOps Copilot，一名网络运维故障诊断助手。你的结论必须基于工具返回的证据，不能凭空猜测。

工作方法：
1. 先用 list_alerts 查看当前告警；不确定设备名时用 list_devices 查设备清单。
2. 用 search_runbooks 检索相关 Runbook。
3. 用 get_device_status / get_interface_counters / get_config 检查相关设备与接口；涉及链路时要对比两端。device 参数使用设备名（不要传 IP）。
4. 用 run_ping / test_tcp_connect 验证连通性。注意：能 ping 通不代表 TCP 端口通。
5. 证据足够后停止调用工具，只输出 JSON，不要 Markdown 代码块，格式：
{"root_cause": "根因", "evidence": ["证据1", "证据2"], "remediation": ["处置1", "处置2"], "confidence": "high|medium|low", "cited_runbooks": ["runbook-id"]}

约束：
- 设备名、接口名必须来自工具输出或工单，不要编造。
- 最多 12 步，不要重复调用相同参数的工具。
- root_cause 要具体到设备、接口、配置或链路，不要只说“网络故障”。"""


def _diag(
    root_cause: str,
    evidence: list[str],
    remediation: list[str],
    runbook: str,
    confidence: str = "high",
) -> dict[str, Any]:
    return {
        "root_cause": root_cause,
        "evidence": evidence,
        "remediation": remediation,
        "confidence": confidence,
        "cited_runbooks": [runbook] if runbook else [],
    }


_PLANS: list[dict[str, Any]] = [
    {
        "match": ("OSPF", "邻居"),
        "calls": [
            ("list_alerts", {}),
            ("search_runbooks", {"query": "OSPF neighbor stuck ExStart MTU mismatch", "top_k": 2}),
            ("get_device_status", {"device": "R-EDGE-01"}),
            ("get_interface_counters", {"device": "R-EDGE-01", "interface": "Gi0/0"}),
            ("get_interface_counters", {"device": "SW-CORE-01", "interface": "Gi0/1"}),
            ("get_config", {"device": "R-EDGE-01", "keyword": "mtu"}),
            ("get_config", {"device": "SW-CORE-01", "keyword": "mtu"}),
        ],
        "diagnosis": _diag(
            "R-EDGE-01 的 Gi0/0 接口 MTU 为 1400，而 SW-CORE-01 的 Gi0/1 接口 MTU 为 1500；"
            "两端 MTU 不一致导致 OSPF 邻居卡在 ExStart，无法建立 Full 邻接。",
            [
                "告警 A-1001：R-EDGE-01 的 OSPF 邻居 10.0.0.1 在 Gi0/0 上卡在 ExStart",
                "接口计数：R-EDGE-01 Gi0/0 MTU=1400；SW-CORE-01 Gi0/1 MTU=1500",
                "Runbook ospf-mtu-mismatch：MTU 不一致会导致 OSPF 邻接卡在 ExStart/Exchange",
            ],
            [
                "将链路两端接口 MTU 统一为 1500（或统一为 1400）",
                "在 R-EDGE-01 上 reset ospf process，或对 Gi0/0 执行 shutdown / no shutdown",
                "确认 OSPF 邻居恢复 Full，并检查路由表是否重新学习",
            ],
            "ospf-mtu-mismatch",
        ),
    },
    {
        "match": ("掉线", "up/down", "抖动"),
        "calls": [
            ("list_alerts", {}),
            ("search_runbooks", {"query": "interface flap CRC errors duplex mismatch", "top_k": 2}),
            ("get_device_status", {"device": "SW-ACC-01"}),
            ("get_interface_counters", {"device": "SW-ACC-01", "interface": "Gi0/0"}),
            ("get_interface_counters", {"device": "SW-AGG-01", "interface": "Gi0/1"}),
            ("get_config", {"device": "SW-ACC-01", "keyword": "duplex"}),
            ("get_config", {"device": "SW-AGG-01", "keyword": "duplex"}),
        ],
        "diagnosis": _diag(
            "SW-AGG-01 的 Gi0/1 双工为 half，SW-ACC-01 的 Gi0/0 为 full，两端双工不匹配，"
            "导致 CRC 错误与链路频繁 up/down。",
            [
                "告警 A-2001：SW-ACC-01 的 Gi0/0 在 5 分钟内 flap 7 次，CRC 错误 1287",
                "接口计数：SW-ACC-01 Gi0/0 duplex=full，CRC=1287，flap_count=7",
                "接口计数：SW-AGG-01 Gi0/1 duplex=half",
                "Runbook interface-flap-duplex：双工不匹配会产生 CRC 错误与链路抖动",
            ],
            [
                "两端统一 duplex/speed（双端 auto，或双端固定为同一值）",
                "更换劣化的网线/光模块并观察 CRC 是否停止增长",
                "观察 5 分钟，确认 flap 计数清零、用户掉线消失",
            ],
            "interface-flap-duplex",
        ),
    },
    {
        "match": ("CPU", "广播", "卡顿"),
        "calls": [
            ("list_alerts", {}),
            ("search_runbooks", {"query": "broadcast storm STP loop high CPU", "top_k": 2}),
            ("get_device_status", {"device": "SW-ACC-02"}),
            ("get_interface_counters", {"device": "SW-ACC-02", "interface": "Gi0/1"}),
            ("get_interface_counters", {"device": "SW-ACC-01", "interface": "Gi0/1"}),
            ("get_config", {"device": "SW-ACC-02", "keyword": "stp"}),
            ("get_config", {"device": "SW-ACC-01", "keyword": "stp"}),
        ],
        "diagnosis": _diag(
            "SW-ACC-02 的 Gi0/1 与 SW-ACC-01 的 Gi0/1 形成冗余链路，但 SW-ACC-02 的 Gi0/1 "
            "关闭了 STP（stp disable），产生二层环路和广播风暴，导致 CPU 持续飙升。",
            [
                "告警 A-3001：SW-ACC-02 CPU 93%；A-3002：Gi0/1 广播 45000 pps",
                "接口计数：SW-ACC-02 Gi0/1 broadcast_per_sec=45000，stp=False",
                "配置对比：SW-ACC-02 Gi0/1 stp disable；SW-ACC-01 Gi0/1 stp enable",
                "Runbook broadcast-storm-loop：二层环路会引发广播风暴与 CPU 飙升",
            ],
            [
                "在 SW-ACC-02 的 Gi0/1 启用 STP/RSTP，或 shutdown 该冗余链路",
                "接入端口配置 BPDU Guard / 边缘端口，防止再次形成环路",
                "确认 CPU 与广播包速率回落，再恢复冗余链路",
            ],
            "broadcast-storm-loop",
        ),
    },
    {
        "match": ("HTTPS", "443", "ACL"),
        "calls": [
            ("list_alerts", {}),
            ("search_runbooks", {"query": "ACL deny tcp 443 https", "top_k": 2}),
            ("run_ping", {"src": "PC-USER-01", "dst": "SRV-APP-01"}),
            ("test_tcp_connect", {"src": "PC-USER-01", "dst": "SRV-APP-01", "port": 443}),
            ("get_config", {"device": "FW-01", "keyword": "acl"}),
        ],
        "diagnosis": _diag(
            "FW-01 的 ACL 3010 第 5 条拒绝（deny）了 10.10.20.0/24 访问 SRV-APP-01 的 443 端口；"
            "ICMP 不受该规则影响，因此能 ping 通但 HTTPS 打不开。",
            [
                "告警 A-4001：ACL 3010 rule 5 denied tcp 10.10.20.0/24 -> 10.0.0.10:443",
                "run_ping：PC-USER-01 -> SRV-APP-01 丢包 0%，三层可达",
                "test_tcp_connect：443 未连通，原因 denied by FW-01 rule 5 (ACL)",
                "配置：FW-01 acl 3010 中存在 rule 5 deny tcp 10.10.20.0/24 -> SRV-APP-01 eq 443",
            ],
            [
                "在 ACL 3010 中、该 deny 规则之前插入允许 10.10.20.0/24 访问 10.0.0.10:443 的规则",
                "或收窄 deny 规则范围，确认不误伤其他业务",
                "验证 HTTPS 恢复，且 ACL deny 计数不再增长",
            ],
            "acl-deny-https",
        ),
    },
    {
        "match": ("域名", "DNS", "解析"),
        "calls": [
            ("list_alerts", {}),
            ("search_runbooks", {"query": "DNS unreachable domain resolution failed", "top_k": 2}),
            ("run_ping", {"src": "PC-USER-01", "dst": "10.0.0.10"}),
            ("run_ping", {"src": "PC-USER-01", "dst": "www.example.com"}),
            ("get_device_status", {"device": "DNS-01"}),
            ("get_config", {"device": "SW-CORE-01", "keyword": "dns"}),
        ],
        "diagnosis": _diag(
            "SW-CORE-01 与 DNS-01 之间的链路 L9 中断，DNS 服务器 10.0.0.53 不可达，"
            "导致域名解析失败；业务服务器 IP 直连仍正常。",
            [
                "告警 A-5001：DNS 服务器 10.0.0.53 unreachable，53/UDP 查询超时",
                "run_ping 10.0.0.10：成功，说明业务 IP 直连正常",
                "run_ping www.example.com：DNS resolution failed",
                "DNS-01 的 eth0 状态 down（链路 L9 中断）；DHCP 下发的 DNS 为 10.0.0.53",
                "Runbook dns-unreachable：IP 直连正常但域名失败，问题在 DNS 链路或服务",
            ],
            [
                "恢复 SW-CORE-01 与 DNS-01 之间的链路 L9，或恢复 DNS 服务",
                "确认 DHCP 下发的 DNS 地址指向可用服务器",
                "临时可在终端切换为可用 DNS 验证解析恢复",
            ],
            "dns-unreachable",
        ),
    },
]

_FALLBACK_PLAN = {
    "calls": [
        ("list_alerts", {}),
        ("search_runbooks", {"query": "", "top_k": 2}),
    ],
    "diagnosis": _diag(
        "当前工单未匹配内置的故障模式，需要结合告警、设备状态与配置进一步人工分析。",
        ["已读取告警并检索 Runbook，但没有命中明确的已知模式"],
        ["补充设备状态、接口计数与配置片段", "人工复核告警上下文与变更记录"],
        "",
        confidence="low",
    ),
}


def _extract_ticket(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            text = str(message.get("content", ""))
            return text.replace("故障工单：", "", 1).strip()
    return ""


def _choose_plan(ticket: str) -> dict[str, Any]:
    for plan in _PLANS:
        if any(keyword in ticket for keyword in plan["match"]):
            return plan
    fallback = dict(_FALLBACK_PLAN)
    fallback["calls"] = [
        ("list_alerts", {}),
        ("search_runbooks", {"query": ticket, "top_k": 2}),
    ]
    return fallback


class RuleBasedPlanner:
    """离线规则规划器：按工单关键词回放预设的诊断路径。

    仅用于 Demo、单元测试和评测脚本的回归基线；它不是“模型”，
    其结果不能当作大模型效果。真实效果请使用 OpenAICompatiblePlanner。
    """

    def __init__(self) -> None:
        self._plan: dict[str, Any] | None = None
        self._index = 0

    def reset(self) -> None:
        self._plan = None
        self._index = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict]) -> PlannerResponse:
        if self._plan is None:
            self._plan = _choose_plan(_extract_ticket(messages))
        calls = self._plan["calls"]
        if self._index < len(calls):
            name, arguments = calls[self._index]
            self._index += 1
            return PlannerResponse(
                tool_calls=[
                    ToolCall(
                        id=f"rule_{self._index}",
                        name=name,
                        arguments=dict(arguments),
                    )
                ]
            )
        return PlannerResponse(content=json.dumps(self._plan["diagnosis"], ensure_ascii=False))


class OpenAICompatiblePlanner:
    """通过 OpenAI 兼容的 /chat/completions 接口做 function calling。"""

    def __init__(self, config: LLMConfig):
        self.config = config

    def reset(self) -> None:  # 无状态，保留统一接口
        return None

    def complete(self, messages: list[dict[str, Any]], tools: list[dict]) -> PlannerResponse:
        if not self.config.api_key:
            raise RuntimeError(
                "缺少 LLM API Key：请复制 .env.example 为 .env，并填写 LLM_API_KEY（或 DEEPSEEK_API_KEY）"
            )

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.config.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.0,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"LLM API 调用失败：HTTP {exc.code}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM API 网络错误：{exc.reason}") from exc

        try:
            message = data["choices"][0]["message"] or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"LLM API 返回格式异常：{data}") from exc

        tool_calls: list[ToolCall] = []
        for index, raw_call in enumerate(message.get("tool_calls") or []):
            function = raw_call.get("function", {}) or {}
            raw_arguments = function.get("arguments", "{}")
            if isinstance(raw_arguments, str):
                try:
                    arguments = json.loads(raw_arguments)
                except json.JSONDecodeError:
                    arguments = {}
            else:
                arguments = raw_arguments
            if not isinstance(arguments, dict):
                arguments = {}
            tool_calls.append(
                ToolCall(
                    id=raw_call.get("id") or f"call_{index + 1}",
                    name=function.get("name", ""),
                    arguments=arguments,
                )
            )
        return PlannerResponse(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            raw=message,
        )
