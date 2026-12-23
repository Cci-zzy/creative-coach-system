"""核心逻辑测试：阶段状态机、工作记忆合并、回航式回复、可视化渲染。"""
import os
import sys
from pathlib import Path

os.environ["MOCK_MODE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from core.engine import CoachEngine
from core.llm import LLMClient, parse_json
from core.logger import SessionLogger, EV_BRANCH_CREATED, EV_RETURN, EV_STAGE_ADVANCE
from core.memory import add_branch, apply_updates
from core.schema import (Analogy, Assumption, CognitiveState, Element,
                         ORIGIN_AI, ORIGIN_CO, ORIGIN_USER, Relation, Tension)
from core.stages import STAGES, allows_solution_output, get_stage
from ui.mindmap import before_after, branch_tree, structure_map


@pytest.fixture
def engine(tmp_path):
    state = CognitiveState()
    logger = SessionLogger("test", tmp_path)
    return CoachEngine(state, logger, LLMClient(mock=True))


# ---------------------------------------------------------------- 阶段状态机
def test_stage1_incomplete_on_empty_state():
    spec = get_stage(1)
    assert not spec.is_complete(CognitiveState())
    assert len(spec.unmet(CognitiveState())) == 5


def test_stage1_completes_when_criteria_filled():
    s = CognitiveState(core_problem="如何设计激发创造力的AI", confusions=["不知从哪开始"])
    s.elements = [Element(name=n, origin=ORIGIN_USER, confirmed=True) for n in ("用户", "AI", "界面")]
    s.relations = [Relation(source="AI", target="用户", confirmed=True)]
    for txt in ("我想让AI帮学生自己想出办法而不是替他想",
                "现在市面上的工具basically都是直接给答案",
                "但我不确定这种引导的效果该怎么衡量"):
        s.record_user_turn(txt)
    assert get_stage(1).is_complete(s)


def test_one_sentence_cannot_clear_stage1():
    """回归自真实会话 s_8f8066e7：

    用户只说了一句 24 字的话，抽取器却编出 4 个元素 + 2 个关系，
    于是阶段 1 全部条件达成、系统从第 1 轮就开始建议推进。
    阶段门测的是模型的抽取话痨程度，不是用户的认知进展。
    """
    s = CognitiveState(core_problem="我想解决男朋友10天备考高数和模拟电路考试的问题",
                       confusions=["不知道怎么安排"])
    s.elements = [Element(name=n, origin=ORIGIN_AI) for n in ("男朋友", "高数", "模电", "10天")]
    s.relations = [Relation(source="10天", target="高数", kind="约束"),
                   Relation(source="高数", target="模电", kind="冲突")]
    s.record_user_turn("我想解决男朋友10天备考高数和模拟电路考试的问题")

    met = get_stage(1).progress(s)
    assert not get_stage(1).is_complete(s)
    assert not met["elements"]     # 元素全由 AI 抽出，用户没查收
    assert not met["engagement"]   # 用户只说了一轮


def test_ai_only_assumption_does_not_clear_stage2():
    """僵化识别的关键是**用户自己**认出前提；AI 单方面指出不算。"""
    s = CognitiveState(stage=2)      # 参与度按阶段分别累计
    s.assumptions = [Assumption(text="越完整的方案越有用", status="challenged", origin=ORIGIN_AI)]
    for txt in ("我一直觉得他就是没背熟才写不出来",
                "所以让他多抄几遍应该会有用",
                "但抄了好几天好像也没什么效果"):
        s.record_user_turn(txt)
    assert not get_stage(2).progress(s)["owned"]

    s.assumptions[0].origin = ORIGIN_CO
    s.assumptions[0].confirmed = True      # 必须有用户查收，而非只有模型归属标签
    assert get_stage(2).is_complete(s)


def test_stage4_rejects_cosmetic_rewording():
    """只换措辞不算结构重组 —— 防止用户复述一遍就被判定通过。"""
    s = CognitiveState(original_problem="如何设计一个激发创造力的AI")
    s.reframed_problem = "如何设计一个激发创造力的AI系统"
    assert not get_stage(4).is_complete(s)

    s.reframed_problem = "不是让AI更会创造，而是让它帮助人调动自身条件"
    assert not get_stage(4).is_complete(s)  # 文字变了还不足以证明结构变化


def test_solution_gate_by_stage():
    assert not any(allows_solution_output(i) for i in (1, 2, 3))
    assert all(allows_solution_output(i) for i in (4, 5))


def test_advance_blocked_until_criteria_met(engine):
    assert engine.state.stage == 1
    assert engine.advance_stage() is False          # 条件未满足，不推进
    assert engine.state.stage == 1
    assert engine.advance_stage(force=True) is True  # 用户强推，允许
    assert engine.state.stage == 2
    forced = [e for e in engine.logger.events if e["event"] == EV_STAGE_ADVANCE]
    assert forced[-1]["forced"] is True              # 强推被记入日志


def test_cannot_advance_past_last_stage(engine):
    engine.state.stage = 5
    assert engine.advance_stage(force=True) is False
    assert engine.state.stage == 5


def test_back_stage(engine):
    engine.state.stage = 3
    assert engine.back_stage() is True
    assert engine.state.stage == 2
    engine.state.stage = 1
    assert engine.back_stage() is False


# ---------------------------------------------------------------- 工作记忆
def test_apply_updates_extracts_all_types():
    s = CognitiveState()
    added = apply_updates(s, {
        "core_problem": "如何设计激发创造力的AI",
        "elements": [{"name": "用户", "kind": "人"}],
        "relations": [{"source": "AI", "target": "用户", "kind": "冲突"}],
        "assumptions": [{"text": "方案越完整越有用"}],
        "tensions": [{"pole_a": "效率", "pole_b": "独立思考"}],
        "analogies": [{"source_domain": "健身教练", "insight": "不替人训练"}],
        "contributions": [{"content": "把问题拆成条件", "origin": "user"}],
        "confusions": ["不知从哪开始"],
    }, turn=1)
    assert added["elements"] == 1 and added["assumptions"] == 1
    assert s.core_problem == "如何设计激发创造力的AI"
    assert s.original_problem == ""  # 只有阶段1经过用户确认后才固定原始表征


def test_original_problem_never_overwritten():
    s = CognitiveState(original_problem="最初的问题表述")
    apply_updates(s, {"core_problem": "最初的问题表述"}, 1)
    apply_updates(s, {"core_problem": "后来改写过的问题表述"}, 2)
    assert s.original_problem == "最初的问题表述"
    assert s.core_problem == "后来改写过的问题表述"


def test_duplicate_items_are_merged():
    s = CognitiveState()
    apply_updates(s, {"assumptions": [{"text": "方案越完整越有用"}]}, 1)
    apply_updates(s, {"assumptions": [{"text": "方案越完整，越有用。"}]}, 2)
    assert len(s.assumptions) == 1                   # 标点差异不算新条目


def test_assumption_status_upgrades_but_never_downgrades():
    s = CognitiveState()
    apply_updates(s, {"assumptions": [{"text": "越完整越好", "status": "identified"}]}, 1)
    apply_updates(s, {"assumptions": [{"text": "越完整越好", "status": "reversed"}]}, 2)
    assert s.assumptions[0].status == "reversed"
    apply_updates(s, {"assumptions": [{"text": "越完整越好", "status": "identified"}]}, 3)
    assert s.assumptions[0].status == "reversed"     # 不回退


def test_loose_model_output_is_coerced():
    """模型有时把对象列表写成字符串列表，不能因此丢数据。"""
    s = CognitiveState()
    apply_updates(s, {"elements": ["界面"], "tensions": ["效率提升 vs 独立思考"]}, 1)
    assert s.elements[0].name == "界面"
    assert (s.tensions[0].pole_a, s.tensions[0].pole_b) == ("效率提升", "独立思考")


def test_invalid_origin_falls_back_safely():
    """归属标注错误会损害作者感，非法值必须退回保守默认。"""
    s = CognitiveState()
    apply_updates(s, {"assumptions": [{"text": "某个假设", "origin": "robot"}]}, 1)
    assert s.assumptions[0].origin == ORIGIN_AI


def test_apply_updates_tolerates_garbage():
    s = CognitiveState()
    assert apply_updates(s, None, 1)["elements"] == 0
    assert apply_updates(s, {"elements": None, "validation": "oops"}, 1)["elements"] == 0


def test_branch_dedup():
    s = CognitiveState()
    assert add_branch(s, "UI 设计分支") is not None
    assert add_branch(s, "UI设计分支") is None


def test_prompt_json_drops_empty_and_caps_length():
    s = CognitiveState(core_problem="X" * 5)
    s.elements = [Element(name=f"元素{i}") for i in range(30)]
    js = s.to_prompt_json(max_items=8)
    assert "隐含假设" not in js                      # 空字段被剔除
    assert js.count("元素") <= 12                    # 只送最近若干条


def test_state_roundtrip():
    s = CognitiveState(core_problem="问题")
    s.assumptions = [Assumption(text="假设")]
    s.analogies = [Analogy(source_domain="健身教练")]
    back = CognitiveState.from_dict(s.to_dict())
    assert back.assumptions[0].text == "假设"
    assert back.analogies[0].source_domain == "健身教练"
    assert isinstance(back.validation.risks, str)


# ---------------------------------------------------------------- 回航机制
def test_solution_request_creates_branch_and_returns(engine):
    res = engine.run_turn("帮我写一个完整方案吧", [])
    assert res.intent == "requesting_solution"
    assert res.branch_title                          # 想法被保存
    assert res.return_note                           # 并被带回主线
    assert "已存入想法分叉树" in res.reply
    evs = {e["event"] for e in engine.logger.events}
    assert EV_BRANCH_CREATED in evs and EV_RETURN in evs


def test_normal_answer_does_not_create_branch(engine):
    res = engine.run_turn("我觉得关键是用户的已有经验", [])
    assert res.intent == "answering"
    assert res.branch_title == ""


def test_last_message_is_user_role(engine):
    """DeepSeek 等模型要求最后一条为 user；阶段契约必须打包进这条消息。"""
    msgs = engine.build_messages("我的问题", [
        {"role": "user", "content": "旧"}, {"role": "assistant", "content": "旧回复"}])
    assert msgs[0]["role"] == "system"
    assert msgs[-1]["role"] == "user"
    assert "当前阶段：阶段 1" in msgs[-1]["content"]
    assert "我的问题" in msgs[-1]["content"]


def test_history_is_truncated(engine):
    import config
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
               for i in range(60)]
    msgs = engine.build_messages("新输入", history)
    assert len(msgs) <= config.RECENT_TURNS * 2 + 2   # system + 近期对话 + 任务包


def test_model_failure_degrades_gracefully(engine):
    class Broken(LLMClient):
        def chat(self, *a, **k):
            from core.llm import LLMResult
            return LLMResult(text="", error="Timeout")
    engine.client = Broken(mock=True)
    res = engine.run_turn("你好", [])
    assert res.error and "重试" in res.reply
    assert engine.state.pending_input == "你好"
    assert engine.state.turn == 1                     # 状态不被破坏


def test_unparseable_json_uses_safe_fallback(engine):
    class Chatty(LLMClient):
        def chat(self, *a, **k):
            from core.llm import LLMResult
            return LLMResult(text="模型忘了输出 JSON，但内容还在")
    engine.client = Chatty(mock=True)
    res = engine.run_turn("你好", [])
    assert "模型忘了输出" not in res.reply          # 未校验内容不再直接展示
    assert any(e["event"] == "reply_rejected" for e in engine.logger.events)


# ---------------------------------------------------------------- 参与度自适应
def test_engagement_detects_disengagement_spiral():
    """复现真实会话里的输入长度曲线：24→4→17→9→2→2→7→6→2→4→17→3"""
    from core.engine import engagement_level
    assert engagement_level(["我想解决男朋友10天备考高数和模拟电路考试的问题"]) == "normal"
    assert engagement_level(["看懂了但记不住公式", "睡觉", "抄写"]) == "low"
    assert engagement_level(["没有推导", "纯粹没记住或者不熟练，所以写不出来", "不知道"]) == "low"
    assert engagement_level(["他把记不住当成了理解不够",
                             "其实理解了但写不出来",
                             "所以问题可能出在提取而不是理解"]) == "normal"


def test_low_engagement_injects_tactic(engine):
    for t in ("睡觉", "抄写", "没有"):
        engine.state.record_user_turn(t)
    msgs = engine.build_messages("不知道", [])
    assert "换打法" in msgs[-1]["content"]
    assert "选择题" in msgs[-1]["content"]


def test_normal_engagement_has_no_tactic(engine):
    engine.state.record_user_turn("我觉得他其实理解了，只是写不出来，问题可能出在提取环节")
    msgs = engine.build_messages("再具体一点说就是公式想不起来", [])
    assert "换打法" not in msgs[-1]["content"]


def test_reply_text_is_logged(engine):
    """没有回复正文就做不了对话分析，而对话分析是本项目的核心研究材料。"""
    r = engine.run_turn("我想设计一个激发创造力的AI", [])
    rec = [e for e in engine.logger.events if e["event"] == "ai_reply"][-1]
    assert rec["text"] == r.reply and rec["question"]
    assert rec["engagement"] in ("normal", "low")


def test_stage_suggested_logged_once_not_every_turn(engine):
    """旧实现每轮都刷这条日志，指标直接失真。"""
    from core.logger import EV_STAGE_SUGGEST
    engine.state.core_problem = "如何设计激发创造力的AI"
    engine.state.confusions = ["不知从哪开始"]
    engine.state.elements = [Element(name=n, origin=ORIGIN_USER, confirmed=True) for n in ("用户", "AI", "界面")]
    engine.state.relations = [Relation(source="AI", target="用户", confirmed=True)]
    for _ in range(4):
        engine.run_turn("我再补充一点关于这个问题的具体想法和背景", [])
    assert sum(1 for e in engine.logger.events if e["event"] == EV_STAGE_SUGGEST) == 1


def test_advance_resets_engagement_baseline(engine):
    for t in ("睡觉", "抄写"):
        engine.state.record_user_turn(t)
    engine.advance_stage(force=True)
    assert engine.state.recent_inputs == []


def test_parse_json_fallbacks():
    assert parse_json('{"a":1}') == {"a": 1}
    assert parse_json('前缀\n```json\n{"a":2}\n```') == {"a": 2}
    assert parse_json('说明：{"a":3,"b":"含 } 的字符串"} 后缀')["b"].endswith("字符串")
    assert parse_json("完全不是 JSON") is None


# ---------------------------------------------------------------- 卡片与报告
def test_card_generation_and_replacement(engine):
    engine.state.core_problem = "问题"
    c1 = engine.generate_card(1)
    assert c1 and set(c1.fields) == set(get_stage(1).card_fields)
    engine.generate_card(1)
    assert len([c for c in engine.state.cards if c.stage == 1]) == 1  # 重生成不重复


def test_report_generation(engine):
    assert "问题表征" in engine.generate_report()


# ---------------------------------------------------------------- 指标
def test_metrics_track_process_indicators(engine):
    engine.run_turn("帮我写一个完整方案吧", [])
    engine.advance_stage(force=True)
    m = engine.logger.metrics()
    assert m["对话轮数"] == 1 and m["分支数量"] == 1
    assert m["回航次数"] == 1 and m["达到的最高阶段"] == 2


def test_logger_roundtrip(engine, tmp_path):
    engine.run_turn("你好", [])
    reloaded = SessionLogger.load(engine.logger.path)
    assert len(reloaded.events) == len(engine.logger.events)


# ---------------------------------------------------------------- 可视化
def _rich_state():
    s = CognitiveState(core_problem="如何设计一个激发人自身创造力的AI",
                       original_problem="AI如何帮我产生创意")
    s.elements = [Element(name="用户", kind="人"), Element(name="AI系统", kind="物")]
    s.relations = [Relation(source="AI系统", target="用户", kind="冲突")]
    s.assumptions = [Assumption(text="方案越完整越有用", status="reversed")]
    s.tensions = [Tension(pole_a="效率提升", pole_b="独立思考")]
    s.analogies = [Analogy(source_domain="健身教练", insight="不替人训练")]
    s.reframed_problem = "让AI帮助人更会创造"
    return s


@pytest.mark.parametrize("render", [structure_map, branch_tree, before_after])
def test_dot_is_well_formed(render):
    for s in (CognitiveState(), _rich_state()):      # 空状态也不能崩
        dot = render(s)
        assert dot.startswith("digraph G {") and dot.rstrip().endswith("}")
        assert dot.count("{") == dot.count("}")
        assert dot.count('"') % 2 == 0               # 引号成对，否则 DOT 解析失败


def test_labels_escape_quotes():
    from ui.mindmap import _esc
    assert '"' not in _esc('他说"这样不行"')


def test_cjk_wrap_keeps_ascii_tokens_intact():
    from ui.mindmap import _cjk_wrap
    assert all("A" not in ln or "AI" in ln for ln in _cjk_wrap("AI引导用户 vs AI替代用户", 10))
