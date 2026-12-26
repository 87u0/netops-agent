"""Agent 主循环：规划 → 调工具 → 回填观察 → 再规划，直到输出最终诊断。"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from .models import AgentRun, Diagnosis, TraceStep
from .planner import SYSTEM_PROMPT


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [value]
    return [str(value)]


def parse_diagnosis(text: str) -> Diagnosis:
    """解析模型最终输出的 JSON；容忍 ```json 代码块和前后说明文字。"""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    start, end = raw.find("{"), raw.rfind("}")
    candidate = raw[start : end + 1] if start != -1 and end > start else raw
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return Diagnosis(
            root_cause=raw or "（模型未返回内容）",
            evidence=["模型输出不是合法 JSON，已按纯文本处理"],
            confidence="low",
        )

    if not isinstance(data, dict):
        return Diagnosis(root_cause=raw, evidence=["模型输出不是 JSON 对象"], confidence="low")

    return Diagnosis(
        root_cause=str(data.get("root_cause") or "").strip() or "（模型未给出根因）",
        evidence=_as_list(data.get("evidence")),
        remediation=_as_list(data.get("remediation")),
        confidence=str(data.get("confidence") or "medium").strip().lower(),
        cited_runbooks=_as_list(data.get("cited_runbooks")),
    )


class Agent:
    def __init__(self, tools, planner, max_steps: int = 12):
        self.tools = tools
        self.planner = planner
        self.max_steps = max_steps

    def run(self, ticket: str, scenario_id: str = "") -> AgentRun:
        start = time.perf_counter()
        run = AgentRun(ticket=ticket, scenario_id=scenario_id)
        if hasattr(self.planner, "reset"):
            self.planner.reset()

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"故障工单：{ticket}"},
        ]

        try:
            for step in range(1, self.max_steps + 1):
                response = self.planner.complete(messages, self.tools.openai_tools())

                if response.tool_calls:
                    trace = TraceStep(step=step, assistant_text=response.content)
                    messages.append(response.to_assistant_message())
                    for call in response.tool_calls:
                        result = self.tools.execute(call)
                        trace.tool_calls.append(call)
                        trace.tool_results.append(result)
                        run.tool_call_count += 1
                        observation = (
                            json.dumps(result.output, ensure_ascii=False)
                            if result.ok
                            else json.dumps({"error": result.error}, ensure_ascii=False)
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call.id,
                                "content": observation,
                            }
                        )
                    run.steps.append(trace)
                else:
                    run.steps.append(TraceStep(step=step, assistant_text=response.content))
                    run.diagnosis = parse_diagnosis(response.content)
                    break
            else:
                run.error = f"超过最大步数 {self.max_steps}，仍未得到最终诊断"
        except Exception as exc:  # 网络错误、鉴权失败等
            run.error = f"{type(exc).__name__}: {exc}"

        run.elapsed_ms = (time.perf_counter() - start) * 1000
        return run
