"""命令行入口：单场景诊断 / 全场景回归 / 查看场景列表。"""
from __future__ import annotations

import argparse
import json
import sys

from .data import get_scenario, load_scenarios
from .runtime import run_scenario


def _preview(value, limit: int = 420) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + " ...(截断)"


def render_run(run) -> str:
    lines = ["=" * 72]
    lines.append(f"场景：{run.scenario_id or '-'}")
    lines.append(f"工单：{run.ticket}")
    lines.append("=" * 72)
    for step in run.steps:
        if step.tool_calls:
            lines.append(f"[Step {step.step}] 调用 {len(step.tool_calls)} 个工具")
            for call, result in zip(step.tool_calls, step.tool_results):
                lines.append(f"  -> {call.name}({json.dumps(call.arguments, ensure_ascii=False)})")
                status = "OK" if result.ok else "ERROR"
                payload = result.output if result.ok else result.error
                lines.append(f"     {status}: {_preview(payload)}")
        else:
            lines.append(f"[Step {step.step}] 输出最终诊断")
    lines.append("-" * 72)
    if run.diagnosis:
        d = run.diagnosis
        lines.append(f"根因：{d.root_cause}")
        lines.append("证据：")
        lines.extend(f"  - {item}" for item in d.evidence)
        lines.append("处置建议：")
        lines.extend(f"  - {item}" for item in d.remediation)
        lines.append(f"置信度：{d.confidence}")
        lines.append(f"引用 Runbook：{', '.join(d.cited_runbooks) or '-'}")
    if run.error:
        lines.append(f"错误：{run.error}")
    lines.append(f"工具调用：{run.tool_call_count} 次 | 耗时：{run.elapsed_ms:.1f} ms")
    return "\n".join(lines)


def render_summary(run) -> str:
    root = run.diagnosis.root_cause if run.diagnosis else ""
    root = root if len(root) <= 80 else root[:80] + "..."
    citation = ", ".join(run.diagnosis.cited_runbooks) if run.diagnosis else "-"
    return (
        f"{run.scenario_id:20} | 工具 {run.tool_call_count:2} | "
        f"runbook {citation:24} | {root or run.error}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="netops-copilot",
        description="NetOps Copilot：网络故障诊断智能体（支持离线 Mock 与真实 LLM）",
    )
    parser.add_argument("-s", "--scenario", default="s1", help="场景 id 或前缀，默认 s1")
    parser.add_argument(
        "--provider", choices=["mock", "llm"], default="mock",
        help="mock=离线规则规划器；llm=调用 OpenAI 兼容接口（需 .env）",
    )
    parser.add_argument("--list", action="store_true", help="列出所有内置场景")
    parser.add_argument("--all", action="store_true", help="依次运行所有场景")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON（含工具轨迹）")
    parser.add_argument("--max-steps", type=int, default=12, help="Agent 最大步数，默认 12")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list:
        for scenario in load_scenarios():
            print(f"{scenario['id']:22} {scenario['title']}")
        return 0

    if args.all:
        results = []
        for scenario in load_scenarios():
            run = run_scenario(scenario, provider=args.provider, max_steps=args.max_steps)
            results.append(run)
            if not args.json:
                print(render_summary(run))
        if args.json:
            print(json.dumps([run.to_dict() for run in results], ensure_ascii=False, indent=2))
        return 1 if any(run.error for run in results) else 0

    try:
        scenario = get_scenario(args.scenario)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    run = run_scenario(scenario, provider=args.provider, max_steps=args.max_steps)
    if args.json:
        print(json.dumps(run.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render_run(run))
    return 1 if run.error else 0


if __name__ == "__main__":
    raise SystemExit(main())
