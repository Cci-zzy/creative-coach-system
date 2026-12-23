"""五阶段结构重组状态机的阶段定义。

对应《V2 系统设计方案》第四节（二）"阶段状态机模块"。

V1 的问题：阶段推进完全依赖模型根据最近几轮对话自由判断，容易误判、推进过快。
V2 的做法：每个阶段配一组**可从 cognitive_state 确定性求值**的完成条件，
模型只负责往状态里填内容，是否达成由代码判定 —— 这让阶段推进可控且可解释。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List

from .schema import CognitiveState, graph_diff

# 阶段编号常量
S1_PERCEIVE = 1   # 感知组织
S2_FIXATION = 2   # 僵化识别
S3_INSIGHT = 3    # 顿悟触发
S4_RESTRUCT = 4   # 结构重组
S5_VALIDATE = 5   # 整合验证


@dataclass
class Criterion:
    """单条阶段完成条件。check 直接读 cognitive_state，不问模型。"""
    key: str
    label: str
    check: Callable[[CognitiveState], bool]
    hint: str = ""          # 未达成时给用户/模型的下一步提示

    def met(self, state: CognitiveState) -> bool:
        try:
            return bool(self.check(state))
        except Exception:
            return False


# 阶段参与度门槛：用户至少要在本阶段展开说这么多，阶段才可能完成。
# 这是对"一句话就让整个阶段达标"的直接修补 —— 抽取器能从任何一句话里
# 编出好几个元素，所以光数条目数等于在测模型的话痨程度。
# 轮数是主要门槛，字数只做兜底（防"嗯""好"刷轮数），刻意不设太高：
# 简短但有洞察的回答不该被惩罚。真人测试后主要调这两张表。
# 阶段4、5改用结构证据、具体例子和显式确认，不设未被执行的轮数常量。
MIN_TURNS = {S1_PERCEIVE: 3, S2_FIXATION: 3, S3_INSIGHT: 2}
MIN_CHARS = {S1_PERCEIVE: 40, S2_FIXATION: 30, S3_INSIGHT: 25}


def _engagement_criterion(stage_id: int, hint: str) -> "Criterion":
    turns, chars = MIN_TURNS[stage_id], MIN_CHARS[stage_id]

    def check(s: CognitiveState) -> bool:
        return s.stage_turns(stage_id) >= turns and s.stage_chars(stage_id) >= chars

    return Criterion("engagement", f"你已就本阶段展开表达（≥{turns} 轮）", check, hint)


@dataclass
class StageSpec:
    """一个阶段的完整规格：目标、允许行为、禁止行为、完成条件。

    allowed / forbidden 会被原样注入 prompt，是抑制"AI 直接替用户思考"的主要手段。
    """
    id: int
    name: str
    goal: str
    focus: str                          # 本阶段主要认知动作
    allowed: List[str]
    forbidden: List[str]
    criteria: List[Criterion] = field(default_factory=list)
    card_fields: List[str] = field(default_factory=list)
    tactics: List[str] = field(default_factory=list)   # 可用的提问策略

    def progress(self, state: CognitiveState) -> Dict[str, bool]:
        return {c.key: c.met(state) for c in self.criteria}

    def is_complete(self, state: CognitiveState) -> bool:
        return all(c.met(state) for c in self.criteria)

    def unmet(self, state: CognitiveState) -> List[Criterion]:
        return [c for c in self.criteria if not c.met(state)]


# --------------------------------------------------------------------------
# 阶段 1：感知组织 —— 显化问题元素与关系
# --------------------------------------------------------------------------
STAGE_1 = StageSpec(
    id=S1_PERCEIVE,
    name="感知组织",
    goal="帮助用户显化问题元素与关系，把脑中模糊的问题外化成可看见的结构。",
    focus="问题表征显化 + 材料激活",
    allowed=[
        "复述并澄清用户的问题表述",
        "追问问题中涉及的人、目标、限制、资源、情境",
        "追问元素之间的因果、冲突、依赖关系",
        "追问用户已有的经验、知识、偏好与当前困惑（材料激活）",
    ],
    forbidden=[
        "禁止直接给出完整解决方案或方案清单",
        "禁止替用户判断问题该怎么定义",
        "禁止一次抛出多个并列问题（每轮只推进一个认知动作）",
    ],
    criteria=[
        Criterion("core_problem", "已明确核心问题",
                  lambda s: len(s.core_problem.strip()) >= 8,
                  "先用一句话把你真正想解决的问题说清楚。"),
        Criterion("elements", "已识别 ≥3 个关键元素（其中 ≥2 个已由你查收）",
                  lambda s: len(s.elements) >= 3 and s.owned_by_user(s.elements) >= 2,
                  "再想想这个问题里还牵涉到哪些人、目标、限制或资源。"),
        Criterion("relations", "已识别 ≥1 组元素关系",
                  lambda s: any(r.confirmed for r in s.relations),
                  "这些元素之间是什么关系？谁制约谁，谁和谁冲突？"),
        Criterion("confusion", "已说明当前困惑",
                  lambda s: len(s.confusions) >= 1,
                  "目前最让你卡住的是哪一点？"),
        _engagement_criterion(S1_PERCEIVE, "再多说一点具体情况，现在的信息还太少。"),
    ],
    card_fields=["核心问题", "关键元素", "元素关系", "当前困惑"],
    tactics=["复述确认", "元素追问", "关系追问", "经验调取"],
)

# --------------------------------------------------------------------------
# 阶段 2：僵化识别 —— 发现隐含假设与固定框架
# --------------------------------------------------------------------------
STAGE_2 = StageSpec(
    id=S2_FIXATION,
    name="僵化识别",
    goal="帮助用户发现自己默认了什么、哪里理解得过于固定、哪些限制是人为设定的。",
    focus="隐含假设暴露 + 问题张力识别",
    allowed=[
        "指出用户表述中未言明的前提",
        "用反例或边界情形检验用户的默认判断",
        "把用户问题中的矛盾提炼成一组张力（A vs B）",
        "追问某个限制是客观存在还是用户自己加上的",
    ],
    forbidden=[
        "禁止直接生成完整解决方案（即使用户明确索要，也先转为分支保存）",
        "禁止替用户宣布'你的假设是错的'，只提出检验，由用户判断",
        "禁止急于消除张力 —— 张力是结构重组的入口，要保留并转化",
    ],
    criteria=[
        Criterion("assumption", "已识别 ≥1 条限制性假设",
                  lambda s: len(s.assumptions) >= 1,
                  "在这个问题上，你默认了什么可能并不一定成立的前提？"),
        # 僵化识别的关键是**用户自己**认出前提。AI 单方面指出不算数：
        # 那只是 AI 在讲道理，用户的认知结构没有动。
        Criterion("owned", "其中至少一条已由你查收",
                  lambda s: s.owned_by_user(s.assumptions) >= 1,
                  "上面这些前提里，哪一条确实是你原本默认成立的？"),
        Criterion("challenged", "已有假设被检验或反转",
                  lambda s: any(a.confirmed and a.status in ("challenged", "reversed") for a in s.assumptions),
                  "挑一条假设，试着问：如果它不成立会怎样？"),
        _engagement_criterion(S2_FIXATION, "针对这个前提再多说说你的判断。"),
    ],
    card_fields=["隐含假设", "固定框架", "可能的认知限制"],
    tactics=["假设暴露", "反例检验", "限制溯源", "张力提炼"],
)

# --------------------------------------------------------------------------
# 阶段 3：顿悟触发 —— 打破旧结构
# --------------------------------------------------------------------------
STAGE_3 = StageSpec(
    id=S3_INSIGHT,
    name="顿悟触发",
    goal="通过类比、反常问题、视角迁移和跨域映射打破旧结构，产生新的理解角度。",
    focus="视角迁移 + 结构映射",
    allowed=[
        "提供跨域类比并追问映射关系（如'如果这是健身教练，它会做什么？'）",
        "反转用户的默认假设并追问后果",
        "做角色迁移（换成另一类使用者/另一个学科会怎么看）",
        "提出反常问题制造适度的认知不适",
    ],
    forbidden=[
        "禁止直接给出完整解决方案",
        "禁止把类比替用户解释完 —— 只给类比来源，映射由用户完成",
        "禁止一次给超过两个类比（过载会让用户从思考变成挑选）",
    ],
    criteria=[
        Criterion("analogy", "已产生 ≥1 个新视角/类比/反转",
                  lambda s: len(s.analogies) >= 1,
                  "换一个领域看这个问题：它像什么？"),
        # 类比由 AI 提出没关系，但**映射必须由用户完成**，
        # 否则只是 AI 讲了个比喻，用户并没有发生视角迁移。
        Criterion("user_mapping", "你已就新视角做出自己的映射或判断",
                  lambda s: any(a.confirmed and a.origin in ("user", "co") and len(a.mapping.strip()) >= 4 for a in s.analogies),
                  "这个类比里，哪一部分真的对应上了你的问题？"),
        _engagement_criterion(S3_INSIGHT, "顺着这个角度再往下说一点。"),
    ],
    card_fields=["类比来源", "新视角", "反转问题", "顿悟线索"],
    tactics=["跨域类比", "假设反转", "角色迁移", "反常提问"],
)

# --------------------------------------------------------------------------
# 阶段 4：结构重组 —— 形成新的结构表征
# --------------------------------------------------------------------------
STAGE_4 = StageSpec(
    id=S4_RESTRUCT,
    name="结构重组",
    goal="引导用户重新组织问题元素之间的关系，形成新的问题定义或方案框架。",
    focus="再整合 + 收敛",
    allowed=[
        "引导用户比较不同分支的价值、风险与可行性",
        "帮助用户把分散想法归类、排序、组织成框架",
        "协助用户把新理解写成一句新的问题定义",
        "在用户已给出结构后，帮忙补齐表述（辅助整理，不代替判断）",
    ],
    forbidden=[
        "禁止替用户宣布最终结论 —— 新定义必须由用户说出或确认",
        "禁止在用户尚未表态时就给出成型方案",
    ],
    criteria=[
        Criterion("reframed", "已形成新的问题定义或方案框架",
                  lambda s: len(s.reframed_problem.strip()) >= 8
                            or len(s.solution_framework.strip()) >= 8,
                  "用一句话重新定义这个问题 —— 和你最初的说法比，变了什么？"),
        Criterion("shift", "已记录元素、关系或假设的变化，并解释原因",
                  lambda s: _is_shifted(s),
                  "在工作记忆里调整元素关系或假设，并写下改变了什么、为什么。"),
        Criterion("confirmed", "你已确认新的结构和变化解释",
                  lambda s: s.stage_confirmed(4), "请检查右侧结构重组记录，再确认本阶段。"),
    ],
    card_fields=["新问题定义", "新结构图", "新方案框架"],
    tactics=["分支比较", "归类排序", "结构重述", "优先级收敛"],
)

# --------------------------------------------------------------------------
# 阶段 5：整合验证 —— 检验新结构
# --------------------------------------------------------------------------
STAGE_5 = StageSpec(
    id=S5_VALIDATE,
    name="整合验证",
    goal="检查新结构是否解释了原问题、是否具备可行性、能否迁移到类似情境。",
    focus="反馈回路",
    allowed=[
        "引导用户说明新结构如何回应最初的问题",
        "追问新结构的风险点与失效条件",
        "追问新结构能否迁移到相邻场景",
        "在用户完成验证后，协助整理最终成果与思维变化报告",
    ],
    forbidden=[
        "禁止用鼓励代替检验（'你说得很棒'不构成验证）",
        "禁止跳过风险点直接总结",
    ],
    criteria=[
        Criterion("answers", "已说明新结构如何回应原问题",
                  lambda s: len(s.validation.answers_original.strip()) >= 8,
                  "回到你最初的问题：新结构真的回答了它吗？"),
        Criterion("risks", "已识别风险点",
                  lambda s: len(s.validation.risks.strip()) >= 4,
                  "这个新结构最可能在哪里失效？"),
        Criterion("transfer", "已说明迁移场景",
                  lambda s: len(s.validation.transfer.strip()) >= 4,
                  "换一个类似的情境，这套结构还成立吗？"),
        Criterion("examples", "已说明成功例、失效例和后续验证动作",
                  lambda s: all(len(x.strip()) >= 4 for x in (s.validation.success_example, s.validation.counterexample, s.validation.next_test)),
                  "分别补充一个成功例、失效例，以及接下来如何验证。"),
        Criterion("confirmed", "你已确认验证结果及最终结构",
                  lambda s: s.stage_confirmed(5) and s.stage_confirmed(4),
                  "请确认验证结果；如果新结构已改变，请先返回阶段4重新确认。"),
    ],
    card_fields=["验证结果", "风险点", "迁移场景", "最终总结"],
    tactics=["回指原问题", "风险追问", "迁移检验", "复盘整理"],
)

STAGES: Dict[int, StageSpec] = {
    s.id: s for s in (STAGE_1, STAGE_2, STAGE_3, STAGE_4, STAGE_5)
}
STAGE_ORDER = [S1_PERCEIVE, S2_FIXATION, S3_INSIGHT, S4_RESTRUCT, S5_VALIDATE]


def _is_shifted(s: CognitiveState) -> bool:
    """只检查可追溯的结构变化与用户解释，不宣称自动测得认知突破。"""
    baseline = s.baseline()
    if not baseline or not baseline.get("confirmed") or len(s.change_reason.strip()) < 8:
        return False
    changes = graph_diff(baseline["graph"], s.graph())
    return any((c["after"] or c["before"]).get("confirmed", False) for c in changes)


def get_stage(stage_id: int) -> StageSpec:
    return STAGES[max(1, min(5, int(stage_id)))]


def allows_solution_output(stage_id: int) -> bool:
    """阶段 1–3 不允许方案化输出，阶段 4–5 允许辅助整理与验证。

    阶段标志用于回复策略与校验；语义违规检测仍需真实模型评估。
    """
    return stage_id >= S4_RESTRUCT
