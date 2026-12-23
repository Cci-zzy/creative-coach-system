"""本轮任务包与回复格式契约。

对应《V2 设计方案》第六节第一点：部分模型要求最后一条消息为 user，
因此把「用户原话 + 当前阶段 + 结构化工作记忆 + 本轮回复要求」
整合进最后一条 user 消息，保证阶段 prompt 精准传入、不被历史稀释。

回复采用单次 JSON 输出，同时承载：
  (a) 回航式回复的四个部件（回应 / 分支 / 回航 / 推动问题）
  (b) 本轮的结构化工作记忆更新
一次调用同时拿到"说什么"和"记什么"，既省 token，也保证两者一致。
"""
from __future__ import annotations

# 回航式回复模块的输出契约（第四节（四））
REPLY_SCHEMA = """{
  "intent": "answering | diverging | requesting_solution | meta",
  "action": "reflect | clarify | challenge | analogy | synthesize | solution",
  "expected_reply": "open | choice",
  "respond": "第一步——简短回应用户当前的表达或问题。1-3 句，不要展开成方案。",
  "branch": null 或 {"title": "分支名称（如：UI 设计分支）", "summary": "这个方向的一句话描述"},
  "return_note": "第三步——回到当前阶段的温和提示（陈述句，**不要在这里提问**）。若用户本就在主线上，写空字符串。",
  "question": "第四步——一个推动用户继续思考的问题。**整条回复只能有这一个问号**，且必须是本轮新问题，不得重复上一轮问过的话。",
  "state_updates": {
    "core_problem": "仅当用户本轮明确了或改写了核心问题时填写，否则省略",
    "confusions": ["用户本轮表达的困惑"],
    "elements": [{"name": "元素名", "kind": "人|物|目标|限制|资源|情境", "note": "", "origin": "user|ai|co"}],
    "relations": [{"source": "元素A", "target": "元素B", "kind": "因果|冲突|依赖|约束", "note": ""}],
    "assumptions": [{"text": "用户默认但未必成立的前提", "status": "identified|challenged|reversed", "evidence": "", "origin": "user|ai|co"}],
    "tensions": [{"pole_a": "一端", "pole_b": "另一端", "note": ""}],
    "analogies": [{"kind": "类比|反转|角色迁移|跨域映射", "source_domain": "来源领域", "mapping": "映射关系", "insight": "带来的新理解", "origin": "user|ai|co"}],
    "contributions": [{"content": "本轮出现的重要想法/判断/结构转变", "origin": "user|ai|co"}],
    "reframed_problem": "阶段4：用户本轮表达了对问题的新理解（不必是正式定义），或确认/修改了你给出的候选表述时，用用户的话写成一句新问题定义",
    "solution_framework": "阶段4–5：用户本轮说出了方案的整体框架时，用用户的话概括",
    "change_reason": "阶段4：哪条假设或元素关系发生了变化、为什么，用用户的话写",
    "validation": {
      "answers_original": "阶段5：新结构如何回应最初的问题",
      "risks": "阶段5：风险点或失效条件",
      "transfer": "阶段5：能迁移到的类似场景",
      "success_example": "阶段5：一个可能成功的具体例子",
      "counterexample": "阶段5：一个可能失效的具体例子",
      "next_test": "阶段5：接下来打算怎样验证"
    }
  }
}"""

STATE_UPDATE_RULES = """# 状态更新规则（非常重要）
1. `state_updates` 里只写本轮新出现或发生变化的内容。更新已有条目必须带其 `id`，特别是同一假设的查收确认、同一类比的 mapping 补充；不要仅因来源领域重复而省略用户的新映射。
2. `origin` 必须如实标注：
   - "user"：用户自己说出来的
   - "ai"：由你的追问/类比触发，用户尚未查收确认
   - "co"：你提出方向、用户补充完成的
   标注错误会直接损害用户的作者感，宁可标 "ai" 也不要冒认用户的想法。
3. 不要替用户往状态里填他没说过的内容。你可以在 `question` 里问，但不能先记下来。
4. 假设、张力、类比要写成短句，能被用户一眼看懂，不要写成学术定义。
5. 标为 user/co 的条目必须提供 `user_quote`，逐字引用用户本轮原话；没有可核对引用时会按 AI 候选处理，不得伪造证据。`confirmed`、阶段确认和快照由用户操作维护，你不得填写。
6. 可以填写 `materials`: [{"content":"用户经验/偏好/价值判断/限制","kind":"经验","user_quote":"原话"}]。
7. 关系优先填写 `source_id` / `target_id`；需要变化的旧关系必须提供 `id`。禁止改动被用户锁定的字段，禁止恢复已删除条目。
8. 阶段4：用户只要表达了对问题的新理解，就把它写进 `reframed_problem`；用户回答“对／差不多／是这样”等确认你上一轮给出的候选表述时，把该候选（含用户的修改）写进 `reframed_problem`。同时可记录 `change_reason`，解释哪条假设或关系发生了变化及原因。
9. 阶段5：逐项对照 `validation` 的六个字段（answers_original、risks、transfer、success_example、counterexample、next_test），用户本轮回答涉及哪一项就填哪一项，用用户的话写；已填过的项只在用户修正时覆盖。
10. 阶段4–5 原则上不再新增 `assumptions` 和 `tensions`，除非用户明确提出了新的前提或矛盾；意思相近的条目必须带 `id` 更新，不要重复新增。
11. 只输出 JSON，不要输出任何解释、前言或代码块标记。"""


# 参与度下滑时的应对策略。这是对真实测试中"审问死亡螺旋"的直接修补：
# 用户回答越来越短，系统却继续问开放式问题，最后用户只会答"不知道"。
LOW_ENGAGEMENT_TACTIC = """# ⚠️ 用户参与度正在下降 —— 本轮必须换打法

用户最近几轮回答非常短。这说明**是你的提问方式没有奏效**，不是用户不配合。
再问一个开放式问题只会让情况更糟。本轮请改成：

1. **先替用户把话说完整。** 用一两句话，把你从前面对话里读到的东西整理成一个
   **具体的、可能被推翻的判断**，让用户有东西可反驳。
   例如："照你说的，卡点好像不是看不懂，而是看懂之后没能自己复现一遍。"
2. **把问答题换成选择题。** 给 2–3 个具体选项，或抛出一个你自己的具体猜测，
   让用户只需要回"是 / 不是 / 更像第二个"就能推进。
3. **禁止**再问"你觉得呢""还有吗""能展开说说吗""具体是什么"这类
   需要用户从零组织语言的问题。
4. 允许你多说几句。此刻用户需要的是被理解，不是被提问。"""


def build_turn_package(
    user_input: str,
    stage_contract: str,
    progress_hint: str,
    state_json: str,
    branch_titles: list[str],
    solution_allowed: bool,
    engagement: str = "normal",
) -> str:
    """构造最后一条 user 消息：本轮任务包。"""
    branches = "、".join(branch_titles) if branch_titles else "（暂无）"
    tactic = f"\n{LOW_ENGAGEMENT_TACTIC}\n" if engagement == "low" else ""
    solution_line = (
        "用户若请求方案化输出，本阶段允许协助整理，但要让用户先表态。"
        if solution_allowed
        else "用户若请求方案化输出，**不要给方案**：先承认需求 → 存为分支 → 回到本阶段任务。"
    )

    return f"""{stage_contract}

{progress_hint}
{tactic}
# 当前结构化工作记忆
```json
{state_json}
```

# 已保存的想法分支
{branches}

# 用户本轮输入
\"\"\"{user_input}\"\"\"

# 本轮你要做的事
1. 判断用户意图（intent）：
   - answering：在回答当前阶段的问题
   - diverging：提出了新方向、新话题（可能是有价值的创造性分叉）
   - requesting_solution：在索要成品方案/清单/完整设计
   - meta：在问系统本身怎么用、或在闲聊
2. 按「回应 → 分支 → 回航 → 提问」组织回复。若工作记忆中有“正在探索的分支”，则围绕该分支摘要与已有探索继续推进一个认知动作，不要一边承诺展开一边强制拉回主线。
   - `respond` **不能只是复述或附和**。它必须给用户一点新东西：
     一个更准确的说法、一个你读出来的模式、一个可被反驳的判断。
     用户每一轮都应该觉得"这句话我自己想不到"，否则这轮对话是白费的。
   - 用户在主线上或正在探索已选分支（answering）时，`branch` 为 null，`return_note` 为空字符串。
   - 用户发散或索要方案时，务必生成 branch，先保存再温和回航，不要粗暴打断。
     好的说法："这个分支很有价值，我先帮你保存到右侧。为了不丢主线，我们先回到当前问题。"
3. {solution_line}
   - `action` 必须反映实际输出。阶段1–3只允许 reflect、clarify、challenge、analogy；不输出成品步骤或最终方案。阶段4–5的 solution 还需要用户先确认自己的结构。
   - 选择题标注 expected_reply=choice，其他为 open。
4. 只提**一个**问题，指向上面"尚未完成的部分"。
   - 问号只能出现在 `question` 字段里；`respond` 和 `return_note` 都写成陈述句。
   - 如果用户还没回答你上一轮的问题，就换一个更小、更具体的问法，
     不要原样重复上一轮的句子——重复会让用户觉得你没在听。

{STATE_UPDATE_RULES}

# 输出格式（严格 JSON）
{REPLY_SCHEMA}"""


# ---------------------------------------------------------------------------
# 阶段成果卡片（第四节（六））
# ---------------------------------------------------------------------------
def build_card_prompt(stage_name: str, stage_id: int, fields: list[str], state_json: str) -> str:
    field_lines = "\n".join(f'  "{f}": "……"' for f in fields)
    return f"""请为刚刚完成的【阶段 {stage_id}：{stage_name}】生成一张阶段成果卡片。

# 当前结构化工作记忆
```json
{state_json}
```

# 要求
1. 内容必须来自上面的工作记忆，不要引入新东西。
2. 用"你"称呼用户，突出这是用户自己的产出：
   写"你把问题从 A 转向了 B"，不要写"我为你总结了"。
3. 每个字段 1-3 句，简洁可读。
4. 只输出 JSON：

{{
{field_lines}
}}"""


# ---------------------------------------------------------------------------
# 思维变化报告（第五节第七步）
# ---------------------------------------------------------------------------
REPORT_PROMPT = """请生成一份【思维变化报告】，帮助用户回看自己从原始问题表征到新结构的完整过程。

# 完整认知状态
```json
{state_json}
```

# 成果卡片
{cards_text}

# 要求
1. 全程用第二人称"你"，这份报告记录的是**用户自己**的思维变化，不是 AI 的工作汇报。
2. 包含以下部分，用 Markdown 小标题组织：
   - 你最初的问题表征
   - 过程中识别的隐含假设
   - 关键转折点（哪一步真正改变了你的理解，为什么）
   - 新结构的形成过程
   - 最终方案 / 新问题定义
   - 仍然开放的分支（还没展开的方向）
3. "关键转折点"是重点，要具体指出是哪个假设被推翻、哪个类比起了作用。
4. 不要夸奖，不要总结成功学，客观描述结构的变化。
5. 直接输出 Markdown，不要代码块包裹。"""
