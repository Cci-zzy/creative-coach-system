"""阶段任务设定：把 StageSpec 渲染成注入模型的阶段契约。

每个阶段的"允许行为/禁止行为"来自 core/stages.py，代码与 prompt 单一来源，
避免两处描述漂移。
"""
from __future__ import annotations

from core.stages import StageSpec, allows_solution_output


def render_stage_contract(spec: StageSpec) -> str:
    allowed = "\n".join(f"- {x}" for x in spec.allowed)
    forbidden = "\n".join(f"- {x}" for x in spec.forbidden)
    tactics = "、".join(spec.tactics)
    criteria = "\n".join(f"- {c.label}" for c in spec.criteria)

    solution_rule = (
        "本阶段**允许**协助用户整理、比较和验证方案，但结论仍需由用户确认。"
        if allows_solution_output(spec.id)
        else "本阶段**禁止**输出完整成型方案。用户若索要，先保存为想法分支，再回到本阶段任务。"
    )

    return f"""# 当前阶段：阶段 {spec.id}「{spec.name}」

## 阶段目标
{spec.goal}

## 本阶段的核心认知动作
{spec.focus}（可用策略：{tactics}）

## 允许行为
{allowed}

## 禁止行为
{forbidden}

## 方案输出规则
{solution_rule}

## 本阶段完成条件（由系统判定，你只需把内容填进状态更新）
{criteria}"""


def render_progress_hint(spec: StageSpec, unmet_hints: list[str]) -> str:
    """把尚未满足的完成条件转成给模型的推进方向提示。"""
    if not unmet_hints:
        return "本阶段完成条件已全部满足。你可以做一次简短小结，并询问用户是否进入下一阶段。"
    items = "\n".join(f"- {h}" for h in unmet_hints)
    if spec.id >= 4:
        # 阶段4–5是收敛阶段。真实模型测试中，教练在这两个阶段持续追问执行细节，
        # 从不请用户给出新定义或验证结果，导致阶段永远无法达标。这里改为硬性要求。
        return f"""# 本阶段尚未完成的部分（阶段 {spec.id} 是**收敛阶段**）
{items}

# 本轮硬性要求
- 本轮的 `question` 必须**直接推进上面第一项**，不得继续追问执行细节或展开新话题。
- 先给再问：如果用户在前面的对话里其实已经表达过相关内容，请在 `respond` 里用**用户自己的原话**
  整理出一句候选表述（例如“照你前面说的，问题好像从 A 变成了 B”），再在 `question` 里请用户确认或修改它。
- 用户本轮的回答只要涉及上面任何一项，就必须按状态更新规则写入对应字段，不要等用户给出“正式定义”。"""
    return f"""# 本阶段尚未完成的部分（请优先推进其中**一项**）
{items}"""
