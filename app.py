"""Streamlit 演示界面：选择故障场景 → 运行 Agent → 查看工具轨迹与诊断结论。

运行：
    streamlit run app.py
"""
from __future__ import annotations

import json
import os

import streamlit as st

from netops_agent.config import load_dotenv
from netops_agent.data import load_scenarios
from netops_agent.runtime import run_scenario

load_dotenv()
st.set_page_config(page_title="NetOps Copilot", page_icon="🛠️", layout="wide")


@st.cache_data
def get_scenarios():
    return load_scenarios()


def render_trace(run) -> None:
    for step in run.steps:
        st.markdown(f"**Step {step.step}**")
        if step.tool_calls:
            for call, result in zip(step.tool_calls, step.tool_results):
                st.code(
                    f"{call.name}({json.dumps(call.arguments, ensure_ascii=False)})",
                    language="python",
                )
                if result.ok:
                    st.json(result.output, expanded=False)
                else:
                    st.error(result.error)
        else:
            st.caption("输出最终诊断")


scenarios = get_scenarios()
labels = {s["id"]: f"{s['id']} · {s['title']}" for s in scenarios}


def _has_llm_key() -> bool:
    """本地 .env、环境变量、Streamlit secrets 任意一处有 Key 即可。"""
    if os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY"):
        return True
    try:
        secret = st.secrets.get("LLM_API_KEY") or st.secrets.get("DEEPSEEK_API_KEY")
    except Exception:
        secret = ""
    if secret:
        os.environ["LLM_API_KEY"] = str(secret)
        return True
    return False


llm_available = _has_llm_key()


def _qp(name: str, default: str = "") -> str:
    """读取 URL 查询参数；重复参数取第一个。"""
    try:
        value = st.query_params.get(name, default)
    except Exception:
        return default
    if isinstance(value, list):
        return value[0] if value else default
    return value or default


qp_scenario = _qp("scenario", list(labels)[0])
qp_provider = _qp("provider", "mock")
qp_autorun = _qp("autorun") in ("1", "true", "yes")
if qp_scenario not in labels:
    qp_scenario = list(labels)[0]
if not llm_available:
    qp_provider = "mock"

with st.sidebar:
    st.title("NetOps Copilot")
    st.caption("网络故障诊断智能体 · Function Calling")
    selected_id = st.selectbox(
        "选择故障场景",
        list(labels),
        index=list(labels).index(qp_scenario),
        format_func=lambda x: labels[x],
    )
    mode_options = ["离线规则（免 API）"]
    if llm_available:
        mode_options.append("真实 LLM（需 .env）")
    mode = st.radio(
        "规划器",
        mode_options,
        index=1 if (llm_available and qp_provider == "llm") else 0,
    )
    provider = "mock" if mode.startswith("离线") else "llm"
    max_steps = st.slider("最大步数", 3, 16, 12)
    run_clicked = st.button("开始诊断", type="primary", use_container_width=True)
    st.divider()
    llm_note = (
        "- 真实 LLM 模式读取 `.env` 中的 `LLM_API_KEY`（或 `DEEPSEEK_API_KEY`）"
        if llm_available
        else "- 当前环境未配置 LLM Key，仅提供离线规则演示"
    )
    st.markdown(
        "**说明**\n"
        "- 离线规则规划器用于 Demo/回归测试，不代表模型能力\n"
        f"{llm_note}\n"
        "- 所有设备与故障均为内置模拟数据，不连接真实网络\n"
        "- 支持 URL 参数自动运行：`?scenario=s4_acl_block&provider=mock&autorun=1`"
    )

scenario = next(s for s in scenarios if s["id"] == selected_id)

st.title(f"🛠️ {scenario['title']}")
st.markdown(f"**故障工单**：{scenario['ticket']}")

left, right = st.columns(2)
with left:
    st.subheader("活动告警")
    for alert in scenario["alerts"]:
        st.markdown(f"- `{alert['severity']}` **{alert['device']}**：{alert['message']}")
with right:
    st.subheader("说明")
    st.markdown(
        "- Agent 会先看告警，再检索 Runbook，然后检查设备/接口/配置，必要时做 ping 与 TCP 探测。\n"
        "- 每一步调用了什么工具、返回了什么，都可以在下方轨迹里看到。"
    )

state_key = f"{selected_id}:{provider}:{max_steps}"
auto_key = f"{selected_id}:{provider}"
auto_run = qp_autorun and st.session_state.get("autorun_key") != auto_key
if run_clicked or auto_run:
    with st.spinner("Agent 正在思考并调用工具……"):
        st.session_state["last_run"] = run_scenario(
            scenario, provider=provider, max_steps=max_steps
        )
        st.session_state["last_run_key"] = state_key
        st.session_state["autorun_key"] = auto_key

run = st.session_state.get("last_run") if st.session_state.get("last_run_key") == state_key else None

if run is not None:
    st.divider()
    if run.error:
        st.error(run.error)
    if run.diagnosis:
        diagnosis = run.diagnosis
        col1, col2, col3 = st.columns(3)
        col1.metric("工具调用", run.tool_call_count)
        col2.metric("耗时", f"{run.elapsed_ms:.1f} ms")
        col3.metric("置信度", diagnosis.confidence)

        st.subheader("根因")
        st.markdown(f"> {diagnosis.root_cause}")

        col_ev, col_fix = st.columns(2)
        with col_ev:
            st.subheader("证据")
            for item in diagnosis.evidence:
                st.markdown(f"- {item}")
        with col_fix:
            st.subheader("处置建议")
            for item in diagnosis.remediation:
                st.markdown(f"- {item}")

        st.markdown(f"**引用 Runbook**：{', '.join(diagnosis.cited_runbooks) or '无'}")

    with st.expander("查看工具调用轨迹", expanded=True):
        render_trace(run)
