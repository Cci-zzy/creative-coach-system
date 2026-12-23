"""按稳定 ID 合并认知条目，保留查收状态、证据与删除记录。"""
from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any, Dict, Optional
from .schema import (CognitiveState, Branch, ITEM_TYPES, ORIGIN_AI, ORIGIN_USER, ORIGIN_CO,
                     ELEMENT_KINDS, RELATION_KINDS)


def _norm(value: str) -> str:
    return re.sub(r"[\s，。、；：,.;:!?！？（）()「」\"']+", "", str(value or "")).lower()


def _similar(a: str, b: str, thresh: float = 1.0) -> bool:
    # 不吞掉否定词、角色顺序和包含关系；语义合并由用户明确操作。
    return bool(_norm(a)) and _norm(a) == _norm(b)


def _s(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "；".join(_s(x) for x in value)[:2000]
    if isinstance(value, dict):
        return "；".join(f"{k}:{_s(v)}" for k, v in value.items())[:2000]
    return str(value).strip()[:2000]


def _as_dicts(value) -> list:
    if not value:
        return []
    if not isinstance(value, list):
        value = [value]
    return [x if isinstance(x, dict) else {"_text": x} for x in value[:32] if isinstance(x, (dict, str))]


def identity(collection: str, d: dict) -> str:
    keys = {"elements": ("name",), "relations": ("source_id", "target_id", "kind"),
            "assumptions": ("text",), "tensions": ("pole_a", "pole_b"),
            "analogies": ("source_domain",), "contributions": ("content",),
            "materials": ("content",), "branches": ("title",)}
    return "|".join(_norm(d.get(k, "")) for k in keys[collection])


def _quote(d: dict, user_text: str) -> str:
    quote = d.get("user_quote") or (d.get("evidence") if isinstance(d.get("evidence"), str) else "")
    return quote.strip() if isinstance(quote, str) and quote.strip() and quote.strip() in user_text else ""


def apply_updates(state: CognitiveState, updates: Optional[Dict[str, Any]], turn: int,
                  user_text: str = "") -> Dict[str, int]:
    added = {k: 0 for k in (*ITEM_TYPES, "confusions") if k != "branches"}
    if not isinstance(updates, dict):
        return added
    if _s(updates.get("core_problem")):
        # 用户手动纠正的核心表述不再被历史抽取覆盖。
        if not state.research.get("core_locked"):
            state.core_problem = _s(updates["core_problem"])
    for key in ("reframed_problem", "solution_framework", "change_reason"):
        if state.stage >= 4 and _s(updates.get(key)) and key not in state.research.get("locked_fields", []):
            setattr(state, key, _s(updates[key]))
    for raw in _as_dicts(updates.get("confusions") if "confusions" not in state.research.get("locked_fields", []) else None):
        text = _s(raw.get("_text") or raw.get("text"))
        if text and not any(_similar(text, c) for c in state.confusions):
            state.confusions.append(text)
            added["confusions"] += 1

    editable = {
        "elements": ("name", "kind", "note"),
        "relations": ("source", "target", "source_id", "target_id", "kind", "note"),
        "assumptions": ("text", "status"),
        "tensions": ("pole_a", "pole_b", "note", "status"),
        "analogies": ("source_domain", "mapping", "insight", "kind"),
        "contributions": ("content",), "materials": ("content", "kind"),
    }
    for collection, attrs in editable.items():
        items = getattr(state, collection)
        for raw in _as_dicts(updates.get(collection)):
            d = dict(raw)
            primary = attrs[0]
            if d.get("_text") and not d.get(primary):
                d[primary] = d["_text"]
            if collection == "tensions" and d.get("_text"):
                parts = re.split(r"\s+vs\.?\s+", d["_text"], maxsplit=1, flags=re.I)
                if len(parts) == 2:
                    d.update(pole_a=parts[0], pole_b=parts[1])
            existing = next((x for x in items if x.id == d.get("id")), None)
            if collection == "relations":
                # 只有已存在的节点可以成为端点；禁止模糊子串匹配连接错人。
                for side in ("source", "target"):
                    eid = d.get(side + "_id") or (getattr(existing, side + "_id") if existing else "")
                    name = d.get(side) or (getattr(existing, side) if existing else "")
                    el = next((x for x in state.elements if x.id == eid), None) if eid else None
                    el = el or next((x for x in state.elements if _similar(x.name, name)), None)
                    if el:
                        d[side], d[side + "_id"] = el.name, el.id
                    else:
                        d[side + "_id"] = ""
                if not d.get("source_id") or not d.get("target_id") or d["source_id"] == d["target_id"]:
                    continue
            if not existing:
                ident = identity(collection, d)
                existing = next((x for x in items if identity(collection, asdict(x)) == ident), None)
            if any(t["collection"] == collection and (t["id"] == d.get("id") or
                   t["identity"] == identity(collection, d)) for t in state.tombstones):
                continue
            if not existing and not _s(d.get(primary)):
                continue
            if collection == "tensions" and not (d.get("pole_b") or existing):
                continue
            if collection == "elements" and d.get("kind") not in ELEMENT_KINDS:
                d.pop("kind", None)
            if collection == "relations" and d.get("kind") not in RELATION_KINDS:
                d.pop("kind", None)
            if collection == "assumptions" and d.get("status") not in ("identified", "challenged", "reversed"):
                d.pop("status", None)
            if collection == "analogies" and d.get("kind") not in ("类比", "反转", "角色迁移", "跨域映射"):
                d.pop("kind", None)
            quote = _quote(d, user_text)
            requested_origin = d.get("origin", ORIGIN_AI)
            origin = requested_origin if quote and requested_origin in (ORIGIN_USER, ORIGIN_CO) else ORIGIN_AI
            payload = {k: _s(d[k]) for k in attrs if k in d and _s(d[k])}
            if existing:
                before = asdict(existing)
                locked = getattr(existing, "locked_fields", [])
                for k, value in payload.items():
                    if k in locked:
                        continue
                    if collection == "assumptions" and k == "status":
                        rank = {"identified": 0, "challenged": 1, "reversed": 2}
                        if rank.get(value, 0) < rank.get(existing.status, 0):
                            continue
                    setattr(existing, k, value)
                if origin in (ORIGIN_USER, ORIGIN_CO) and "origin" not in locked:
                    existing.origin = ORIGIN_CO if (existing.first_origin or existing.origin) == ORIGIN_AI else origin
                # 内容改变后必须重新查收；不会因重复抽取撤销确认。
                if any(before.get(k) != getattr(existing, k) for k in attrs):
                    existing.confirmed = False
                item = existing
            else:
                item = ITEM_TYPES[collection](**payload, origin=origin, first_origin=origin, turn=turn)
                if collection == "contributions":
                    item.stage = state.stage
                items.append(item)
                added[collection] += 1
            if quote:
                evidence = {"turn": turn, "source": "user_quote", "quote": quote}
                if evidence not in item.evidence:
                    item.evidence.append(evidence)
            item.updated_turn = turn
            item.first_origin = item.first_origin or item.origin
    if state.stage == 5 and isinstance(updates.get("validation"), dict):
        for key in state.validation.__dataclass_fields__:
            value = _s(updates["validation"].get(key))
            if value and "validation." + key not in state.research.get("locked_fields", []):
                setattr(state.validation, key, value)  # 接受更准确的短表述，不比较长度
    return added


def add_branch(state: CognitiveState, title: str, summary: str = "", origin: str = ORIGIN_USER,
               turn: int = 0, parent_id: Optional[str] = None) -> Optional[Branch]:
    title = _s(title)
    if len(title) < 2 or any(_similar(title, b.title) for b in state.branches):
        return None
    if parent_id and not any(b.id == parent_id for b in state.branches):
        parent_id = None
    branch = Branch(title=title, summary=_s(summary), origin=origin, first_origin=origin,
                    turn=turn, parent_id=parent_id)
    state.branches.append(branch)
    return branch
