"""核心数据模型：工具调用、执行轨迹、诊断结果。"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass
class ToolCall:
    """一次工具调用请求（对应 OpenAI function calling 的 tool_call）。"""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """一次工具调用的执行结果。"""

    call_id: str
    name: str
    ok: bool
    output: Any = None
    error: str = ""


@dataclass
class TraceStep:
    """Agent 的一步：模型回复 + 该步触发的工具调用与结果。"""

    step: int
    assistant_text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)


@dataclass
class Diagnosis:
    """Agent 最终输出的结构化诊断。"""

    root_cause: str
    evidence: list[str] = field(default_factory=list)
    remediation: list[str] = field(default_factory=list)
    confidence: str = "medium"
    cited_runbooks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentRun:
    """一次完整诊断的轨迹与结果。"""

    ticket: str
    scenario_id: str = ""
    steps: list[TraceStep] = field(default_factory=list)
    diagnosis: Optional[Diagnosis] = None
    tool_call_count: int = 0
    elapsed_ms: float = 0.0
    error: str = ""

    @property
    def called_tools(self) -> list[str]:
        return [c.name for s in self.steps for c in s.tool_calls]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticket": self.ticket,
            "scenario_id": self.scenario_id,
            "steps": [
                {
                    "step": s.step,
                    "assistant_text": s.assistant_text,
                    "tool_calls": [asdict(c) for c in s.tool_calls],
                    "tool_results": [asdict(r) for r in s.tool_results],
                }
                for s in self.steps
            ],
            "diagnosis": self.diagnosis.to_dict() if self.diagnosis else None,
            "tool_call_count": self.tool_call_count,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "error": self.error,
        }


@dataclass
class PlannerResponse:
    """Planner（模型）的一次回复：要么调用工具，要么给出最终答案。"""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Optional[dict] = None

    def to_assistant_message(self) -> dict[str, Any]:
        """转换成 OpenAI 兼容的 assistant message，便于回填上下文。"""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {
                        "name": c.name,
                        "arguments": json.dumps(c.arguments, ensure_ascii=False),
                    },
                }
                for c in self.tool_calls
            ]
        return msg
