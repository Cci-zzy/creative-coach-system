"""研究导出：区分模型候选、用户确认、有效产物和主观反馈。默认排除 Mock。"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import config
from core.logger import SessionLogger, EV_AI_REPLY, EV_STAGE_ADVANCE, EV_USER_INPUT
from core.schema import CognitiveState

MANUAL_COLS = ["新颖性", "可行性", "完整性", "价值性", "备注"]


def summarize(logger: SessionLogger) -> dict:
    metrics = logger.metrics()
    events = logger.events
    raw = logger.latest_state()
    state = CognitiveState.from_dict(raw) if raw else None
    metadata = next((e for e in events if e["event"] == "session_start"), {})
    metadata = {**metadata, **(state.research if state else {})}
    feedback = state.feedback if state else {}
    turns = metrics["对话轮数"]
    advances = [e for e in events if e["event"] == EV_STAGE_ADVANCE and e.get("direction") != "back"]
    row = {
        "会话ID": logger.session_id,
        "参与者编号": metadata.get("participant_id", ""), "任务编号": metadata.get("task_id", ""),
        "实验条件": metadata.get("condition", "未记录"), "模型": metadata.get("model", "未记录"),
        "程序版本": metadata.get("app_version", "旧版"), "提示词版本": metadata.get("prompt_version", "未记录"),
        "Mock": bool(metadata.get("mock") or any(e.get("mocked") for e in events)),
        "完成状态": metrics["完成状态"], "完成时间": state.completed_at if state else "",
        "时长(分钟)": metrics["会话时长(分钟)"], "对话轮数": turns,
        "用户平均输入字数": round(sum(e.get("chars", 0) for e in events if e["event"] == EV_USER_INPUT) / max(turns, 1), 1),
        "达到最高阶段": metrics["达到的最高阶段"], "阶段推进次数": metrics["阶段推进次数"],
        "阶段回退次数": metrics["阶段回退次数"], "其中强制推进": sum(bool(e.get("forced")) for e in advances),
        "假设当前数量": len(state.assumptions) if state else "未记录",
        "用户确认假设数": sum(a.confirmed for a in state.assumptions) if state else "未记录",
        "类比当前数量": len(state.analogies) if state else "未记录",
        "用户确认映射数": sum(a.confirmed and bool(a.mapping.strip()) and a.origin in ("user", "co") for a in state.analogies) if state else "未记录",
        "已确认结构重组记录": state.stage_confirmed(4) if state else "未记录",
        "用户直接贡献占比": round(state.user_contribution_ratio(), 3) if state else "未记录",
        "分支数量": metrics["分支数量"], "回航次数": metrics["回航次数"],
        "成果卡片数": metrics["成果卡片数量"], "卡片生成次数": metrics["卡片生成次数"],
        "生成时已达标卡片数": metrics["生成时已达标卡片数"], "草稿卡片数": metrics["草稿卡片数"],
        "用户主动修改次数": metrics["用户主动修改次数"], "累计token": metrics["累计 token"],
        "作者感自评": feedback.get("ownership", ""), "掌控感自评": feedback.get("control", ""),
        "创造性自我效能自评": feedback.get("self_efficacy", ""), "用户解释思维变化": feedback.get("explanation", ""),
    }
    for sid in range(1, 5):
        matches = [e for e in advances if e.get("from") == sid]
        row[f"阶段{sid}达标离开"] = any(not e.get("forced") and e.get("criteria_met") and all(e["criteria_met"].values()) for e in matches)
    row["阶段5完成"] = bool(state and state.completed_at)
    return row


def trace(logger: SessionLogger) -> None:
    for event in logger.events:
        print(f"{event['ts']} [{event['event']}] 第{event.get('turn', '-')}轮")
        if event.get("text"):
            print(event["text"])
        for change in event.get("changes", []):
            if change["field"] != "messages":
                print(f"  {change['field']}: {change['before']} → {change['after']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=str(config.SESSION_DIR))
    parser.add_argument("--csv")
    parser.add_argument("--session")
    parser.add_argument("--include-mock", action="store_true", help="包含离线演示，默认排除")
    args = parser.parse_args()
    loggers = []
    store_dir = Path(args.dir)
    # 快照含完整事件副本，优先使用，兼容旧版只有 JSONL 的会话。
    from core.storage import SessionStore
    store = SessionStore(store_dir)
    seen = set()
    for item in store.list_sessions():
        _, events = store.load(item["id"])
        logger = SessionLogger(item["id"], store_dir)
        logger.events = events
        loggers.append(logger)
        seen.add(item["id"])
    loggers += [SessionLogger.load(p) for p in sorted(store_dir.glob("*.jsonl")) if p.stem not in seen]
    if args.session:
        found = [lg for lg in loggers if args.session == lg.session_id]
        if not found:
            print("没有找到该会话，请使用完整会话编号。")
        else:
            trace(found[0])
        return
    rows = [summarize(lg) for lg in loggers]
    excluded = sum(r["Mock"] and r["对话轮数"] > 0 for r in rows)
    rows = [r for r in rows if r["对话轮数"] > 0 and (args.include_mock or not r["Mock"])]
    print(f"有效会话 {len(rows)} 个；" + ("包含离线示例。" if args.include_mock else f"已排除 {excluded} 个离线示例。"))
    for row in rows:
        print(f"{row['会话ID']} · {row['完成状态']} · {row['对话轮数']}轮 · 已确认映射{row['用户确认映射数']}条")
    if args.csv and rows:
        with Path(args.csv).open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]) + MANUAL_COLS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"已导出 {args.csv}")


if __name__ == "__main__":
    main()
