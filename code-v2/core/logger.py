"""完整事件日志与明确区分操作次数、有效产物的指标。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict
import config
from .schema import _nid, _now

EV_SESSION_START = "session_start"
EV_USER_INPUT = "user_input"
EV_AI_REPLY = "ai_reply"
EV_STATE_UPDATE = "state_update"
EV_BRANCH_CREATED = "branch_created"
EV_BRANCH_STATUS = "branch_status"
EV_RETURN = "return_to_course"
EV_STAGE_SUGGEST = "stage_suggested"
EV_STAGE_ADVANCE = "stage_advanced"
EV_CARD = "card_generated"
EV_USER_EDIT = "user_edit"
EV_REPORT = "report_generated"
EV_ERROR = "error"
EV_LLM_CALL = "llm_call"
EV_COMPLETE = "session_completed"


class SessionLogger:
    def __init__(self, session_id: str, directory: Path | None = None):
        self.session_id = session_id
        self.dir = Path(directory or config.SESSION_DIR)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / f"{session_id}.jsonl"
        self.events = []
        self.last_error = ""
        self._pending = []

    def defer(self, event: str, **payload: Any) -> Dict[str, Any]:
        rec = {"ts": _now(), "session_id": self.session_id, "event": event,
               "event_id": _nid("ev"), **payload}
        self.events.append(rec)
        self._pending.append(rec)
        return rec

    def log(self, event: str, **payload: Any) -> Dict[str, Any]:
        rec = self.defer(event, **payload)
        self.flush()
        return rec

    def flush(self) -> None:
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                while self._pending:
                    stream.write(json.dumps(self._pending[0], ensure_ascii=False) + "\n")
                    stream.flush()
                    self._pending.pop(0)
            self.last_error = ""
        except OSError as exc:
            self.last_error = f"交互日志尚未写入磁盘：{exc}"

    def latest_state(self) -> dict:
        return next((e["state_after"] for e in reversed(self.events) if "state_after" in e), {})

    def metrics(self) -> Dict[str, Any]:
        counts = Counter(e["event"] for e in self.events)
        advances = [e for e in self.events if e["event"] == EV_STAGE_ADVANCE and e.get("direction") != "back"]
        stages = [e.get("to", 1) for e in advances]
        calls = [e for e in self.events if e["event"] == EV_LLM_CALL]
        tokens = sum(e.get("total_tokens", 0) or 0 for e in (calls or [e for e in self.events if e["event"] == EV_AI_REPLY]))
        state = self.latest_state()
        duration = 0.0
        if len(self.events) > 1:
            try:
                duration = round((datetime.fromisoformat(self.events[-1]["ts"]) - datetime.fromisoformat(self.events[0]["ts"])).total_seconds() / 60, 1)
            except ValueError:
                pass
        return {"会话时长(分钟)": duration, "对话轮数": counts[EV_USER_INPUT],
                "分支数量": len(state["branches"]) if "branches" in state else counts[EV_BRANCH_CREATED],
                "回航次数": counts[EV_RETURN], "阶段推进次数": len(advances),
                "阶段回退次数": sum(e.get("direction") == "back" for e in self.events if e["event"] == EV_STAGE_ADVANCE),
                "达到的最高阶段": max(stages, default=1),
                "成果卡片数量": len(state["cards"]) if "cards" in state else len({e.get("stage") for e in self.events if e["event"] == EV_CARD}),
                "生成时已达标卡片数": sum(c.get("status") == "confirmed" for c in state["cards"]) if "cards" in state else "未记录",
                "草稿卡片数": sum(c.get("status") == "draft" for c in state["cards"]) if "cards" in state else "未记录",
                "卡片生成次数": counts[EV_CARD], "用户主动修改次数": counts[EV_USER_EDIT],
                "完成状态": "已完成" if state.get("completed_at") else "进行中",
                "意图分布": dict(Counter(e.get("intent") for e in self.events if e["event"] == EV_AI_REPLY)),
                "累计 token": tokens}

    @classmethod
    def load(cls, path: Path) -> "SessionLogger":
        path = Path(path)
        logger = cls(path.stem, path.parent)
        if not path.exists():
            return logger
        seen = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
                ident = event.get("event_id")
                if ident and ident in seen:
                    continue
                if ident:
                    seen.add(ident)
                logger.events.append(event)
            except ValueError:
                logger.last_error = "日志含未完成的一行，已保留其余有效事件。"
        return logger
