"""工具注册表：把模拟器能力包装成 LLM 可调用的 function calling 工具。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .models import ToolCall, ToolResult
from .network import NetworkSim
from .runbooks import RunbookIndex


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., Any]


class ToolRegistry:
    def __init__(self, sim: NetworkSim, runbooks: RunbookIndex):
        self.sim = sim
        self.runbooks = runbooks
        self._specs = self._build_specs()
        self._by_name = {spec.name: spec for spec in self._specs}

    def _build_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="list_alerts",
                description="查看当前所有活动告警。诊断开始时先调用它。",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=self.sim.list_alerts,
            ),
            ToolSpec(
                name="list_devices",
                description=(
                    "查看设备清单：设备名、角色、管理 IP。"
                    "不确定设备名时先调用它；get_device_status 等工具的 device 参数要传设备名而不是 IP。"
                ),
                parameters={"type": "object", "properties": {}, "required": []},
                handler=self.sim.list_devices,
            ),
            ToolSpec(
                name="get_device_status",
                description="查看设备整体状态：CPU、内存、接口 up/down、OSPF 邻居、最近日志。",
                parameters={
                    "type": "object",
                    "properties": {
                        "device": {"type": "string", "description": "设备名，例如 SW-ACC-02"},
                    },
                    "required": ["device"],
                },
                handler=self.sim.device_status,
            ),
            ToolSpec(
                name="get_interface_counters",
                description=(
                    "查看指定接口的详细计数器：MTU、双工、速率、CRC 错误、flap 次数、"
                    "广播包速率、STP 是否启用。对比链路两端时分别调用。"
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "device": {"type": "string", "description": "设备名"},
                        "interface": {"type": "string", "description": "接口名，例如 Gi0/0"},
                    },
                    "required": ["device", "interface"],
                },
                handler=self.sim.interface_counters,
            ),
            ToolSpec(
                name="get_config",
                description="按关键字返回设备配置片段（如 mtu、duplex、stp、acl、dns、ospf）。",
                parameters={
                    "type": "object",
                    "properties": {
                        "device": {"type": "string", "description": "设备名"},
                        "keyword": {
                            "type": "string",
                            "description": "可选关键字，大小写不敏感；为空时返回全部配置片段",
                        },
                    },
                    "required": ["device"],
                },
                handler=self.sim.get_config,
            ),
            ToolSpec(
                name="run_ping",
                description="模拟从源到目的的 ping，返回是否连通、丢包率、时延。源/目的可以是设备名、IP 或域名。",
                parameters={
                    "type": "object",
                    "properties": {
                        "src": {"type": "string", "description": "源设备名/IP"},
                        "dst": {"type": "string", "description": "目的设备名/IP/域名"},
                    },
                    "required": ["src", "dst"],
                },
                handler=self.sim.ping,
            ),
            ToolSpec(
                name="test_tcp_connect",
                description="模拟 TCP 端口探测，用于区分“三层可达”与“端口被 ACL 拦截/未监听”。",
                parameters={
                    "type": "object",
                    "properties": {
                        "src": {"type": "string", "description": "源设备名/IP"},
                        "dst": {"type": "string", "description": "目的设备名/IP"},
                        "port": {"type": "integer", "description": "TCP 端口，例如 443"},
                    },
                    "required": ["src", "dst", "port"],
                },
                handler=self.sim.test_tcp_connect,
            ),
            ToolSpec(
                name="search_runbooks",
                description="检索运维 Runbook，返回最相关的条目 id、标题与摘要。结论中应引用命中的 Runbook id。",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "检索关键词，如 OSPF neighbor ExStart MTU"},
                        "top_k": {"type": "integer", "description": "返回条数，默认 2"},
                    },
                    "required": ["query"],
                },
                handler=self.runbooks.search,
            ),
        ]

    def openai_tools(self) -> list[dict]:
        """转换成 OpenAI / DeepSeek function calling 的 tools 参数格式。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._specs
        ]

    def tool_names(self) -> list[str]:
        return [spec.name for spec in self._specs]

    def execute(self, call: ToolCall) -> ToolResult:
        spec = self._by_name.get(call.name)
        if spec is None:
            return ToolResult(call.id, call.name, False, error=f"unknown tool: {call.name}")
        try:
            output = spec.handler(**(call.arguments or {}))
        except Exception as exc:  # 参数错误、设备不存在等
            return ToolResult(call.id, call.name, False, error=f"{type(exc).__name__}: {exc}")
        if output is None:
            return ToolResult(call.id, call.name, False, error="device or interface not found")
        return ToolResult(call.id, call.name, True, output=output)
