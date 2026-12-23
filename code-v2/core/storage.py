"""原子保存会话，冲突检查和日志回放恢复。仅写入项目会话目录。"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from .schema import CognitiveState


class SessionConflict(RuntimeError):
    pass


class SessionStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, session_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", session_id):
            raise ValueError("会话编号无效")
        return self.directory / f"{session_id}.state.json"

    def save(self, state: CognitiveState, expected_revision: int, events: list) -> None:
        target = self.path(state.session_id)
        # 桌面本地部署采用短时文件锁；避免两个标签页覆盖同一份会话。
        import fcntl
        with target.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if target.exists():
                current = json.loads(target.read_text(encoding="utf-8"))
                if current["state"].get("revision", 0) != expected_revision:
                    raise SessionConflict("这个会话已在另一个窗口更新，请从历史会话重新载入。")
            fd, temp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=self.directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump({"format": "creative-coach-session", "state": state.to_dict(), "events": events},
                              stream, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, target)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)

    def load(self, session_id: str) -> tuple[CognitiveState, list]:
        payload = json.loads(self.path(session_id).read_text(encoding="utf-8"))
        state = CognitiveState.from_dict(payload["state"])
        if state.session_id != session_id:
            raise ValueError("会话编号与文件不匹配")
        return state, payload.get("events", [])

    def list_sessions(self) -> list[dict]:
        sessions = []
        for path in self.directory.glob("*.state.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))["state"]
                sessions.append({"id": data["session_id"], "problem": data.get("core_problem") or "新会话",
                                 "stage": data.get("stage", 1), "completed": bool(data.get("completed_at")),
                                 "created_at": data.get("created_at", ""), "turn": data.get("turn", 0)})
            except (ValueError, KeyError, OSError):
                continue
        return sorted(sessions, key=lambda x: x["created_at"], reverse=True)
