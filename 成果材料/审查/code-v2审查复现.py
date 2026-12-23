"""离线复现审查发现；不改产品代码，日志全部写入临时目录。

运行：装有项目依赖的 Python 执行本文件。
输出中的 reproduced=true 表示确认了该缺陷，并非功能验收通过。
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["MOCK_MODE"] = "1"
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1] / "code-v2"
sys.path.insert(0, str(ROOT))

import config
from core.engine import CoachEngine
from core.llm import LLMResult
from core.logger import SessionLogger
from core.memory import apply_updates
from core.schema import CognitiveState, Element, Relation, Validation
from core.stages import _is_shifted, get_stage
from ui.mindmap import before_after

findings = []


def record(name, reproduced, observed):
    findings.append({"finding": name, "reproduced": bool(reproduced), "observed": observed})


s = CognitiveState(stage=2)
apply_updates(s, {"assumptions": [{"text": "方案越完整越有用", "origin": "ai"}]}, 1)
apply_updates(s, {"assumptions": [{"text": "方案越完整越有用", "origin": "co",
                                 "status": "challenged", "evidence": "用户明确认领"}]}, 2)
record("用户认领假设后归属仍未更新", s.assumptions[0].origin == "ai",
       {"origin": s.assumptions[0].origin, "owned": get_stage(2).progress(s)["owned"]})

s = CognitiveState(stage=3)
apply_updates(s, {"analogies": [{"source_domain": "健身教练", "origin": "ai"}]}, 1)
apply_updates(s, {"analogies": [{"source_domain": "健身教练", "origin": "co",
                               "mapping": "纠正姿势对应纠正思维框架",
                               "insight": "让用户自己完成训练"}]}, 2)
record("同一类比的用户映射被去重丢弃", not s.analogies[0].mapping,
       {"mapping": s.analogies[0].mapping, "origin": s.analogies[0].origin,
        "user_mapping": get_stage(3).progress(s)["user_mapping"]})

for name, old, new, expected in [
    ("关系变化被字符集合判为未变化", "学生依赖AI，AI引导教师", "教师依赖AI，AI引导学生", True),
    ("同义改写被字符集合判为已重组", "怎样提升学生独立思考能力", "如何增强学习者自主分析问题的本领", False),
]:
    result = _is_shifted(CognitiveState(original_problem=old, reframed_problem=new))
    record(name, result != expected, {"old": old, "new": new, "shift": result})


class Stub:
    """故意违反引导契约的模型输出，用于检查引擎是否会拦截。"""
    def chat(self, *args, **kwargs):
        return LLMResult(text=json.dumps({
            "intent": "requesting_solution",
            "respond": "完整方案：第一步搭建平台；第二步分配任务；第三步按以下清单实施。",
            "state_updates": {
                "reframed_problem": "让用户通过自主训练掌握认知方法",
                "validation": {"answers_original": "通过实践回应最初的问题",
                               "risks": "时间投入过多", "transfer": "写作辅导场景"},
            },
        }, ensure_ascii=False))


with tempfile.TemporaryDirectory(prefix="code-v2-audit-") as temp:
    config.SESSION_DIR = Path(temp)
    s = CognitiveState()
    lg = SessionLogger("audit-stub", Path(temp))
    engine = CoachEngine(s, lg, Stub())
    reply = engine.run_turn("直接给我完整方案", []).reply
    record("早期阶段透传方案且未强制保存分支", "完整方案" in reply and not s.branches,
           {"stage": s.stage, "reply": reply, "branches": len(s.branches)})
    record("提前写入的字段可使后续阶段无需参与便达标",
           get_stage(4).is_complete(s) and get_stage(5).is_complete(s),
           {"stage4_complete": get_stage(4).is_complete(s),
            "stage5_complete": get_stage(5).is_complete(s), "engagement": s.engagement})
    updates = [e for e in lg.events if e["event"] == "state_update"]
    record("仅修改重组与验证字段时没有状态更新日志", not updates,
           {"state_update_events": updates, "stored_reframe": s.reframed_problem})

    s = CognitiveState(stage=2)
    engine = CoachEngine(s, SessionLogger("audit-mock", Path(temp)))
    for _ in range(4):
        engine.run_turn("我认同这个假设原来确实是我的前提，现在我觉得需要重新检验", [])
    record("Mock阶段2无法随用户认领而正常完成", not engine.evaluate_progress().can_advance,
           engine.evaluate_progress().met)

    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    s = at.session_state.state
    s.stage = 5
    s.validation = Validation(answers_original="通过共创活动回应学生参与不足的问题",
                              risks="时间安排冲突", transfer="社团活动设计")
    at.run()
    finish = [b for b in at.button if b.label == "完成 ✓"]
    record("阶段5满足条件后完成按钮仍禁用", finish and finish[0].disabled,
           {"complete": get_stage(5).is_complete(s), "button_disabled": finish[0].disabled,
            "cards": len(s.cards), "report": at.session_state.report})

    s.stage = 4
    at.run()
    at.text_input(key="new_branch_title").set_value("课堂游戏")
    at.text_input(key="new_branch_summary").set_value("先用小组角色扮演激活个人经验，再围绕经验提出问题。")
    [b for b in at.button if b.label == "保存分支"][0].click().run()
    branch = s.branches[-1]
    record("手动创建分支未计入分支数量", at.session_state.logger.metrics()["分支数量"] == 0,
           {"actual_branches": len(s.branches),
            "metric_branches": at.session_state.logger.metrics()["分支数量"]})
    old_messages = len(at.session_state.messages)
    at.button(key=f"br_{branch.id}_exploring").click().run()
    record("展开分支没有启动探索且摘要未进入记忆提示",
           len(at.session_state.messages) == old_messages and branch.summary not in s.to_prompt_json(),
           {"status": branch.status, "new_messages": len(at.session_state.messages) - old_messages,
            "pending": at.session_state.pending, "summary_in_prompt": branch.summary in s.to_prompt_json()})
    old_core = s.core_problem
    at.button(key=f"br_{branch.id}_merged").click().run()
    record("并入主线没有整合内容", branch.status == "merged" and s.core_problem == old_core
           and not s.solution_framework and not s.relations,
           {"status": branch.status, "core_changed": s.core_problem != old_core,
            "solution_framework": s.solution_framework, "relations": len(s.relations)})
    if at.exception:
        raise RuntimeError(str(at.exception))

s = CognitiveState(original_problem="怎样让学生积极参与课堂",
                   reframed_problem="让学生成为课堂内容的共同设计者")
previous = before_after(s)
s.elements = [Element(name="学生"), Element(name="教师")]
s.relations = [Relation(source="教师", target="学生", kind="约束")]
record("前后对比图不读取元素和关系", before_after(s) == previous,
       {"graph_unchanged_after_relation_update": before_after(s) == previous})

print(json.dumps({"count": len(findings), "findings": findings}, ensure_ascii=False, indent=2))
if not all(f["reproduced"] for f in findings):
    raise SystemExit("部分发现未复现，请检查代码是否已经修复。")
