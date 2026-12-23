"""界面验收：完整收尾、恢复、分支、确认和用户修订。"""
from pathlib import Path
from streamlit.testing.v1 import AppTest
from tests.test_v21 import to_stage4, confirm4, validation

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def fresh():
    app = AppTest.from_file(APP, default_timeout=60)
    app.query_params["view"] = "workbench"
    return app.run()


def test_final_button_completes_and_persists_report():
    at = fresh()
    engine = at.session_state.engine
    to_stage4(engine);confirm4(engine);engine.advance_stage();engine.generate_card(4);validation(engine)
    at.run()
    finish = [b for b in at.button if b.label == "完成 ✓"][0]
    assert finish.disabled
    at.button(key="confirm_stage").click().run()
    finish = [b for b in at.button if b.label == "完成 ✓"][0]
    assert not finish.disabled
    finish.click().run()
    assert not at.exception
    assert engine.state.completed_at and engine.state.card_for_stage(5) and engine.state.report
    assert at.chat_input[0].disabled


def test_restore_after_new_session_keeps_messages_and_state():
    at = fresh()
    at.chat_input[0].set_value("我想研究怎样帮助学生重新理解开放式问题").run()
    old_id = at.session_state.state.session_id
    old_messages = list(at.session_state.state.messages)
    [b for b in at.button if b.label == "清空并新建会话"][0].click().run()
    assert at.session_state.state.session_id != old_id
    at.selectbox(key="restore_choice").set_value(old_id).run()
    at.button(key="restore_session").click().run()
    assert not at.exception
    assert at.session_state.state.session_id == old_id
    assert at.session_state.state.messages == old_messages


def test_branch_buttons_start_exploration_and_return():
    at = fresh()
    at.text_input(key="new_branch_title").set_value("角色扮演")
    at.text_input(key="new_branch_summary").set_value("让学生与老师互换角色重新理解问题")
    [b for b in at.button if b.label == "保存分支"][0].click().run()
    branch = at.session_state.state.branches[0]
    at.button(key=f"br_{branch.id}_exploring").click().run()
    assert not at.exception and at.session_state.state.active_branch_id == branch.id
    assert "角色扮演" in at.session_state.state.messages[-1]["content"]
    at.button(key="return_branch").click().run()
    assert not at.session_state.state.active_branch_id and branch.status == "parked"


def test_user_can_edit_and_confirm_same_mapping_in_ui():
    at = fresh()
    engine = at.session_state.engine
    from core.memory import apply_updates
    apply_updates(engine.state, {"analogies":[{"source_domain":"健身教练"}]}, 1)
    item = engine.state.analogies[0]
    at.run()
    key = f"{item.id}_{engine.state.revision}"
    at.text_area(key=f"mapping_{key}").set_value("姿势纠正对应帮助用户检验自己的隐含假设")
    [b for b in at.button if b.label == "保存修改并查收" and item.id in b.key][0].click().run()
    assert not at.exception
    assert item.confirmed and item.origin == "co" and "隐含假设" in item.mapping


def test_validation_form_and_confirmation_are_separate_actions():
    at = fresh()
    engine = at.session_state.engine
    to_stage4(engine);confirm4(engine);engine.advance_stage();at.run()
    from ui.panels import VALIDATION_LABELS
    for field in VALIDATION_LABELS:
        at.text_area(key=f"val_{field}_{engine.state.revision}").set_value("这是一段用户填写的具体判断与例子")
    [b for b in at.button if b.label == "保存验证结果"][0].click().run()
    assert not at.exception and not engine.state.stage_confirmed(5)
    at.button(key="confirm_stage").click().run()
    assert engine.state.stage_confirmed(5)
