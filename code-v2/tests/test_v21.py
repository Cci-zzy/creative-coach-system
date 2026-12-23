"""V2 审查问题回归：查收、证据、结构、生命周期和研究口径。"""
import copy
import json
from dataclasses import asdict
from pathlib import Path

import pytest
from core.engine import CoachEngine, engagement_level
from core.llm import LLMResult
from core.logger import SessionLogger
from core.memory import apply_updates
from core.schema import (CognitiveState, Element, Relation, Assumption, Analogy, Validation,
                         fingerprint, graph_diff)
from core.stages import get_stage, _is_shifted
from core.storage import SessionStore
from ui.mindmap import before_after
from analyze import summarize


@pytest.fixture
def coach(tmp_path):
    state = CognitiveState()
    return CoachEngine(state, SessionLogger(state.session_id, tmp_path))


def stage1(coach):
    for text in ("我想设计一个帮助大学生独立思考的AI工作台", "学生需要自己判断，老师希望看见思维过程", "我困惑的是怎样降低依赖，同时让引导更自然"):
        coach.run_turn(text, coach.state.messages)
    coach.confirm_stage_items()
    assert coach.advance_stage()
    coach.generate_card(1)


def to_stage4(coach):
    stage1(coach)
    for text in ("我默认方案越完整越有用", "以前我经常让模型提供更多步骤和细节", "但实际复杂内容会增加理解负担，需要用具体案例检验"):
        coach.run_turn(text, coach.state.messages)
    coach.confirm_stage_items()
    assert coach.advance_stage()
    coach.generate_card(2)
    for text in ("我想借助健身教练的类比理解这个问题", "教练纠正姿势对应引导用户检验固定假设，训练仍由用户完成"):
        coach.run_turn(text, coach.state.messages)
    coach.confirm_stage_items()
    assert coach.advance_stage()
    coach.generate_card(3)


def confirm4(coach):
    relation = coach.state.relations[0]
    coach.update_item("relations", relation.id, {"kind": "协作"})
    coach.update_fields({"reframed_problem": "让用户和AI协作检验假设，判断由用户完成",
                         "change_reason": "把原来的依赖关系改为协作检验关系，使用户需要主动提出自己的判断"})
    assert coach.confirm_stage()


def validation(coach):
    coach.update_fields({"validation": {
        "answers_original": "通过自己判断和检验回应独立思考的原始问题", "risks": "引导可能造成额外认知负担", "transfer": "写作辅导与科研选题",
        "success_example": "学生自己提出假设并解释为什么改变", "counterexample": "用户缺少背景知识无法理解类比", "next_test": "在同一任务中对比用户独立解释的完整程度"}})


def valid_reply(**kwargs):
    return {"intent": "answering", "action": "clarify", "expected_reply": "open", "respond": "我们先看这个判断的依据。",
            "return_note": "", "question": "你依据哪次经验作出这个判断？", "branch": None, "state_updates": {}, **kwargs}


class Replies:
    mock = True
    model = "test"
    def __init__(self, *values):
        self.values = list(values)
        self.calls = 0
    def chat(self, *args, **kwargs):
        value = self.values[min(self.calls, len(self.values)-1)]
        self.calls += 1
        if isinstance(value, LLMResult):
            return value
        return LLMResult(text=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                         mocked=True, usage={"total_tokens": 10})


def test_claim_updates_existing_assumption_with_evidence(coach):
    s = coach.state
    apply_updates(s, {"assumptions": [{"text": "完整方案一定更有用", "origin": "ai"}]}, 1)
    ident = s.assumptions[0].id
    text = "我原先确实默认完整方案一定更有用"
    apply_updates(s, {"assumptions": [{"id": ident, "text": "完整方案一定更有用", "origin": "co", "user_quote": text, "status": "challenged"}]}, 2, text)
    assert len(s.assumptions) == 1 and s.assumptions[0].origin == "co"
    assert s.assumptions[0].first_origin == "ai"
    assert not s.assumptions[0].confirmed
    assert s.assumptions[0].evidence[-1]["quote"] == text
    assert coach.confirm_item("assumptions", ident)
    assert s.owned_by_user(s.assumptions) == 1


def test_same_domain_mapping_is_merged_not_discarded(coach):
    s = coach.state
    apply_updates(s, {"analogies": [{"source_domain": "健身教练", "origin": "ai"}]}, 1)
    ident = s.analogies[0].id
    text = "姿势纠正对应假设检验"
    apply_updates(s, {"analogies": [{"source_domain": "健身教练", "mapping": text, "origin": "co", "user_quote": text}]}, 2, text)
    assert len(s.analogies) == 1 and s.analogies[0].id == ident
    assert s.analogies[0].mapping == text
    coach.confirm_item("analogies", ident)
    assert get_stage(3).progress(s)["user_mapping"]


def test_origin_and_fake_quotes_cannot_complete_stage(coach):
    apply_updates(coach.state, {"analogies": [{"source_domain": "学校", "origin": "user", "mapping": "老师对应模型", "user_quote": "我已经理解映射"}]}, 1, "随便")
    item = coach.state.analogies[0]
    assert item.origin == "ai" and not item.evidence and not item.confirmed
    assert not get_stage(3).progress(coach.state)["user_mapping"]


def test_empty_mapping_not_claimable(coach):
    item = Analogy(source_domain="教练")
    coach.state.analogies.append(item)
    assert not coach.confirm_item("analogies", item.id)


def test_semantically_different_items_are_not_substring_deduped():
    s = CognitiveState()
    apply_updates(s, {"elements": [{"name":"AI"}, {"name":"AI系统"}],
                      "assumptions": [{"text":"方案越完整越有用"}, {"text":"方案并非越完整越有用"}]}, 1)
    assert len(s.elements) == len(s.assumptions) == 2


def test_mapping_and_provenance_survive_prompt_compaction(coach):
    item = coach.add_item("analogies", {"source_domain":"教练", "mapping":"由用户自己完成训练", "insight":"主动练习"})
    coach.confirm_item("analogies", item.id)
    prompt = coach.state.to_prompt_json()
    assert "由用户自己完成训练" in prompt and '"confirmed":true' in prompt and "user_confirmation" in prompt


def test_model_cannot_override_user_correction_or_resurrect_deleted(coach):
    item = coach.add_item("elements", {"name":"学生"})
    coach.update_item("elements", item.id, {"name":"研究生"})
    apply_updates(coach.state, {"elements":[{"id":item.id,"name":"学生"}]}, 2, "学生")
    assert item.name == "研究生"
    coach.delete_item("elements", item.id)
    apply_updates(coach.state, {"elements":[{"id":item.id,"name":"研究生"}]}, 3)
    assert not coach.state.elements


def test_rename_and_delete_element_keep_edges_consistent(coach):
    a = coach.add_item("elements", {"name":"学生"})
    b = coach.add_item("elements", {"name":"AI"})
    r = coach.add_item("relations", {"source":"学生", "target":"AI", "source_id":a.id,"target_id":b.id})
    coach.update_item("elements", a.id, {"name":"学习者"})
    assert r.source == "学习者" and r.source_id == a.id
    coach.delete_item("elements", a.id)
    assert not coach.state.relations


def test_shorter_validation_correction_is_saved(coach):
    coach.state.stage = 5
    apply_updates(coach.state, {"validation":{"risks":"这是一段很长但错误的关于风险的解释"}}, 1)
    apply_updates(coach.state, {"validation":{"risks":"时间不足"}}, 2)
    assert coach.state.validation.risks == "时间不足"


def test_later_stage_fields_do_not_leak_into_early_stage(coach):
    apply_updates(coach.state, {"reframed_problem":"这段很长的模型总结不应自动过关", "validation":{"answers_original":"已经解决了最初的问题", "risks":"风险极低", "transfer":"其他场景"}}, 1)
    assert not coach.state.reframed_problem and not coach.state.validation.answers_original
    assert not get_stage(4).is_complete(coach.state) and not get_stage(5).is_complete(coach.state)


@pytest.mark.parametrize("old,new", [("学生依赖AI，AI引导教师", "教师依赖AI，AI引导学生"),
                                     ("怎样提升学生独立思考能力", "如何增强学习者自主分析问题的本领")])
def test_text_difference_alone_never_proves_restructuring(old,new):
    s = CognitiveState(original_problem=old,reframed_problem=new)
    assert not _is_shifted(s)


def test_structural_change_requires_explanation_and_confirmation(coach):
    to_stage4(coach)
    coach.update_fields({"reframed_problem":"怎样支持用户独立完成创造性思考"})
    assert not coach.confirm_stage()
    confirm4(coach)
    assert coach.evaluate_progress().can_advance
    assert coach.state.stage_confirmed(4)
    coach.update_item("relations", coach.state.relations[0].id, {"kind":"约束"})
    assert not coach.state.stage_confirmed(4)


def test_snapshot_is_immutable_and_diff_contains_real_edges(coach):
    to_stage4(coach)
    baseline = copy.deepcopy(coach.state.baseline())
    before = before_after(coach.state)
    confirm4(coach)
    assert coach.state.baseline() == baseline
    changes = graph_diff(baseline["graph"], coach.state.graph())
    assert any(c["collection"] == "relations" and c["before"]["kind"] != c["after"]["kind"] for c in changes)
    assert before_after(coach.state) != before


def test_valid_json_solution_is_rejected_and_usage_counts_repairs(coach):
    bad = valid_reply(action="solution", respond="完整方案：第一步搭建平台；第二步分配任务。")
    coach.client = Replies(bad)
    result = coach.run_turn("想直接拿到完整方案", [])
    assert "第一步搭建平台" not in result.reply
    assert len(coach.state.branches) == 1 and result.return_note
    assert coach.client.calls == 2
    assert coach.logger.metrics()["累计 token"] == 20


@pytest.mark.parametrize("raw", ["完整方案：先搭建，再招聘，最后执行。", {"respond":[]}, valid_reply(question="第一问？第二问？")])
def test_malformed_or_unparseable_reply_never_displayed_raw(coach,raw):
    coach.client = Replies(raw)
    result = coach.run_turn("我想重新理解学生的学习问题", [])
    assert "先搭建" not in result.reply and "第一问" not in result.reply
    assert sum(result.reply.count(x) for x in ("?","？")) == 1
    assert not coach.state.elements


def test_repair_can_succeed(coach):
    coach.client = Replies("not json", valid_reply())
    result = coach.run_turn("我有一个想探索的问题", [])
    assert result.respond == "我们先看这个判断的依据。"
    assert not any(e["event"] == "reply_fallback" for e in coach.logger.events)


@pytest.mark.parametrize("invalid", [
    {"intent": []}, {"action": {}}, {"expected_reply": []},
    {"branch": {"title": " ", "summary": "无法识别的分支"}},
])
def test_wrong_field_types_are_repaired_without_crashing(coach, invalid):
    coach.client = Replies(valid_reply(**invalid), valid_reply())
    result = coach.run_turn("我想检查这个问题隐含了什么假设", [])
    assert coach.client.calls == 2
    assert result.respond == "我们先看这个判断的依据。"
    assert not coach.state.pending_input


def test_unknown_relation_ids_cannot_create_dangling_edges(coach):
    a = coach.add_item("elements", {"name": "学生"})
    b = coach.add_item("elements", {"name": "教师"})
    apply_updates(coach.state, {"relations": [{"source_id": "el_unknown", "source": "不存在的角色",
                  "target_id": b.id, "kind": "依赖"}]}, 1)
    assert not coach.state.relations
    relation = coach.add_item("relations", {"source": a.name, "source_id": a.id,
                                           "target": b.name, "target_id": b.id})
    apply_updates(coach.state, {"relations": [{"id": relation.id, "source_id": "el_unknown",
                  "source": "不存在的角色", "target_id": b.id}]}, 2)
    assert relation.source_id == a.id


def test_draft_cards_do_not_count_as_qualified_artifacts(coach):
    coach.run_turn("我想了解如何让学生独立思考", [])
    coach.generate_card(1)
    row = summarize(coach.logger)
    assert row["成果卡片数"] == 1
    assert row["草稿卡片数"] == 1 and row["生成时已达标卡片数"] == 0
    for text in ("这里还涉及学生和老师之间的反馈关系", "我困惑的是怎样减少依赖同时保留必要指导"):
        coach.run_turn(text, coach.state.messages)
    coach.confirm_stage_items()
    coach.generate_card(1)
    row = summarize(coach.logger)
    assert row["成果卡片数"] == 1
    assert row["草稿卡片数"] == 0 and row["生成时已达标卡片数"] == 1


def test_missing_branch_is_supplied_for_divergence(coach):
    coach.client = Replies(valid_reply(intent="diverging"))
    result = coach.run_turn("另一个方向是用课堂游戏激活经验", [])
    assert result.branch_title and result.return_note


def test_choice_response_is_not_treated_as_disengagement():
    state = CognitiveState(expected_reply="choice")
    state.record_user_turn("是")
    state.record_user_turn("第二个")
    assert engagement_level(state.recent_inputs) == "normal"


def test_scalar_edits_log_before_after_and_restore(coach):
    coach.update_fields({"reframed_problem":"从依赖方案转向用户自主检验假设"})
    event = [e for e in coach.logger.events if e["event"] == "state_update"][-1]
    change = next(c for c in event["changes"] if c["field"] == "reframed_problem")
    assert change["before"] == "" and change["after"] == coach.state.reframed_problem
    restored = CoachEngine.restore(coach.state.session_id, coach.logger.dir)
    assert restored.state.to_dict() == coach.state.to_dict()


def test_failed_model_turn_can_be_retried_without_double_count(coach):
    coach.client = Replies(LLMResult(text="",error="timeout"), valid_reply())
    result = coach.run_turn("我想探索怎样鼓励学生独立判断", [])
    assert result.error and coach.state.pending_input
    restored = CoachEngine.restore(coach.state.session_id, coach.logger.dir, coach.client)
    restored.run_turn(restored.state.pending_input, [], retry=True)
    assert restored.state.turn == 1 and not restored.state.pending_input
    assert restored.logger.metrics()["对话轮数"] == 1


def test_save_failure_is_visible_and_retry_preserves_content(coach,monkeypatch):
    save = coach.store.save
    def fail(*a,**k): raise OSError("disk full")
    monkeypatch.setattr(coach.store,"save",fail)
    coach.update_fields({"core_problem":"这是一条用户明确纠正的问题表述"})
    assert "disk full" in coach.save_error
    monkeypatch.setattr(coach.store,"save",save)
    assert coach.checkpoint("retry")
    assert CoachEngine.restore(coach.state.session_id,coach.logger.dir).state.core_problem == coach.state.core_problem


def test_store_conflict_does_not_overwrite_newer_snapshot(coach):
    coach.checkpoint("init")
    other = CoachEngine.restore(coach.state.session_id,coach.logger.dir)
    coach.update_fields({"core_problem":"较新的会话中的问题表述"})
    other.update_fields({"core_problem":"旧窗口尝试写入的不同问题"})
    assert other.conflict
    assert SessionStore(coach.logger.dir).load(coach.state.session_id)[0].core_problem == "较新的会话中的问题表述"


def test_path_traversal_in_session_id_is_rejected(tmp_path):
    with pytest.raises(ValueError): SessionStore(tmp_path).path("../../escape")


def test_old_state_migrates_without_fabricating_confirmation():
    state = CognitiveState.from_dict({"session_id":"s_old","elements":[{"name":"学生","id":"el_old"}],
                                      "assumptions":[{"text":"越完整越好","evidence":"旧模型的解释"}]})
    assert not state.elements[0].confirmed
    assert state.assumptions[0].evidence[0]["source"] == "legacy"


def test_branch_exploration_has_context_and_merge_updates_structure(coach):
    to_stage4(coach)
    branch = coach.create_branch("课堂游戏", "把提问与角色扮演结合激活个人经验")
    n = len(coach.state.messages)
    assert coach.set_branch_status(branch.id,"exploring")
    assert len(coach.state.messages) == n+1
    assert branch.summary in coach.build_messages("怎么继续",[])[-1]["content"]
    coach.run_turn("我认为游戏里让学生扮演评审可以检验判断",coach.state.messages)
    assert branch.exploration
    rel = coach.state.relations[0]
    assert not coach.set_branch_status(branch.id,"merged")
    assert coach.merge_branch(branch.id,"通过角色互换，把依赖关系改成协作评审关系", "让学生和AI通过共同评审检验自己的判断",
                              {"source_id":rel.source_id,"target_id":rel.target_id,"kind":"协作"})
    assert branch.status == "merged" and branch.merged_relation_ids
    assert not coach.state.active_branch_id and rel.kind == "协作"


def test_complete_session_is_durable_idempotent_and_reopenable(coach):
    to_stage4(coach); confirm4(coach)
    assert coach.advance_stage();coach.generate_card(4)
    validation(coach)
    assert not coach.complete_session()
    assert coach.confirm_stage() and coach.complete_session()
    assert len(coach.state.cards) == 5 and coach.state.report and coach.state.completed_at
    assert coach.complete_session()
    assert sum(e["event"] == "session_completed" for e in coach.logger.events) == 1
    restored = CoachEngine.restore(coach.state.session_id,coach.logger.dir)
    assert restored.state.report == coach.state.report
    assert restored.state.completed_at
    restored.update_fields({"validation":{"risks":"改写后的风险已经发生变化"}})
    assert not restored.state.completed_at and not restored.state.stage_confirmed(5)


def test_failed_finish_save_does_not_report_success(coach,monkeypatch):
    to_stage4(coach);confirm4(coach);coach.advance_stage();validation(coach);coach.confirm_stage()
    monkeypatch.setattr(coach.store,"save",lambda *a,**k: (_ for _ in ()).throw(OSError("full")))
    assert not coach.complete_session() and not coach.state.completed_at


def test_metrics_use_effective_artifacts_and_user_confirmation(coach):
    stage1(coach)
    coach.create_branch("课堂讨论","角色扮演与相互评审")
    coach.generate_card(1);coach.generate_card(1)
    coach.back_stage()
    metrics = coach.logger.metrics()
    assert metrics["分支数量"] == 1 and metrics["成果卡片数量"] == 1
    assert metrics["阶段推进次数"] == 1 and metrics["阶段回退次数"] == 1
    assert metrics["卡片生成次数"] == 3
    row = summarize(coach.logger)
    assert row["Mock"] and row["用户确认映射数"] == 0


def test_pinned_material_and_links_survive_restoration(coach):
    element = coach.add_item("elements",{"name":"学生"})
    material = coach.add_item("materials",{"content":"我曾组织过同伴互评活动", "kind":"经验", "used_in":[element.id]})
    coach.update_item("materials",material.id,{"pinned":True})
    restored = CoachEngine.restore(coach.state.session_id,coach.logger.dir)
    assert restored.state.materials[0].used_in == [element.id]
    assert "我曾组织过同伴互评活动" in restored.state.to_prompt_json(1)


def test_user_can_restore_deleted_node_before_its_relation(coach):
    a = coach.add_item("elements", {"name":"学生"})
    b = coach.add_item("elements", {"name":"老师"})
    r = coach.add_item("relations", {"source":"学生","target":"老师","source_id":a.id,"target_id":b.id})
    coach.delete_item("elements",a.id)
    assert not coach.restore_deleted(r.id)
    assert coach.restore_deleted(a.id)
    assert coach.restore_deleted(r.id)
    assert not coach.state.tombstones


def test_prompt_has_total_budget_without_losing_valid_json():
    s = CognitiveState()
    s.elements = [Element(name="元素"+str(i), note="长说明"*1000) for i in range(30)]
    s.analogies = [Analogy(source_domain="类比"+str(i),mapping="映射关系"*1000,insight="新的理解"*1000) for i in range(30)]
    packed = s.to_prompt_json(20)
    assert len(packed) <= 16000
    assert json.loads(packed)["类比与新视角"][0]["mapping"]


def test_user_edited_confusions_do_not_get_old_items_reinserted(coach):
    coach.update_fields({"confusions":["真正不确定的是用户怎样检验假设"]})
    apply_updates(coach.state,{"confusions":["用户不知道怎么提问"]},1)
    assert coach.state.confusions == ["真正不确定的是用户怎样检验假设"]


def test_final_checkpoint_failure_does_not_emit_completion(coach,monkeypatch):
    to_stage4(coach);confirm4(coach);coach.advance_stage();validation(coach);coach.confirm_stage()
    save = coach.store.save
    def fail_final(state,*args,**kwargs):
        if state.completed_at: raise OSError("final commit failed")
        return save(state,*args,**kwargs)
    monkeypatch.setattr(coach.store,"save",fail_final)
    assert not coach.complete_session()
    assert not any(e["event"] == "session_completed" for e in coach.logger.events)
    assert not CoachEngine.restore(coach.state.session_id,coach.logger.dir).state.completed_at
    monkeypatch.setattr(coach.store,"save",save)
    assert coach.complete_session()
    assert sum(e["event"] == "session_completed" for e in coach.logger.events) == 1


def test_sequence_text_cannot_bypass_early_stage_action_label(coach):
    coach.client = Replies(valid_reply(action="reflect",respond="首先搭建平台，然后分配任务，最后按计划组织活动。"))
    result=coach.run_turn("我想看清目前活动参与不足的问题",[])
    assert "搭建平台" not in result.reply
