"""可追溯的认知状态；模型建议与用户确认分别保存。"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from typing import Any, Dict, List, Optional

ORIGIN_USER, ORIGIN_AI, ORIGIN_CO = "user", "ai", "co"
ORIGIN_LABELS = {"user": "用户提出", "ai": "AI 提议", "co": "共同整合"}
ELEMENT_KINDS = ["人", "物", "目标", "限制", "资源", "情境"]
RELATION_KINDS = ["因果", "冲突", "依赖", "约束", "协作"]
SCHEMA_VERSION = 3


def _nid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@dataclass(kw_only=True)
class Provenance:
    first_origin: str = ""
    confirmed: bool = False
    confirmed_turn: int = 0
    updated_turn: int = 0
    evidence: List[dict] = field(default_factory=list)
    pinned: bool = False
    locked_fields: List[str] = field(default_factory=list)


@dataclass
class Element(Provenance):
    name: str
    kind: str = "情境"
    note: str = ""
    origin: str = ORIGIN_USER
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("el"))


@dataclass
class Relation(Provenance):
    source: str
    target: str
    kind: str = "依赖"
    note: str = ""
    source_id: str = ""
    target_id: str = ""
    origin: str = ORIGIN_USER
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("rel"))


@dataclass
class Assumption(Provenance):
    text: str
    status: str = "identified"
    # evidence 继承自 Provenance，旧字符串会在 from_dict 中迁移。
    origin: str = ORIGIN_AI
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("asm"))


@dataclass
class Tension(Provenance):
    pole_a: str
    pole_b: str
    note: str = ""
    status: str = "open"
    origin: str = ORIGIN_AI
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("tsn"))

    @property
    def label(self) -> str:
        return f"{self.pole_a} vs {self.pole_b}"


@dataclass
class Analogy(Provenance):
    source_domain: str
    mapping: str = ""
    insight: str = ""
    kind: str = "类比"
    origin: str = ORIGIN_AI
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("ana"))


@dataclass
class Material(Provenance):
    content: str
    kind: str = "经验"  # 经验 / 偏好 / 价值判断 / 限制
    used_in: List[str] = field(default_factory=list)
    origin: str = ORIGIN_USER
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("mat"))


@dataclass
class Branch(Provenance):
    title: str
    summary: str = ""
    parent_id: Optional[str] = None
    status: str = "parked"
    exploration: List[dict] = field(default_factory=list)
    merge_reason: str = ""
    merged_relation_ids: List[str] = field(default_factory=list)
    origin: str = ORIGIN_USER
    turn: int = 0
    id: str = field(default_factory=lambda: _nid("br"))


@dataclass
class Contribution(Provenance):
    content: str
    origin: str = ORIGIN_USER
    turn: int = 0
    stage: int = 1
    id: str = field(default_factory=lambda: _nid("ctb"))


@dataclass
class Card:
    stage: int
    title: str
    fields: Dict[str, Any] = field(default_factory=dict)
    turn: int = 0
    created_at: str = field(default_factory=_now)
    id: str = field(default_factory=lambda: _nid("card"))
    state_revision: int = 0
    status: str = "draft"
    source_signature: str = ""


@dataclass
class Validation:
    answers_original: str = ""
    risks: str = ""
    transfer: str = ""
    success_example: str = ""
    counterexample: str = ""
    next_test: str = ""


ITEM_TYPES = {"elements": Element, "relations": Relation, "assumptions": Assumption,
              "tensions": Tension, "analogies": Analogy, "materials": Material,
              "branches": Branch, "contributions": Contribution}


@dataclass
class CognitiveState:
    session_id: str = field(default_factory=lambda: _nid("s"))
    created_at: str = field(default_factory=_now)
    schema_version: int = SCHEMA_VERSION
    revision: int = 0
    original_input: str = ""
    original_problem: str = ""
    core_problem: str = ""
    reframed_problem: str = ""
    solution_framework: str = ""
    change_reason: str = ""
    elements: List[Element] = field(default_factory=list)
    relations: List[Relation] = field(default_factory=list)
    assumptions: List[Assumption] = field(default_factory=list)
    tensions: List[Tension] = field(default_factory=list)
    analogies: List[Analogy] = field(default_factory=list)
    materials: List[Material] = field(default_factory=list)
    branches: List[Branch] = field(default_factory=list)
    contributions: List[Contribution] = field(default_factory=list)
    confusions: List[str] = field(default_factory=list)
    validation: Validation = field(default_factory=Validation)
    stage: int = 1
    cards: List[Card] = field(default_factory=list)
    turn: int = 0
    engagement: Dict[str, Dict[str, int]] = field(default_factory=dict)
    recent_inputs: List[str] = field(default_factory=list)
    confirmations: Dict[str, dict] = field(default_factory=dict)
    snapshots: List[dict] = field(default_factory=list)
    tombstones: List[dict] = field(default_factory=list)
    active_branch_id: str = ""
    completed_at: str = ""
    report: str = ""
    report_signature: str = ""
    messages: List[dict] = field(default_factory=list)
    research: Dict[str, Any] = field(default_factory=dict)
    feedback: Dict[str, Any] = field(default_factory=dict)
    last_turn_changes: List[dict] = field(default_factory=list)
    expected_reply: str = "open"
    pending_card: int = 0
    pending_input: str = ""
    last_error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CognitiveState":
        if not isinstance(data, dict):
            raise ValueError("认知状态必须是对象")
        if data.get("schema_version", 1) > SCHEMA_VERSION:
            raise ValueError("该会话来自更新版本，请先升级系统")
        known = {f.name for f in fields(cls)}
        args = {k: v for k, v in data.items() if k in known}
        for key, typ in {**ITEM_TYPES, "cards": Card}.items():
            valid = {f.name for f in fields(typ)}
            values = []
            for raw in args.get(key, []):
                v = {k: val for k, val in raw.items() if k in valid}
                if isinstance(v.get("evidence"), str):
                    v["evidence"] = [{"quote": v["evidence"], "source": "legacy", "turn": v.get("turn", 0)}]
                values.append(typ(**v))
            args[key] = values
        args["validation"] = Validation(**{k: v for k, v in args.get("validation", {}).items()
                                          if k in {f.name for f in fields(Validation)}})
        args["schema_version"] = SCHEMA_VERSION
        state = cls(**args)
        if state.stage not in range(1, 6):
            raise ValueError("会话阶段无效")
        # 老版本按名称关联的边转换为稳定 ID；不把旧归属冒充为用户确认。
        by_name = {e.name: e.id for e in state.elements}
        for r in state.relations:
            r.source_id = r.source_id or by_name.get(r.source, "")
            r.target_id = r.target_id or by_name.get(r.target, "")
        return state

    def to_prompt_json(self, max_items: int = 8) -> str:
        """保留映射、归属、确认、原话证据与当前分支；对每类和每字段设预算。"""
        limit = max(1, min(max_items, 24))

        def compact(v):
            if isinstance(v, str):
                return v[:700]
            if isinstance(v, list):
                return [compact(x) for x in v[-limit:]]
            if isinstance(v, dict):
                return {k: compact(x) for k, x in v.items() if x not in ("", [], None)}
            return v

        def select(items):
            pinned = [x for x in items if x.pinned]
            others = sorted([x for x in items if not x.pinned], key=lambda x: x.updated_turn or x.turn, reverse=True)
            return [compact(asdict(x)) for x in (pinned + others)[:limit]]

        data = {"原始输入": self.original_input, "原始问题": self.original_problem,
                "核心问题": self.core_problem, "关键元素": select(self.elements),
                "元素关系": select(self.relations), "隐含假设": select(self.assumptions),
                "问题张力": select(self.tensions), "类比与新视角": select(self.analogies),
                "个人材料": select(self.materials), "想法分支": select(self.branches),
                "用户贡献": select(self.contributions), "当前困惑": self.confusions[-limit:],
                "重组后问题定义": self.reframed_problem, "新方案框架": self.solution_framework,
                "变化解释": self.change_reason, "验证": asdict(self.validation),
                "当前阶段": self.stage, "用户确认": self.confirmations,
                "已删除请勿恢复": self.tombstones[-limit:]}
        if self.stage >= 4 and self.baseline():
            data["原始结构快照"] = compact(self.baseline()["graph"])
        active = self.active_branch()
        if active:
            data["正在探索的分支"] = compact(asdict(active))
        packed = compact(data)
        encoded = json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
        # 逐步缩小各类尾部，保留优先条目和字段语义，始终返回有效 JSON。
        string_budget = 350
        while len(encoded) > 16000:
            lists = [v for v in packed.values() if isinstance(v, list) and len(v) > 1]
            if lists:
                max(lists, key=lambda xs: len(json.dumps(xs, ensure_ascii=False))).pop()
            else:
                def trim(value):
                    if isinstance(value, str): return value[:string_budget]
                    if isinstance(value, list): return [trim(x) for x in value[:2]]
                    if isinstance(value, dict): return {k: trim(v) for k,v in value.items()}
                    return value
                packed = trim(packed)
                string_budget = max(8, string_budget // 2)
            encoded = json.dumps(packed, ensure_ascii=False, separators=(",", ":"))
        return encoded

    def record_user_turn(self, text: str) -> None:
        e = self.engagement.setdefault(str(self.stage), {"turns": 0, "chars": 0})
        e["turns"] += 1
        e["chars"] += len(text.strip())
        # 用户在回答系统选项时，短答不作低参与度证据。
        sample = "用户已完成本轮选项选择并作出明确判断" if self.expected_reply == "choice" and text.strip() in {
            "是", "不是", "对", "不对", "第一个", "第二个", "第三个", "1", "2", "3", "A", "B", "C"} else text.strip()
        self.recent_inputs = (self.recent_inputs + [sample])[-5:]

    def stage_turns(self, stage: int) -> int:
        return self.engagement.get(str(stage), {}).get("turns", 0)

    def stage_chars(self, stage: int) -> int:
        return self.engagement.get(str(stage), {}).get("chars", 0)

    def open_branches(self) -> List[Branch]:
        return [b for b in self.branches if b.status in ("parked", "exploring")]

    def active_branch(self) -> Optional[Branch]:
        return next((b for b in self.branches if b.id == self.active_branch_id and b.status == "exploring"), None)

    def card_for_stage(self, stage: int) -> Optional[Card]:
        return next((c for c in self.cards if c.stage == stage), None)

    @staticmethod
    def owned_by_user(items) -> int:
        return sum(1 for i in items if i.confirmed and i.origin in (ORIGIN_USER, ORIGIN_CO))

    def user_contribution_ratio(self) -> float:
        confirmed = [c for c in self.contributions if c.confirmed]
        return sum(c.origin == ORIGIN_USER for c in confirmed) / len(confirmed) if confirmed else 0.0

    def graph(self) -> dict:
        return {"problem": self.reframed_problem or self.core_problem,
                "elements": [asdict(e) for e in self.elements],
                "relations": [asdict(r) for r in self.relations],
                "assumptions": [asdict(a) for a in self.assumptions]}

    def baseline(self) -> Optional[dict]:
        return next((x for x in self.snapshots if x["stage"] == 1 and x.get("confirmed")), None)

    def stage_payload(self, stage: int) -> dict:
        def stable(value):
            if isinstance(value, list):
                return [stable(x) for x in value]
            if isinstance(value, dict):
                return {k: stable(v) for k, v in value.items() if k not in {"evidence", "updated_turn", "confirmed_turn", "pinned", "locked_fields"}}
            return value

        if stage == 1:
            return stable({"problem": self.core_problem, "elements": [asdict(x) for x in self.elements],
                    "relations": [asdict(x) for x in self.relations], "confusions": self.confusions})
        if stage == 2:
            return stable({"assumptions": [asdict(x) for x in self.assumptions], "tensions": [asdict(x) for x in self.tensions]})
        if stage == 3:
            return stable({"analogies": [asdict(x) for x in self.analogies]})
        reframe = {"graph": self.graph(), "reframed": self.reframed_problem,
                   "framework": self.solution_framework, "reason": self.change_reason}
        if stage == 4:
            return stable(reframe)
        return stable({"restructure": reframe, "validation": asdict(self.validation)})

    def stage_confirmed(self, stage: int) -> bool:
        return self.confirmations.get(str(stage), {}).get("signature") == fingerprint(self.stage_payload(stage))

    def artifact_signature(self) -> str:
        return fingerprint({"stage4": self.stage_payload(4), "stage5": self.stage_payload(5),
                            "analogies": [asdict(a) for a in self.analogies],
                            "branches": [asdict(b) for b in self.branches], "snapshots": self.snapshots})


def graph_diff(before: dict, after: dict) -> List[dict]:
    """比较稳定 ID 的节点与有向边；不使用词袋相似度宣称认知突破。"""
    changes = []
    for key, attrs in (("elements", ("name", "kind")),
                       ("relations", ("source_id", "target_id", "kind")),
                       ("assumptions", ("text", "status"))):
        old = {x["id"]: x for x in before.get(key, [])}
        new = {x["id"]: x for x in after.get(key, [])}
        for ident in sorted(old.keys() | new.keys()):
            a, b = old.get(ident), new.get(ident)
            if a and b and all(a.get(k) == b.get(k) for k in attrs):
                continue
            changes.append({"collection": key, "id": ident, "operation": "add" if not a else "delete" if not b else "update",
                            "before": a, "after": b})
    return changes
