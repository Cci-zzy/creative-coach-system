"""对话编排、用户确认、可恢复状态和分支/成果的完整生命周期。"""
from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional
import config
from prompts.system import SYSTEM_PROMPT
from prompts.stage_prompts import render_stage_contract, render_progress_hint
from prompts.templates import build_turn_package
from .llm import LLMClient, parse_json, LLMResult
from .logger import (SessionLogger, EV_AI_REPLY, EV_BRANCH_CREATED, EV_BRANCH_STATUS, EV_CARD,
                     EV_ERROR, EV_RETURN, EV_STAGE_ADVANCE, EV_STAGE_SUGGEST, EV_STATE_UPDATE,
                     EV_USER_INPUT, EV_USER_EDIT, EV_REPORT, EV_LLM_CALL, EV_COMPLETE)
from .memory import add_branch, apply_updates, identity, _s
from .policy import requests_solution, safe_reply, validate_reply
from .schema import (Card, CognitiveState, ITEM_TYPES, ORIGIN_AI, ORIGIN_USER, ORIGIN_CO,
                     Validation, fingerprint, graph_diff, _now)
from .stages import STAGE_ORDER, get_stage, allows_solution_output, _is_shifted
from .storage import SessionStore, SessionConflict

LOW_INFO_REPLIES = {"不知道", "不清楚", "不确定", "随便", "没有", "无所谓", "都行", "嗯", "哦", "好", "是", "对", "没", "不", "行", "可以", "算了"}


def engagement_level(recent_inputs: List[str]) -> str:
    recent = [r.strip() for r in recent_inputs if r and r.strip()][-3:]
    if len(recent) < 2:
        return "normal"
    return "low" if sum(map(len, recent)) / len(recent) <= 8 or sum(len(r) <= 4 or r in LOW_INFO_REPLIES for r in recent) >= 2 else "normal"


@dataclass
class StageProgress:
    stage: int
    name: str
    met: Dict[str, bool]
    labels: Dict[str, str]
    hints: List[str]
    can_advance: bool
    is_last: bool

    @property
    def ratio(self) -> float:
        return sum(self.met.values()) / len(self.met) if self.met else 0.0


@dataclass
class TurnResult:
    reply: str
    intent: str = "answering"
    respond: str = ""
    return_note: str = ""
    question: str = ""
    branch_title: str = ""
    added: dict = field(default_factory=dict)
    progress: Optional[StageProgress] = None
    usage: dict = field(default_factory=dict)
    mocked: bool = False
    error: str = ""
    engagement: str = "normal"


class CoachEngine:
    def __init__(self, state: CognitiveState, logger: SessionLogger, client=None):
        self.state, self.logger = state, logger
        self.client = client or LLMClient()
        self.store = SessionStore(logger.dir)
        self._saved = copy.deepcopy(state.to_dict())
        self._disk_revision = state.revision
        self.save_error = ""
        self.conflict = False

    @classmethod
    def restore(cls, session_id: str, directory: Path, client=None) -> "CoachEngine":
        state, saved_events = SessionStore(directory).load(session_id)
        logger = SessionLogger.load(Path(directory) / f"{session_id}.jsonl")
        # 快照包含事件副本，日志写盘失败也能恢复完整会话。
        seen = {e.get("event_id") for e in saved_events}
        logger.events = saved_events + [e for e in logger.events if e.get("event_id") not in seen]
        engine = cls(state, logger, client)
        engine.logger.log("session_restored", revision=state.revision, turn=state.turn)
        return engine

    def checkpoint(self, reason: str) -> bool:
        if self.conflict:
            return False
        before = self._saved
        if self.state.completed_at and not self.state.stage_confirmed(5):
            self.state.completed_at = ""
            self.logger.log("session_reopened", reason=reason)
        after = self.state.to_dict()
        changes = [{"field": k, "before": before.get(k), "after": v} for k, v in after.items()
                   if v != before.get(k) and k not in {"revision", "last_turn_changes"}]
        if not changes and self.store.path(self.state.session_id).exists() and not self.save_error:
            return True
        self.state.revision += 1
        self.state.last_turn_changes = [{"field": c["field"]} for c in changes if c["field"] in ITEM_TYPES or c["field"] in {"core_problem", "reframed_problem", "validation", "change_reason"}]
        event = {"reason": reason, "turn": self.state.turn, "stage": self.state.stage,
                 "revision": self.state.revision, "changes": changes, "state_after": self.state.to_dict()}
        # 快照先原子落盘，再追加日志；如果追加失败，快照中仍包含完整事件。
        record = {"ts": _now(), "session_id": self.state.session_id, "event": EV_STATE_UPDATE,
                  "event_id": f"state_{self.state.session_id}_{self.state.revision}", **event}
        try:
            self.store.save(self.state, self._disk_revision, self.logger.events + [record])
        except (OSError, ValueError, SessionConflict) as exc:
            self.state.revision -= 1
            self.save_error = str(exc)
            self.conflict = isinstance(exc, SessionConflict)
            return False
        self.logger.events.append(record)
        self.logger._pending.append(record)
        self.logger.flush()
        self._disk_revision = self.state.revision
        self._saved = copy.deepcopy(self.state.to_dict())
        self.save_error = ""
        return True

    def evaluate_progress(self) -> StageProgress:
        spec = get_stage(self.state.stage)
        unmet = spec.unmet(self.state)
        return StageProgress(spec.id, spec.name, spec.progress(self.state),
                             {c.key: c.label for c in spec.criteria}, [c.hint for c in unmet], not unmet, spec.id == 5)

    def build_messages(self, user_input: str, history: list) -> list:
        spec = get_stage(self.state.stage)
        recent = history[-max(0, config.RECENT_TURNS) * 2:] if config.RECENT_TURNS > 0 else []
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        bounded = []
        remaining = 10000
        for message in reversed(recent):
            if message.get("role") in ("user", "assistant") and isinstance(message.get("content"), str) and remaining > 0:
                content = message["content"][-min(remaining, config.MAX_INPUT_CHARS):]
                bounded.append({"role": message["role"], "content": content})
                remaining -= len(content)
        messages.extend(reversed(bounded))
        messages.append({"role": "user", "content": build_turn_package(
            user_input=user_input, stage_contract=render_stage_contract(spec),
            progress_hint=render_progress_hint(spec, self.evaluate_progress().hints),
            state_json=self.state.to_prompt_json(config.MEMORY_ITEM_LIMIT),
            branch_titles=[b.title[:100] for b in self.state.open_branches()[-config.MEMORY_ITEM_LIMIT:]],
            solution_allowed=allows_solution_output(spec.id), engagement=engagement_level(self.state.recent_inputs))})
        return messages

    def _call(self, messages: list, purpose: str, **kwargs) -> LLMResult:
        try:
            result = self.client.chat(messages, **kwargs)
        except Exception as exc:
            result = LLMResult(text="", error=f"{type(exc).__name__}: {exc}")
        self.logger.log(EV_LLM_CALL, purpose=purpose, turn=self.state.turn, stage=self.state.stage,
                        model=getattr(self.client, "model", config.MODEL), mocked=result.mocked,
                        error=result.error, **result.usage)
        if result.mocked:
            self.state.research["mock"] = True
        return result

    def run_turn(self, user_input: str, history: list, retry: bool = False) -> TurnResult:
        if self.state.completed_at:
            return TurnResult("本次思考已完成。可回到上一阶段修订，或新建会话。", progress=self.evaluate_progress())
        if not user_input.strip() or len(user_input) > config.MAX_INPUT_CHARS:
            return TurnResult("请输入 1–4000 字的想法。", error="input_length")
        was_complete = self.evaluate_progress().can_advance
        if not retry:
            self.state.turn += 1
            self.state.record_user_turn(user_input)
            if not self.state.original_input:
                self.state.original_input = user_input
            self.state.pending_input = user_input
            self.state.messages = list(history) + [{"role": "user", "content": user_input}]
            self.logger.log(EV_USER_INPUT, turn=self.state.turn, stage=self.state.stage, text=user_input,
                            chars=len(user_input), engagement=engagement_level(self.state.recent_inputs))
            if not self.checkpoint("user_input"):
                return TurnResult("输入尚未保存，请先重试保存后继续。", error=self.save_error)
        elif self.state.pending_input != user_input:
            return TurnResult("没有可重试的本轮输入。", error="no_pending_turn")
        turn = self.state.turn
        messages = self.build_messages(user_input, history)
        result = self._call(messages, "turn", json_mode=True)
        if result.error or not result.text:
            self.state.last_error = result.error or "empty_response"
            self.logger.log(EV_ERROR, turn=turn, detail=self.state.last_error)
            reply = "这轮模型调用没有完成。你的输入已保存，可以点击“重试本轮”。"
            self.state.messages.append({"role": "assistant", "content": reply})
            self.logger.log(EV_AI_REPLY, turn=turn, stage=self.state.stage, text=reply, error=self.state.last_error)
            self.checkpoint("turn_failed")
            return TurnResult(reply, error=self.state.last_error, progress=self.evaluate_progress())
        data = parse_json(result.text)
        errors = validate_reply(data, self.state)
        if errors:
            self.logger.log("reply_rejected", turn=turn, errors=errors, raw=result.text)
            repaired = self._call(messages + [{"role": "user", "content":
                "上一份回复未通过校验：" + ",".join(errors) + "。请重新按本轮 JSON 契约生成；只能问一个问题，早期阶段不得给方案。"}],
                "repair", json_mode=True, temperature=0.2)
            data = parse_json(repaired.text) if not repaired.error else None
            errors = validate_reply(data, self.state)
            if errors:
                self.logger.log("reply_fallback", turn=turn, errors=errors, raw=repaired.text)
                hint = next(iter(self.evaluate_progress().hints), "这一步你最想检验的判断是什么")
                data = safe_reply(self.state, user_input, hint)
        intent = data["intent"]
        # 明确索要方案的早期输入采用确定的回航答复；不让模型自行放行成品。
        if self.state.stage < 4 and (requests_solution(user_input) or intent == "requesting_solution"):
            data = safe_reply(self.state, user_input, next(iter(self.evaluate_progress().hints), "你最想检验的前提是什么"), "requesting_solution")
            intent = data["intent"]
        branch_title = ""
        br = data.get("branch")
        if intent in ("diverging", "requesting_solution") and not br:
            br = {"title": "执行方案分支" if intent == "requesting_solution" else user_input[:24], "summary": user_input[:500]}
        if br:
            branch = add_branch(self.state, br["title"], br.get("summary", ""),
                                origin=ORIGIN_USER if intent != "answering" else ORIGIN_AI,
                                turn=turn, parent_id=self.state.active_branch_id or None)
            if branch:
                self.logger.log(EV_BRANCH_CREATED, turn=turn, stage=self.state.stage, branch=asdict(branch), branch_id=branch.id, title=branch.title)
            branch_title = br["title"]
        if intent in ("diverging", "requesting_solution") and not data["return_note"]:
            data["return_note"] = "这个方向已保存，我们回到当前阶段继续。"
        added = apply_updates(self.state, data.get("state_updates"), turn, user_text=user_input)
        if data["return_note"]:
            self.logger.log(EV_RETURN, turn=turn, stage=self.state.stage, note=data["return_note"], intent=intent)
        reply = self._assemble_reply(data["respond"], data["return_note"], data["question"], branch_title)
        active = self.state.active_branch()
        if active:
            active.exploration.append({"turn": turn, "user": user_input, "reply": reply})
        self.state.expected_reply = data.get("expected_reply") if data.get("expected_reply") in ("open", "choice") else "open"
        self.state.messages.append({"role": "assistant", "content": reply})
        self.state.pending_input = self.state.last_error = ""
        level = engagement_level(self.state.recent_inputs)
        self.logger.log(EV_AI_REPLY, turn=turn, stage=self.state.stage, text=reply, intent=intent,
                        action=data["action"], question=data["question"], respond=data["respond"],
                        return_note=data["return_note"], engagement=level, mocked=result.mocked)
        progress = self.evaluate_progress()
        if progress.can_advance and not was_complete and not progress.is_last:
            self.logger.log(EV_STAGE_SUGGEST, turn=turn, stage=self.state.stage)
        self.checkpoint("turn_completed")
        return TurnResult(reply, intent=intent, respond=data["respond"], return_note=data["return_note"],
                          question=data["question"], branch_title=branch_title, added=added, progress=progress,
                          usage=result.usage, mocked=result.mocked, engagement=level)

    @staticmethod
    def _assemble_reply(respond, return_note, question, branch_title):
        return "\n\n".join(p for p in (respond, f"🔖 已存入想法分叉树：**{branch_title}**" if branch_title else "",
                                       return_note, f"**{question}**" if question else "") if p)

    def confirm_item(self, collection: str, item_id: str) -> bool:
        item = next((x for x in getattr(self.state, collection) if x.id == item_id), None)
        if not item:
            return False
        if collection == "analogies" and len(item.mapping.strip()) < 4:
            return False
        item.first_origin = item.first_origin or item.origin
        if item.origin == ORIGIN_AI:
            item.origin = ORIGIN_CO
        item.confirmed, item.confirmed_turn = True, self.state.turn
        item.evidence.append({"source": "user_confirmation", "turn": self.state.turn, "quote": "用户在界面确认本条内容"})
        self.logger.log("item_confirmed", collection=collection, item=asdict(item), turn=self.state.turn)
        self.checkpoint("item_confirmed")
        return True

    def confirm_stage(self) -> bool:
        sid = self.state.stage
        if sid == 4 and not all(c.met(self.state) for c in get_stage(4).criteria if c.key != "confirmed"):
            return False
        if sid == 5 and (not self.state.stage_confirmed(4) or not all(c.met(self.state) for c in get_stage(5).criteria if c.key != "confirmed")):
            return False
        self.state.confirmations[str(sid)] = {"signature": fingerprint(self.state.stage_payload(sid)),
                                             "turn": self.state.turn, "at": _now()}
        self.logger.log("stage_confirmed", stage=sid, turn=self.state.turn, payload=self.state.stage_payload(sid))
        if sid == 4:
            self._snapshot(4, True)
        return self.checkpoint("stage_confirmed")

    def confirm_stage_items(self) -> None:
        groups = {1: ("elements", "relations"), 2: ("assumptions", "tensions"), 3: ("analogies",)}.get(self.state.stage, ())
        for group in groups:
            for item in getattr(self.state, group):
                if not item.confirmed:
                    self.confirm_item(group, item.id)

    def _snapshot(self, stage: int, confirmed: bool) -> None:
        graph = copy.deepcopy(self.state.graph())
        if stage == 1:
            graph["problem"] = self.state.core_problem
            if confirmed and not self.state.original_problem:
                self.state.original_problem = self.state.core_problem
        self.state.snapshots.append({"stage": stage, "revision": self.state.revision, "turn": self.state.turn,
                                     "at": _now(), "confirmed": confirmed, "graph": graph})

    def advance_stage(self, force: bool = False) -> bool:
        progress = self.evaluate_progress()
        if progress.is_last or (not progress.can_advance and not force):
            return False
        old = self.state.stage
        if old == 1 and not self.state.baseline():
            self._snapshot(1, progress.can_advance)
        self.state.pending_card = old
        self.state.stage += 1
        self.state.recent_inputs = []
        self.state.expected_reply = "open"
        self.logger.log(EV_STAGE_ADVANCE, **{"from": old}, to=self.state.stage, turn=self.state.turn,
                        forced=not progress.can_advance, criteria_met=progress.met, direction="forward")
        self.checkpoint("stage_advanced")
        return True

    def back_stage(self) -> bool:
        if self.state.stage <= 1:
            return False
        old = self.state.stage
        self.state.stage -= 1
        self.state.completed_at = ""
        self.state.recent_inputs = []
        self.logger.log(EV_STAGE_ADVANCE, **{"from": old}, to=self.state.stage, turn=self.state.turn,
                        forced=False, direction="back")
        self.checkpoint("stage_back")
        return True

    def update_item(self, collection: str, item_id: str, values: dict, persist: bool = True) -> bool:
        if collection not in ITEM_TYPES:
            return False
        item = next((x for x in getattr(self.state, collection) if x.id == item_id), None)
        if not item:
            return False
        before = asdict(item)
        editable = set(before) - {"id", "turn", "evidence", "first_origin", "updated_turn", "confirmed", "confirmed_turn", "locked_fields"}
        for key, value in values.items():
            if key in editable:
                setattr(item, key, value)
                if key not in item.locked_fields:
                    item.locked_fields.append(key)
        item.first_origin = item.first_origin or before["origin"]
        if "origin" not in values and item.origin == ORIGIN_AI:
            item.origin = ORIGIN_CO
        item.confirmed = True
        item.confirmed_turn = item.updated_turn = self.state.turn
        item.evidence.append({"source": "user_edit", "turn": self.state.turn, "fields": values})
        if collection == "elements":
            for r in self.state.relations:
                if r.source_id == item.id or (not r.source_id and r.source == before["name"]):
                    r.source_id, r.source = item.id, item.name
                if r.target_id == item.id or (not r.target_id and r.target == before["name"]):
                    r.target_id, r.target = item.id, item.name
        if collection == "relations":
            for side in ("source", "target"):
                el = next((e for e in self.state.elements if e.id == getattr(item, side + "_id")), None)
                if el:
                    setattr(item, side, el.name)
        self.logger.log(EV_USER_EDIT, action="edit_" + collection, item_id=item.id,
                        before=before, after=asdict(item), new=next(iter(values.values()), ""), turn=self.state.turn)
        if persist:
            self.checkpoint("user_edit")
        return True

    def delete_item(self, collection: str, item_id: str) -> None:
        items = getattr(self.state, collection)
        item = next((x for x in items if x.id == item_id), None)
        if not item:
            return
        if collection == "elements":
            for r in list(self.state.relations):
                if item.id in (r.source_id, r.target_id) or item.name in (r.source, r.target):
                    self.delete_item("relations", r.id)
        items.remove(item)
        self.state.tombstones.append({"collection": collection, "id": item.id,
                                      "identity": identity(collection, asdict(item)), "item": asdict(item), "turn": self.state.turn})
        self.logger.log(EV_USER_EDIT, action="delete_" + collection, item=asdict(item), turn=self.state.turn)
        self.checkpoint("user_delete")

    def add_item(self, collection: str, values: dict, persist: bool = True):
        cls = ITEM_TYPES[collection]
        item = cls(**values, origin=ORIGIN_USER, first_origin=ORIGIN_USER, confirmed=True,
                   confirmed_turn=self.state.turn, turn=self.state.turn, locked_fields=list(values))
        getattr(self.state, collection).append(item)
        # 明确手动重新添加时才取消对应删除保护。
        self.state.tombstones = [x for x in self.state.tombstones if not (x["collection"] == collection and x["identity"] == identity(collection, asdict(item)))]
        self.logger.log(EV_USER_EDIT, action="add_" + collection, item=asdict(item), turn=self.state.turn)
        if persist:
            self.checkpoint("user_add")
        return item

    def update_fields(self, values: dict, persist: bool = True) -> None:
        allowed = {"core_problem", "reframed_problem", "solution_framework", "change_reason", "confusions"}
        locks = self.state.research.setdefault("locked_fields", [])
        for key, value in values.items():
            if key == "validation":
                for k, val in value.items():
                    if k in self.state.validation.__dataclass_fields__:
                        setattr(self.state.validation, k, val.strip())
                        if "validation." + k not in locks:
                            locks.append("validation." + k)
            elif key in allowed:
                setattr(self.state, key, value)
                if key not in locks:
                    locks.append(key)
                if key == "core_problem":
                    self.state.research["core_locked"] = True
        self.logger.log(EV_USER_EDIT, action="edit_fields", values=values, turn=self.state.turn)
        if persist:
            self.checkpoint("user_fields")

    def restore_deleted(self, item_id: str) -> bool:
        record = next((x for x in reversed(self.state.tombstones) if x["id"] == item_id), None)
        if not record:
            return False
        group, data = record["collection"], record["item"]
        if group == "relations":
            ids = {e.id for e in self.state.elements}
            if data.get("source_id") not in ids or data.get("target_id") not in ids:
                return False
        if any(x.id == item_id for x in getattr(self.state, group)):
            return False
        item = ITEM_TYPES[group](**data)
        item.evidence.append({"source": "user_restore", "turn": self.state.turn, "quote": "用户恢复此前删除的记录"})
        getattr(self.state, group).append(item)
        self.state.tombstones.remove(record)
        self.logger.log(EV_USER_EDIT, action="restore_" + group, item=asdict(item), turn=self.state.turn)
        return self.checkpoint("user_restore")

    def create_branch(self, title: str, summary: str, parent_id=None):
        branch = add_branch(self.state, title, summary, turn=self.state.turn, parent_id=parent_id)
        if branch:
            branch.confirmed = True
            self.logger.log(EV_BRANCH_CREATED, branch=asdict(branch), branch_id=branch.id, title=title, turn=self.state.turn)
            self.logger.log(EV_USER_EDIT, action="add_branch", branch_id=branch.id, turn=self.state.turn)
            self.checkpoint("branch_created")
        return branch

    def set_branch_status(self, branch_id: str, status: str) -> bool:
        if status not in {"exploring", "parked", "dropped"}:
            return False  # 合并必须经过 merge_branch
        branch = next((b for b in self.state.branches if b.id == branch_id), None)
        if not branch:
            return False
        if status == "exploring":
            active = self.state.active_branch()
            if active and active.id != branch.id:
                active.status = "parked"
            self.state.active_branch_id = branch.id
            self.state.messages.append({"role": "assistant", "content":
                f"现在展开 **{branch.title}**。\n\n{branch.summary}\n\n**围绕这个方向，你最想检验的判断是什么？**"})
        elif self.state.active_branch_id == branch.id:
            self.state.active_branch_id = ""
        branch.status = status
        self.logger.log(EV_BRANCH_STATUS, branch_id=branch.id, status=status, turn=self.state.turn)
        self.checkpoint("branch_status")
        return True

    def merge_branch(self, branch_id: str, reason: str, reframed: str, relation_values: dict) -> bool:
        branch = next((b for b in self.state.branches if b.id == branch_id), None)
        ids = {e.id for e in self.state.elements}
        if self.state.stage < 4 or not branch or len(reason.strip()) < 8 or len(reframed.strip()) < 8:
            return False
        if relation_values.get("source_id") not in ids or relation_values.get("target_id") not in ids or relation_values["source_id"] == relation_values["target_id"]:
            return False
        existing = next((r for r in self.state.relations if r.source_id == relation_values["source_id"] and r.target_id == relation_values["target_id"]), None)
        by_id = {e.id: e.name for e in self.state.elements}
        relation_values = {**relation_values, "source": by_id[relation_values["source_id"]], "target": by_id[relation_values["target_id"]]}
        if existing:
            self.update_item("relations", existing.id, relation_values, persist=False)
            relation = existing
        else:
            relation = self.add_item("relations", relation_values, persist=False)
        branch.status, branch.merge_reason = "merged", reason.strip()
        branch.merged_relation_ids = [relation.id]
        if self.state.active_branch_id == branch_id:
            self.state.active_branch_id = ""
        self.update_fields({"reframed_problem": reframed.strip(), "change_reason": reason.strip()}, persist=False)
        self.logger.log(EV_BRANCH_STATUS, branch_id=branch_id, status="merged", reason=reason,
                        relation_ids=[relation.id], turn=self.state.turn)
        return self.checkpoint("branch_merged")

    def generate_card(self, stage_id: Optional[int] = None) -> Optional[Card]:
        # 确定性整理已记录材料，避免额外模型调用编造阶段产物。
        sid = stage_id or self.state.stage
        s = self.state
        texts = lambda items, attr: "；".join(getattr(x, attr) + ("（待确认）" if not x.confirmed else "") for x in items) or "尚未记录"
        contents = {
            1: {"核心问题": s.original_problem or s.core_problem, "关键元素": texts(s.elements, "name"),
                "元素关系": "；".join(f"{r.source} →{r.kind}→ {r.target}" for r in s.relations), "当前困惑": "；".join(s.confusions)},
            2: {"隐含假设": texts(s.assumptions, "text"), "固定框架": "；".join(a.text for a in s.assumptions if a.status == "identified"),
                "可能的认知限制": "；".join(t.label for t in s.tensions)},
            3: {"类比来源": texts(s.analogies, "source_domain"), "新视角": texts(s.analogies, "insight"),
                "反转问题": "；".join(a.insight for a in s.analogies if a.kind == "反转"), "顿悟线索": texts(s.analogies, "mapping")},
            4: {"新问题定义": s.reframed_problem, "新结构图": s.change_reason, "新方案框架": s.solution_framework},
            5: {"验证结果": s.validation.answers_original, "风险点": s.validation.risks,
                "迁移场景": s.validation.transfer, "最终总结": f"成功例：{s.validation.success_example}\n失效例：{s.validation.counterexample}\n后续检验：{s.validation.next_test}"},
        }
        card = Card(stage=sid, title=f"阶段{sid} · {get_stage(sid).name}", fields=contents[sid],
                    turn=s.turn, state_revision=s.revision, status="confirmed" if get_stage(sid).is_complete(s) else "draft",
                    source_signature=fingerprint(s.stage_payload(sid)))
        old = s.card_for_stage(sid)
        if old:
            card.id = old.id
            s.cards[s.cards.index(old)] = card
        else:
            s.cards.append(card)
        if s.pending_card == sid:
            s.pending_card = 0
        self.logger.log(EV_CARD, stage=sid, turn=s.turn, card=asdict(card))
        return card if self.checkpoint("card_generated") else None

    def generate_report(self) -> str:
        # 以实际快照和确认事件生成可审计报告；不把模型的事后叙述当转折事实。
        s = self.state
        baseline = s.baseline()
        changes = graph_diff(baseline["graph"], s.graph()) if baseline else []
        lines = ["# 思维变化报告", f"会话：{s.session_id} · 状态版本：{s.revision}",
                 "## 最初的问题", s.original_input or "尚未输入", "用户确认的问题表征：" + (s.original_problem or "尚未确认"),
                 "## 假设与映射"]
        for group, attr in ((s.assumptions, "text"), (s.analogies, "mapping")):
            for item in group:
                lines.append(f"- [{item.id}] {getattr(item, attr)}（{'用户已确认' if item.confirmed else '待确认'}；第{item.turn}轮提出，第{item.confirmed_turn}轮确认）")
                for e in item.evidence:
                    if e.get("quote"):
                        lines.append(f"  - 第{e.get('turn', 0)}轮／{e.get('source')}：{e['quote']}")
        lines += ["## 结构变化与用户解释", s.change_reason or "尚未记录用户解释"]
        def describe(collection, obj):
            if not obj:
                return "无"
            if collection == "elements":
                return f"{obj['name']}（{obj['kind']}）"
            if collection == "relations":
                return f"{obj['source']} → {obj['kind']} → {obj['target']}"
            return f"{obj['text']}（{obj['status']}）"
        for c in changes:
            lines.append(f"- [{c['id']}] {describe(c['collection'], c['before'])} → {describe(c['collection'], c['after'])}")
        lines += ["## 关键操作时间线"]
        for e in self.logger.events:
            description = ""
            if e["event"] == "item_confirmed":
                item = e.get("item", {})
                content = next((item[k] for k in ("name", "text", "source_domain", "content", "source", "pole_a") if item.get(k)), "认知条目")
                description = f"用户查收：{content} [{item.get('id', '')}]"
            elif e["event"] == "stage_confirmed":
                description = f"用户确认阶段{e.get('stage')}成果"
            elif e["event"] == EV_STAGE_ADVANCE:
                description = f"阶段{e.get('from')} → 阶段{e.get('to')}" + ("（未达标，用户选择跳过）" if e.get("forced") else "")
            elif e["event"] == EV_BRANCH_STATUS:
                status = {"exploring": "展开探索", "parked": "保存并回主线", "dropped": "放弃", "merged": "整合入主线"}.get(e.get("status"), e.get("status", ""))
                description = f"分支{e.get('branch_id')}：{status}；{e.get('reason', '')}"
            if description:
                lines.append(f"- {e['ts']}／第{e.get('turn', 0)}轮：{description}")
        validation_labels = {"answers_original": "回应原问题", "risks": "风险与失效条件", "transfer": "迁移场景",
                             "success_example": "成功例", "counterexample": "失效例", "next_test": "后续验证动作"}
        lines += ["## 新问题定义与框架", s.reframed_problem or "尚未形成", s.solution_framework or "尚未记录方案框架",
                  "## 验证结果", *[f"- {validation_labels[k]}：{v or '尚未记录'}" for k, v in asdict(s.validation).items()],
                  "## 仍然开放的分支", *[f"- {b.title}：{b.summary}" for b in s.open_branches()],
                  "## 使用说明", "本报告记录用户确认、结构编辑与原话证据，不自动断言发生了创造性突破。"]
        s.report = "\n\n".join(lines)
        s.report_signature = s.artifact_signature()
        self.logger.log(EV_REPORT, turn=s.turn, report=s.report, signature=s.report_signature)
        self.checkpoint("report_generated")
        return s.report

    def complete_session(self) -> bool:
        if self.state.completed_at:
            return True
        if self.state.stage != 5 or not self.evaluate_progress().can_advance:
            return False
        if not self.generate_card(5):
            return False
        self.generate_report()
        if self.save_error:
            return False
        self.state.completed_at = _now()
        completion = self.logger.defer(EV_COMPLETE, turn=self.state.turn, completed_at=self.state.completed_at,
                        final_state=self.state.to_dict())
        if not self.checkpoint("session_completed"):
            self.logger.events.remove(completion)
            if completion in self.logger._pending:
                self.logger._pending.remove(completion)
            self.state.completed_at = ""
            return False
        return True

    def save_feedback(self, values: dict) -> bool:
        self.state.feedback = values
        self.logger.log("user_feedback", values=values, turn=self.state.turn)
        return self.checkpoint("feedback")
