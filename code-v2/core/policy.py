"""模型回复契约与分阶段行为校验。语义启发式不等于绝对保证。"""
from __future__ import annotations

import re
from .schema import CognitiveState

INTENTS = {"answering", "diverging", "requesting_solution", "meta"}
ACTIONS = {"reflect", "clarify", "challenge", "analogy", "synthesize", "solution"}


def requests_solution(text: str) -> bool:
    return bool(re.search(r"(直接给|给我.*方案|帮我写|完整方案|方案清单|最终答案|替我完成)", text))


def validate_reply(data, state: CognitiveState) -> list[str]:
    if not isinstance(data, dict):
        return ["invalid_json"]
    errors = []
    for key in ("respond", "return_note", "question"):
        if not isinstance(data.get(key), str):
            errors.append("invalid_" + key)
    if not isinstance(data.get("intent"), str) or data["intent"] not in INTENTS:
        errors.append("invalid_intent")
    if not isinstance(data.get("action"), str) or data["action"] not in ACTIONS:
        errors.append("invalid_action")
    if data.get("expected_reply", "open") not in ("open", "choice"):
        errors.append("invalid_expected_reply")
    if not isinstance(data.get("state_updates", {}), dict):
        errors.append("invalid_state_updates")
    branch = data.get("branch")
    if branch is not None and (not isinstance(branch, dict) or not isinstance(branch.get("title"), str)
                               or len(branch["title"].strip()) < 2
                               or not isinstance(branch.get("summary", ""), str)):
        errors.append("invalid_branch")
    if errors:
        return errors
    body = data["respond"] + "\n" + data["return_note"]
    question = data["question"]
    if len(body) > 1000 or len(question) > 240:
        errors.append("reply_too_long")
    if any(x in body for x in ("?", "？")) or sum(question.count(x) for x in ("?", "？")) != 1:
        errors.append("one_question_required")
    if state.stage < 4:
        if data["action"] in {"synthesize", "solution"}:
            errors.append("early_solution_action")
        numbered = re.findall(r"(?:第[一二三四五六七八九十\d]+步|(?:^|\n)\s*\d+[.、）])", body)
        direct = re.search(r"(?:完整方案|最终方案|执行方案|解决方案|最终答案)\s*[：:]", body)
        sequenced = re.findall(r"首先|其次|然后|最后|接着", body)
        bullets = re.findall(r"(?:^|\n)\s*[-*]\s+", body)
        if len(numbered) >= 2 or direct or len(sequenced) >= 3 or len(bullets) >= 3:
            errors.append("early_solution_text")
    elif data["action"] == "solution" and not state.stage_confirmed(4):
        errors.append("solution_requires_user_structure")
    updates = data.get("state_updates", {})
    for key in ("elements", "relations", "assumptions", "tensions", "analogies", "materials", "contributions", "confusions"):
        if key in updates and not isinstance(updates[key], (list, type(None))):
            errors.append("invalid_updates_" + key)
    if "validation" in updates and not isinstance(updates["validation"], dict):
        errors.append("invalid_validation")
    return errors


def safe_reply(state: CognitiveState, user_input: str, hint: str, intent: str = "answering") -> dict:
    solution = requests_solution(user_input) or intent == "requesting_solution"
    focus = state.active_branch()
    question = re.sub(r"[?？。！!]", "", hint).strip() or "这个问题里你最想保留的判断是什么"
    if focus:
        question = f"围绕“{focus.title}”，你最想检验的一个判断是什么"
    return {"intent": "requesting_solution" if solution else intent if intent in INTENTS else "answering",
            "action": "clarify", "respond": "这个需求已经记录下来。我们先明确你自己的判断，再继续整理。",
            "branch": {"title": "执行方案分支", "summary": user_input[:500]} if solution else None,
            "return_note": "我们先回到当前阶段的认知任务。" if solution else "",
            "question": question + "？", "state_updates": {}, "expected_reply": "open"}
