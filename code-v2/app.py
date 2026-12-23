"""结构重组式创造力教练工作台：可恢复、可确认、可追踪的 V2。"""
from __future__ import annotations

import json
import streamlit as st
import config
from core.engine import CoachEngine
from core.logger import SessionLogger, EV_SESSION_START
from core.schema import CognitiveState
from ui.homepage import render_homepage
from ui.panels import render_stage_panel, render_thought_panel
from ui.styles import CSS

st.set_page_config(page_title=config.APP_TITLE, page_icon=":material/orbit:", layout="wide", initial_sidebar_state="collapsed")
if st.query_params.get("view") != "workbench":
    if render_homepage():
        st.query_params["view"] = "workbench"
        st.rerun()
    st.stop()

st.html(CSS)
WELCOME = "我是你的**结构重组式创造力教练**。\n\n我们会一起看清问题、检验假设、探索新视角，并记录由你确认的变化。\n\n**你现在想探索的问题是什么？**"
STARTERS = (
    ("社团招新", "怎么让第一次参加社团的同学愿意再来？"),
    ("校园空间", "怎样让校园里闲置的空间重新被同学使用？"),
    ("小组合作", "怎样让小组讨论不再只有少数同学发言？"),
)


def fresh_engine():
    state = CognitiveState(messages=[{"role": "assistant", "content": WELCOME}],
                           research={"model": config.MODEL, "mock": config.MOCK_MODE,
                                     "app_version": config.APP_VERSION, "prompt_version": config.PROMPT_VERSION,
                                     "condition": "V2"})
    engine = CoachEngine(state, SessionLogger(state.session_id))
    engine.logger.log(EV_SESSION_START, **state.research)
    engine.checkpoint("session_start")
    return engine


def switch_engine(engine):
    # 清除上一会话的输入框值，避免恢复/新建后携带别人的草稿。
    for key in list(st.session_state):
        del st.session_state[key]
    st.session_state.engine = engine
    st.rerun()


if "engine" not in st.session_state:
    st.session_state.engine = fresh_engine()
engine: CoachEngine = st.session_state.engine
state, logger = engine.state, engine.logger
st.session_state.state = state
st.session_state.logger = logger
st.session_state.messages = state.messages

with st.sidebar:
    if st.button("← 返回首页"):
        del st.query_params["view"]
        st.rerun()
    st.markdown(f"### 🧭 {config.APP_TITLE}")
    st.caption(config.APP_SUBTITLE)
    if engine.client.mock:
        st.warning("离线示例模式：内容仅供演示，查收前仍需核对，不作为研究数据。")
    else:
        st.caption(f"模型：{engine.client.model}")
    with st.expander("恢复历史会话"):
        sessions = engine.store.list_sessions()
        options = [x["id"] for x in sessions]
        labels = {x["id"]: f"{x['created_at'][:16]} · 阶段{x['stage']} · {x['problem'][:24]}" for x in sessions}
        if options:
            chosen = st.selectbox("选择会话", options, format_func=labels.get, key="restore_choice")
            if st.button("载入会话", key="restore_session"):
                try:
                    switch_engine(CoachEngine.restore(chosen, config.SESSION_DIR))
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    st.error(f"无法恢复：{exc}")
        else:
            st.caption("还没有已保存会话。")
    with st.expander("实验信息与指标"):
        with st.form("research_info"):
            participant = st.text_input("匿名参与者编号", state.research.get("participant_id", ""))
            task = st.text_input("任务编号", state.research.get("task_id", ""))
            st.caption("实验条件：V2。模型、提示词和程序版本会自动记录。")
            if st.form_submit_button("保存实验信息"):
                state.research.update(participant_id=participant.strip(), task_id=task.strip())
                logger.log("research_metadata", metadata=state.research)
                engine.checkpoint("research_metadata")
                st.rerun()
        for k, v in logger.metrics().items():
            if not isinstance(v, dict):
                st.write(f"{k}：{v}")
    st.download_button("⬇ 导出完整会话（可留档）", json.dumps({"state": state.to_dict(), "events": logger.events}, ensure_ascii=False, indent=2),
                       file_name=f"session_{state.session_id}.json", mime="application/json")
    st.download_button("⬇ 导出认知状态（JSON）", json.dumps(state.to_dict(), ensure_ascii=False, indent=2),
                       file_name=f"cognitive_state_{state.session_id}.json", mime="application/json")
    st.download_button("⬇ 导出交互日志（JSONL）", "\n".join(json.dumps(e, ensure_ascii=False) for e in logger.events),
                       file_name=f"{state.session_id}.jsonl", mime="application/jsonl")
    st.caption(f"会话：{state.session_id} · 状态版本 {state.revision}")
    if st.button("清空并新建会话"):
        if engine.checkpoint("before_new_session"):
            switch_engine(fresh_engine())
        else:
            st.error("当前会话尚未保存，请先重试保存或导出。")

if engine.save_error:
    st.error("尚未保存：" + engine.save_error)
    if not engine.conflict and st.button("重试保存"):
        engine.checkpoint("save_retry")
        st.rerun()
    if engine.conflict:
        st.info("请通过侧栏恢复历史会话中的最新版本。当前内存内容仍可导出。")
        st.stop()
if logger.last_error:
    st.warning(logger.last_error)
    if st.button("重试写入交互日志"):
        logger.flush()
        st.rerun()

if state.pending_card and not engine.save_error:
    if engine.generate_card(state.pending_card):
        st.rerun()

mode = '<span class="workbench-mode">离线演示</span>' if engine.client.mock else ""
st.html(f"""
<header class="workbench-masthead">
    <div class="workbench-brand">
        <span class="brand-mark" aria-hidden="true"></span>
        <h1 lang="en">{config.APP_TITLE}</h1>
        <span class="workbench-location">工作台</span>
    </div>
    {mode}
</header>
""")

with st.container(key="workbench_layout", gap=None):
    left, center, right = st.columns([22, 50, 28], gap="small")
    with left, st.container(key="workbench_stage", gap="small"):
        render_stage_panel(engine, engine.evaluate_progress())
    with center, st.container(key="workbench_chat", gap="small"):
        if state.active_branch():
            st.caption("正在探索 " + state.active_branch().title)
        opening = state.turn == 0 and len(state.messages) == 1 and state.messages[0]["content"] == WELCOME
        with st.container(height=config.CHAT_HEIGHT, key="workbench_messages", border=False, autoscroll=not opening):
            if opening:
                st.html("""
                <div class="workbench-opening">
                    <h2>你想换个角度<br><span>看什么问题？</span></h2>
                    <p>从一个具体困惑开始，<br>认知教练会追问其中的关系，帮你看见还没有考虑过的可能。</p>
                </div>
                """)
            for message in state.messages:
                is_coach = message["role"] == "assistant"
                avatar = ":material/auto_awesome:" if is_coach else ":material/person:"
                with st.chat_message(message["role"], avatar=avatar):
                    st.html('<div class="chat-speaker">认知教练</div>' if is_coach
                            else '<div class="chat-speaker chat-user">你</div>')
                    st.markdown(message["content"])
        if state.pending_input:
            st.info("本轮输入已保存，模型回复尚未完成。")
            if st.button("重试本轮"):
                index = max((i for i, m in enumerate(state.messages) if m["role"] == "user"), default=len(state.messages))
                with st.spinner("正在重试…"):
                    engine.run_turn(state.pending_input, state.messages[:index], retry=True)
                st.rerun()
        blocked = bool(state.completed_at or state.pending_input or engine.save_error)
        if opening and not blocked:
            with st.container(key="workbench_starters", horizontal=True, gap="small"):
                for label, text in STARTERS:
                    if st.button(label, key=f"starter_{label}"):
                        st.session_state["workbench_prompt"] = text
        if prompt := st.chat_input("写下你想探索的问题…", key="workbench_prompt", disabled=blocked):
            with st.spinner("正在思考如何引导你…"):
                engine.run_turn(prompt, list(state.messages))
            st.rerun()
    with right, st.container(key="workbench_thought", gap="small"):
        render_thought_panel(engine)
