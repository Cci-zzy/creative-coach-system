"""界面层测试：用 Streamlit AppTest 真实跑一遍脚本。

重点覆盖三件在纯单元测试里看不见的事：
  1. 三栏能完整渲染（含 graphviz 图），空状态不崩；
  2. 聊天输入 → 引擎 → 右栏状态刷新的闭环；
  3. 工作记忆改写不会触发无限 rerun（规范化后文本与用户输入不相等的情况）。
"""
import os
import sys
from pathlib import Path

os.environ["MOCK_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from streamlit.testing.v1 import AppTest

from core.schema import CognitiveState, Element, Relation, Tension, ORIGIN_USER

APP = str(ROOT / "app.py")


def _fresh():
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["view"] = "workbench"
    at.run()
    return at


def test_home_does_not_start_a_session_and_workbench_can_return():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception and not at.chat_input
    assert "engine" not in at.session_state

    at.query_params["view"] = "workbench"
    at.run()
    session_id = at.session_state.state.session_id
    next(button for button in at.sidebar.button if button.label == "← 返回首页").click().run()
    assert not at.exception and not at.chat_input
    assert "view" not in at.query_params

    at.query_params["view"] = "workbench"
    at.run()
    assert at.session_state.state.session_id == session_id


def test_app_renders_without_exception():
    at = _fresh()
    assert not at.exception
    assert len(at.chat_input) == 1
    assert len(at.tabs) >= 5                      # 右栏五个标签页


def test_welcome_message_present():
    at = _fresh()
    welcome = at.session_state.messages[0]["content"]
    messages = at.main.get_by_key("workbench_messages")
    assert len(messages.chat_message) == 1
    assert messages.chat_message[0].markdown[0].value == welcome


def test_chat_turn_updates_state_and_panels():
    at = _fresh()
    at.chat_input[0].set_value("我想设计一个能激发创造力的AI").run()
    assert not at.exception
    state: CognitiveState = at.session_state.state
    assert state.turn == 1
    assert state.elements                          # 工作记忆被填充
    assert len(at.session_state.messages) >= 3     # 欢迎 + 用户 + 回复


def test_solution_request_is_parked_as_branch():
    at = _fresh()
    at.chat_input[0].set_value("帮我写一个完整方案吧").run()
    assert not at.exception
    state: CognitiveState = at.session_state.state
    assert state.branches, "索要方案时应生成想法分支而不是直接给方案"
    assert any("已存入想法分叉树" in m["content"]
               for m in at.session_state.messages if m["role"] == "assistant")


def test_stage_advance_button_disabled_until_criteria_met():
    at = _fresh()
    nxt = [b for b in at.button if "下一阶段" in b.label]
    assert nxt and nxt[0].disabled       # 空状态下不可推进


def test_one_turn_no_longer_clears_stage1():
    """回归自真实会话 s_8f8066e7：一句话就让阶段 1 全部达标。"""
    at = _fresh()
    at.chat_input[0].set_value("我想解决男朋友10天备考高数和模拟电路考试的问题").run()
    nxt = [b for b in at.button if "下一阶段" in b.label]
    assert nxt and nxt[0].disabled, "单轮输入不应让阶段 1 完成"


def test_stage_advance_enabled_and_generates_card():
    at = _fresh()
    for text in ("我想设计一个能激发大学生创造力的AI工具",
                 "现在的问题是学生习惯直接向AI要答案",
                 "我希望它能引导学生自己想，但不知道怎么衡量效果"):
        at.chat_input[0].set_value(text).run()
    at.button(key="confirm_stage_items").click().run()
    nxt = [b for b in at.button if "下一阶段" in b.label]
    assert nxt and not nxt[0].disabled
    nxt[0].click().run()
    assert not at.exception
    assert at.session_state.state.stage == 2
    assert at.session_state.state.cards           # 推进后自动生成上一阶段卡片


def test_memory_edit_does_not_loop_when_text_is_normalized():
    """回归测试：张力改写会被拆成 pole_a/pole_b。

    若拿规范化后的文本与输入比较，两者永不相等 → 无限 rerun。
    这里输入一个不含 'vs' 的文本，最容易触发该问题。
    """
    at = _fresh()
    state: CognitiveState = at.session_state.state
    state.core_problem = "如何设计激发创造力的AI"
    state.tensions = [Tension(pole_a="效率提升", pole_b="独立思考", origin=ORIGIN_USER)]
    at.run()
    assert not at.exception

    key = f"ed_{state.tensions[0].id}_{state.revision}"
    box = at.text_input(key=key)
    box.set_value("这里没有分隔词")
    [b for b in at.button if b.label == "保存修改并查收" and state.tensions[0].id in b.key][0].click().run()
    assert not at.exception, "改写张力不应导致无限 rerun"
    assert state.tensions[0].pole_a == "这里没有分隔词"

    at.run()                                        # 再跑一次仍需稳定
    assert not at.exception


def test_memory_edit_is_logged_as_user_edit():
    at = _fresh()
    state: CognitiveState = at.session_state.state
    state.elements = [Element(name="用户", origin=ORIGIN_USER)]
    at.run()
    at.text_input(key=f"ed_{state.elements[0].id}_{state.revision}").set_value("使用者")
    [b for b in at.button if b.label == "保存修改并查收" and state.elements[0].id in b.key][0].click().run()
    assert not at.exception
    assert state.elements[0].name == "使用者"
    edits = [e for e in at.session_state.logger.events if e["event"] == "user_edit"]
    assert edits and edits[-1]["after"]["name"] == "使用者"
    assert at.session_state.logger.metrics()["用户主动修改次数"] >= 1


def test_rich_state_renders_all_tabs():
    at = _fresh()
    state: CognitiveState = at.session_state.state
    state.core_problem = "如何设计一个激发人自身创造力的AI"
    state.original_problem = "AI如何帮我产生创意"
    state.elements = [Element(name="用户", kind="人"), Element(name="AI", kind="物")]
    state.relations = [Relation(source="AI", target="用户", kind="冲突")]
    state.tensions = [Tension(pole_a="效率提升", pole_b="独立思考")]
    state.reframed_problem = "让AI帮助人更会创造"
    state.stage = 4
    at.run()
    assert not at.exception
    assert len(at.get("graphviz_chart")) >= 1   # 思维地图 / 分叉树 / 前后对比


def test_chat_scrolls_and_input_stays_in_chat_panel():
    """工作台栏内输入，使用原生消息滚动容器。"""
    at = _fresh()
    chat_panel = at.main.get_by_key("workbench_chat")
    messages = chat_panel.get_by_key("workbench_messages")
    assert not messages.proto.autoscroll
    assert len(messages.chat_message) == 1
    assert len(chat_panel.chat_input) == 1
    assert not messages.chat_input

    at.chat_input[0].set_value("如何让闲置的校园空间重新被使用？").run()
    assert at.main.get_by_key("workbench_messages").proto.autoscroll


def test_disengagement_is_detected_through_ui():
    at = _fresh()
    for text in ("我想解决男朋友10天备考高数的问题", "高等数学", "睡觉", "抄写"):
        at.chat_input[0].set_value(text).run()
    assert not at.exception
    logs = [e for e in at.session_state.logger.events if e["event"] == "user_input"]
    assert logs[-1]["engagement"] == "low"          # 系统察觉到用户在敷衍


def test_new_session_resets_state():
    at = _fresh()
    at.chat_input[0].set_value("第一个问题").run()
    old_id = at.session_state.state.session_id
    [b for b in at.button if "清空并新建会话" in b.label][0].click().run()
    assert not at.exception
    assert at.session_state.state.session_id != old_id
    assert at.session_state.state.turn == 0
