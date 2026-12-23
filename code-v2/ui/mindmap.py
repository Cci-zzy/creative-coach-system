"""思维可视化：把 cognitive_state 渲染成 Graphviz DOT。

对应《V2 设计方案》第四节（五）"思维可视化模块"。
用 st.graphviz_chart 渲染（前端 viz.js，无需本机装 graphviz 二进制，也不依赖 CDN）。

设计约束来自 backup2 第十二节的风险提示：
图太乱会让用户"从创造变成看图"，因此思维地图默认只展开最关键的节点，
其余内容留在右栏的折叠列表里。
"""
from __future__ import annotations

import re
from typing import List

from core.schema import CognitiveState, ORIGIN_USER, ORIGIN_CO, graph_diff

FONT = "Inter,PingFang SC,Microsoft YaHei,Helvetica,Arial,sans-serif"

# 与界面一致的柔和配色
C_PROBLEM = "#2459CF"
C_REFRAME = "#087A70"
C_ELEMENT = "#EDF4FF"
C_ASSUME = "#F6EEDB"
C_TENSION = "#F9E7EC"
C_ANALOGY = "#DBF3EE"
C_BRANCH = "#EEF2FA"
C_EDGE = "#617797"
C_GRAPH_LABEL = "#405979"
C_USER_BORDER = "#3369D4"
C_AI_BORDER = "#7D8EA8"


def _cjk_wrap(s: str, width: int) -> List[str]:
    """按显示宽度折行（中日韩字符按 2 宽，其余按 1 宽）。

    textwrap 依赖空格断行，对中文会整段不折、对中英混排又会把
    "AI" 这类词从中间劈开，因此这里自己实现：按宽度累计断行，
    断点落在 ASCII 词内部时回退到词首。
    """
    limit = max(2, width * 2)
    lines: List[str] = []
    cur, w = "", 0
    for ch in s:
        cw = 2 if ord(ch) > 0x2E80 else 1
        if w + cw > limit and cur:
            tail = re.search(r"[A-Za-z0-9]+$", cur)
            if tail and tail.start() > 0 and re.match(r"[A-Za-z0-9]", ch):
                lines.append(cur[:tail.start()])
                cur, w = cur[tail.start():], sum(1 for _ in cur[tail.start():])
            else:
                lines.append(cur)
                cur, w = "", 0
        cur += ch
        w += cw
    if cur:
        lines.append(cur)
    return lines or [""]


def _esc(s: str, width: int = 14, max_lines: int = 3) -> str:
    """转义并按显示宽度折行，避免长文本把图撑爆。"""
    s = str(s or "").replace('"', "'").replace("\\", "/").replace("\n", " ").replace("\r", " ")
    lines = _cjk_wrap(s, width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] += "…"
    return "\\n".join(lines)


def _border(origin: str) -> str:
    return C_USER_BORDER if origin == ORIGIN_USER else C_REFRAME if origin == ORIGIN_CO else C_AI_BORDER


def _pw(origin: str) -> str:
    return "2.2" if origin in (ORIGIN_USER, ORIGIN_CO) else "1.0"


def _header(rankdir: str = "LR") -> List[str]:
    return [
        "digraph G {",
        f'  graph [rankdir={rankdir}, bgcolor="transparent", fontname="{FONT}", '
        f'splines=spline, nodesep=0.32, ranksep=0.55, pad=0.2];',
        f'  node [shape=box, style="rounded,filled", fontname="{FONT}", fontsize=11, '
        f'color="{C_AI_BORDER}", fontcolor="#182C48", penwidth=1.0, margin="0.14,0.09"];',
        f'  edge [color="{C_EDGE}", fontcolor="{C_GRAPH_LABEL}", fontname="{FONT}", fontsize=9, arrowsize=0.7];',
    ]


# ---------------------------------------------------------------------------
def structure_map(state: CognitiveState, max_elements: int = 6,
                  max_assumptions: int = 3, max_tensions: int = 3,
                  max_analogies: int = 3) -> str:
    """实时思维地图：核心问题 → 元素/关系 → 假设 → 张力 → 新视角。

    展示条数受限，只保留最近的关键节点（backup2 的 5-7 节点原则）。
    """
    L = _header("LR")
    root = _esc(state.core_problem or state.original_problem or "（等待你的问题）", 16)
    L.append(f'  root [label="{root}", fillcolor="{C_PROBLEM}", fontcolor="white", '
             f'penwidth=0, fontsize=12];')

    # 关键元素（按种类分组着色边框，用户提出的加粗描边）
    els = state.elements[-max_elements:]
    for e in els:
        L.append(f'  {e.id} [label="{_esc(e.name)}\\n〈{e.kind}〉", fillcolor="{C_ELEMENT}", '
                 f'color="{_border(e.origin)}", penwidth={_pw(e.origin)}];')
        L.append(f'  root -> {e.id} [color="{C_EDGE}30"];')

    # 元素关系（只画两端都在图上的）
    shown = {e.name: e.id for e in els}
    for r in state.relations[-6:]:
        a = r.source_id if r.source_id in shown.values() else shown.get(r.source)
        b = r.target_id if r.target_id in shown.values() else shown.get(r.target)
        if a and b and a != b:
            style = "dashed" if r.kind == "冲突" else "solid"
            L.append(f'  {a} -> {b} [label="{r.kind}", style={style}, '
                     f'color="{C_PROBLEM if r.kind == "冲突" else C_EDGE}", constraint=false];')

    if state.assumptions:
        L.append(f'  asm_hub [label="隐含假设", fillcolor="{C_ASSUME}", penwidth=0, fontsize=10];')
        L.append('  root -> asm_hub [style=dotted];')
        for a in state.assumptions[-max_assumptions:]:
            mark = {"identified": "", "challenged": " ⚡", "reversed": " ↺"}.get(a.status, "")
            L.append(f'  {a.id} [label="{_esc(a.text)}{mark}", fillcolor="{C_ASSUME}", '
                     f'color="{_border(a.origin)}", penwidth={_pw(a.origin)}];')
            L.append(f'  asm_hub -> {a.id};')

    if state.tensions:
        L.append(f'  tsn_hub [label="问题张力", fillcolor="{C_TENSION}", penwidth=0, fontsize=10];')
        L.append('  root -> tsn_hub [style=dotted];')
        for t in state.tensions[-max_tensions:]:
            L.append(f'  {t.id} [label="{_esc(t.pole_a, 10)}\\n⇅\\n{_esc(t.pole_b, 10)}", '
                     f'fillcolor="{C_TENSION}", color="{_border(t.origin)}", penwidth={_pw(t.origin)}];')
            L.append(f'  tsn_hub -> {t.id};')

    if state.analogies:
        L.append(f'  ana_hub [label="新视角", fillcolor="{C_ANALOGY}", penwidth=0, fontsize=10];')
        L.append('  root -> ana_hub [style=dotted];')
        for a in state.analogies[-max_analogies:]:
            body = a.insight or a.mapping or a.source_domain
            L.append(f'  {a.id} [label="{a.kind}：{_esc(a.source_domain, 10, 1)}\\n{_esc(body, 14, 2)}", '
                     f'fillcolor="{C_ANALOGY}", color="{_border(a.origin)}", penwidth={_pw(a.origin)}];')
            L.append(f'  ana_hub -> {a.id};')

    if state.reframed_problem or state.solution_framework:
        txt = state.reframed_problem or state.solution_framework
        L.append(f'  reframe [label="重组后\\n{_esc(txt, 16)}", fillcolor="{C_REFRAME}", '
                 f'fontcolor="white", penwidth=0];')
        L.append('  root -> reframe [style=bold, label="结构重组"];')

    L.append("}")
    return "\n".join(L)


# ---------------------------------------------------------------------------
def branch_tree(state: CognitiveState) -> str:
    """想法分叉树 / 想法停车场：保存偏离主线但有价值的方向。"""
    L = _header("LR")
    root = _esc(state.core_problem or "主线", 14)
    L.append(f'  main [label="主线\\n{root}", fillcolor="{C_PROBLEM}", fontcolor="white", penwidth=0];')
    if not state.branches:
        L.append(f'  empty [label="暂无分支\\n（发散的想法会存到这里）", fillcolor="{C_BRANCH}", '
                 f'style="rounded,filled,dashed", fontsize=10];')
        L.append("  main -> empty [style=dotted];")
        L.append("}")
        return "\n".join(L)

    style_by_status = {
        "parked": ("rounded,filled,dashed", "已保存"),
        "exploring": ("rounded,filled,bold", "展开中"),
        "merged": ("rounded,filled", "已并入主线"),
        "dropped": ("rounded,filled,dotted", "已放弃"),
    }
    for b in state.branches:
        style, tag = style_by_status.get(b.status, ("rounded,filled", b.status))
        fill = C_ANALOGY if b.status == "merged" else C_BRANCH
        label = f"{_esc(b.title, 13)}\\n〔{tag}〕"
        L.append(f'  {b.id} [label="{label}", fillcolor="{fill}", style="{style}", '
                 f'color="{_border(b.origin)}", penwidth={_pw(b.origin)}];')
        L.append(f'  {b.parent_id or "main"} -> {b.id};')
    L.append("}")
    return "\n".join(L)


# ---------------------------------------------------------------------------
def before_after(state: CognitiveState) -> str:
    """原始图快照与当前图对照；节点与有向边变化均可见。"""
    baseline = state.baseline()
    before = baseline["graph"] if baseline else {"problem": "完成阶段1后保存原始结构", "elements": [], "relations": [], "assumptions": []}
    after = state.graph()
    changes = graph_diff(before, after) if baseline else []
    changed = {c["id"]: c["operation"] for c in changes}
    lines = _header("TB")
    for prefix, title, graph in (("old", "① 原始结构（已保存）", before), ("new", "② 当前结构", after)):
        lines.append(f'  subgraph cluster_{prefix} {{ label="{title}"; color="{C_AI_BORDER}"; fontcolor="{C_GRAPH_LABEL}";')
        lines.append(f'    {prefix}_root [label="{_esc(graph.get("problem"),22)}", fillcolor="{C_ELEMENT}"];')
        nodes = graph.get("elements", [])
        shown = {e["id"] for e in nodes}
        for e in nodes:
            op = changed.get(e["id"])
            color = "#3C7A5E" if prefix == "new" and op == "add" else "#B3483E" if prefix == "old" and op == "delete" else "#B98A2E" if op == "update" else C_AI_BORDER
            label = e["name"] + ("（待确认）" if not e.get("confirmed") else "")
            lines.append(f'    {prefix}_{e["id"]} [label="{_esc(label)}", fillcolor="{C_ELEMENT}", color="{color}", penwidth=2];')
            lines.append(f'    {prefix}_root -> {prefix}_{e["id"]} [style=dotted];')
        for r in graph.get("relations", []):
            src, dst = r.get("source_id"), r.get("target_id")
            if src not in shown or dst not in shown:
                continue
            color = "#B98A2E" if r["id"] in changed else C_EDGE
            if changed.get(r["id"]) == "add" and prefix == "new": color = "#3C7A5E"
            if changed.get(r["id"]) == "delete" and prefix == "old": color = "#B3483E"
            lines.append(f'    {prefix}_{src} -> {prefix}_{dst} [label="{_esc(r["kind"])}", color="{color}", penwidth=2];')
        for a in graph.get("assumptions", []):
            label = a["text"] + " · " + {"identified":"已识别", "challenged":"已检验", "reversed":"已反转"}.get(a["status"], a["status"])
            lines.append(f'    {prefix}_{a["id"]} [label="{_esc(label)}", fillcolor="{C_ASSUME}"];')
            lines.append(f'    {prefix}_root -> {prefix}_{a["id"]} [style=dashed];')
        lines.append("  }")
    lines.append('  old_root -> new_root [label="结构变化", style=bold];')
    lines.append("}")
    return "\n".join(lines)
