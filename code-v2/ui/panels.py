"""阶段确认、思维工作台与成果收尾界面。所有写操作经过引擎留痕。"""
from __future__ import annotations

from html import escape
import streamlit as st
import config
from core.schema import (ORIGIN_LABELS, ELEMENT_KINDS, RELATION_KINDS, ITEM_TYPES,
                         fingerprint, graph_diff)
from core.stages import STAGE_ORDER, get_stage
from ui.mindmap import C_USER_BORDER, C_AI_BORDER, C_REFRAME, structure_map, branch_tree, before_after

LABELS = {"elements": "关键元素", "relations": "元素关系", "assumptions": "隐含假设",
          "tensions": "问题张力", "analogies": "类比与新视角", "materials": "个人材料",
          "contributions": "用户贡献", "core_problem": "核心问题", "reframed_problem": "新问题定义",
          "validation": "验证结果", "change_reason": "变化解释"}
VALIDATION_LABELS = {"answers_original": "怎样回应原问题", "risks": "风险与失效条件", "transfer": "迁移场景",
                     "success_example": "一个成功的具体例子", "counterexample": "一个失效的具体例子", "next_test": "下一步怎样验证"}


def _title(item):
    for key in ("name", "text", "content", "title"):
        if hasattr(item, key):
            return getattr(item, key)
    if hasattr(item, "source"):
        return f"{item.source} → {item.kind} → {item.target}"
    if hasattr(item, "pole_a"):
        return item.label
    return f"{item.source_domain}：{item.mapping or '待补充映射'}"


def _rerun(engine):
    if engine.save_error:
        st.error("本次内容尚未保存：" + engine.save_error)
    else:
        st.rerun()


def render_stage_panel(engine, progress):
    state = engine.state
    spec = get_stage(state.stage)
    journey = []
    for number, stage in enumerate(STAGE_ORDER, start=1):
        current = ' aria-current="step"' if stage == state.stage else ""
        journey.append(f'<li{current}><span>{number:02d}</span>{escape(get_stage(stage).name)}</li>')
    st.html(f"""
    <div class="workbench-panel-title">
        <h2>思考路径</h2>
        <ol class="stage-journey">{"".join(journey)}</ol>
    </div>
    """)
    checks = []
    for key, met in progress.met.items():
        icon = "✓" if met else "○"
        status = "已满足" if met else "待完成"
        checks.append(f'<li class="{"is-met" if met else ""}"><span class="criterion-icon" aria-hidden="true">{icon}</span>'
                      f'<span><span class="workbench-sr-only">{status}，</span>{escape(progress.labels[key])}</span></li>')
    with st.expander(f"本阶段条件 {sum(progress.met.values())}/{len(progress.met)}"):
        st.caption(spec.goal)
        st.progress(progress.ratio)
        st.html('<ul class="stage-checklist">' + "".join(checks) + "</ul>")
    if progress.hints:
        st.info(progress.hints[0])
    elif state.stage < 5:
        st.success("本阶段条件已满足，可以进入下一阶段。")
    groups = {1: ("elements", "relations"), 2: ("assumptions", "tensions"), 3: ("analogies",)}.get(state.stage, ())
    if groups:
        with st.expander("核对并查收本阶段记录"):
            for group in groups:
                st.markdown(f"**{LABELS[group]}**")
                for item in getattr(state, group):
                    st.write(("✓ " if item.confirmed else "待确认 · ") + _title(item))
                    if group == "assumptions":
                        st.caption({"identified": "已识别", "challenged": "已检验", "reversed": "已反转"}.get(item.status, item.status))
            st.caption("查收表示你确认这些记录准确表达了你的判断。若有出入，可先到工作记忆修改或删除。")
            if st.button("查收以上记录", key="confirm_stage_items", disabled=not any(getattr(state, g) for g in groups)):
                engine.confirm_stage_items()
                _rerun(engine)
    else:
        with st.expander("核对本阶段成果", expanded=not state.stage_confirmed(state.stage)):
            st.write("新问题定义：" + (state.reframed_problem or "尚未填写"))
            st.write("变化解释：" + (state.change_reason or "尚未填写"))
            if state.stage == 5:
                for key, label in VALIDATION_LABELS.items():
                    st.write(f"{label}：{getattr(state.validation, key) or '尚未填写'}")
            st.caption("在右侧工作记忆补充或修订，核对后再确认。")
            if st.button("确认本阶段成果", key="confirm_stage"):
                if engine.confirm_stage():
                    _rerun(engine)
                else:
                    st.info("请先完成结构变化记录与解释；阶段5还需填写验证各项，并保持阶段4确认有效。")
    c1, c2 = st.columns(2)
    if c1.button("← 上一阶段", disabled=state.stage <= 1, width="stretch"):
        engine.back_stage()
        _rerun(engine)
    if state.stage < 5:
        if c2.button("下一阶段 →", type="primary", disabled=not progress.can_advance, width="stretch"):
            engine.advance_stage()
            _rerun(engine)
    elif c2.button("完成 ✓", type="primary", disabled=not progress.can_advance or bool(state.completed_at), width="stretch"):
        if engine.complete_session():
            _rerun(engine)
        else:
            st.error(engine.save_error or "请先核对并确认最终结构和验证结果。")
    if not progress.can_advance and state.stage < 5:
        with st.expander("条件未满足，仍要推进？"):
            st.caption("跳过会记入日志；缺少原始结构时，后续需返回本阶段补全。")
            if st.button("强制进入下一阶段"):
                engine.advance_stage(force=True)
                _rerun(engine)
    if state.completed_at:
        st.success("本次思考已完成，成果与报告已保存。")


def render_thought_panel(engine):
    state = engine.state
    st.html("""
    <div class="workbench-panel-title">
        <h2>思维地图与记录</h2>
    </div>
    """)
    tabs = st.tabs(["思维地图", "分叉树", "工作记忆", "成果卡片", "思维变化"], key="thought_tabs")
    with tabs[0], st.container(height=config.PANEL_HEIGHT, border=False, key="thought_map", gap="small"):
        recent = [LABELS[x["field"]] for x in state.last_turn_changes if x["field"] in LABELS]
        if recent:
            st.caption("最近更新：" + "、".join(recent))
        pending = sum(not x.confirmed for group in ITEM_TYPES if group != "branches" for x in getattr(state, group))
        if pending:
            st.info(f"有 {pending} 条内容待查收，可在工作记忆中核对或修改。")
        if state.core_problem or state.original_problem or any(
            (state.elements, state.assumptions, state.tensions, state.analogies,
             state.reframed_problem, state.solution_framework)
        ):
            st.graphviz_chart(structure_map(state), width="stretch")
        else:
            st.html("""
            <div class="orbit-empty">
                <div class="orbit-art" aria-hidden="true">
                    <span class="orbit-grain"></span>
                    <span class="orbit-plane orbit-far">
                        <span class="orbit-track"><i></i></span>
                    </span>
                    <span class="orbit-plane orbit-near">
                        <span class="orbit-track"><i></i></span>
                    </span>
                    <span class="orbit-plane orbit-crossing"></span>
                    <span class="orbit-seed"></span>
                    <span class="orbit-caption orbit-question">问题</span>
                    <span class="orbit-caption orbit-elements">元素</span>
                    <span class="orbit-caption orbit-relations">关系</span>
                </div>
                <p>对话开始后，你的问题和线索将在这里连成地图。</p>
            </div>
            """)
        st.html(f"""
        <ul class="map-legend" aria-label="记录来源">
            <li><i style="--legend-color:{C_USER_BORDER}" aria-hidden="true"></i>用户提出</li>
            <li><i style="--legend-color:{C_REFRAME}" aria-hidden="true"></i>共同整合</li>
            <li><i style="--legend-color:{C_AI_BORDER}" aria-hidden="true"></i>AI 提议</li>
        </ul>
        """)
        if state.materials:
            with st.expander("我的经验与判断"):
                for material in state.materials:
                    st.write(f"{material.kind}：{material.content}")
    with tabs[1], st.container(height=config.PANEL_HEIGHT, border=False):
        st.graphviz_chart(branch_tree(state), width="stretch")
        _render_branches(engine)
    with tabs[2], st.container(height=config.PANEL_HEIGHT, border=False):
        _render_memory(engine)
    with tabs[3], st.container(height=config.PANEL_HEIGHT, border=False):
        _render_cards(engine)
    with tabs[4], st.container(height=config.PANEL_HEIGHT, border=False):
        _render_shift(engine)


def _render_branches(engine):
    state = engine.state
    active = state.active_branch()
    if active:
        st.success(f"正在探索：{active.title}")
        if st.button("保存探索并回到主线", key="return_branch"):
            engine.set_branch_status(active.id, "parked")
            _rerun(engine)
    for b in state.branches:
        with st.expander(f"{b.title} · { {'parked':'已保存','exploring':'展开中','merged':'已整合','dropped':'已放弃'}[b.status]}", expanded=b.id == state.active_branch_id):
            st.write(b.summary)
            for step in b.exploration[-4:]:
                st.caption(f"第{step['turn']}轮 · {step['user']}")
            cols = st.columns(2)
            if cols[0].button("展开", key=f"br_{b.id}_exploring", disabled=b.status == "exploring"):
                engine.set_branch_status(b.id, "exploring")
                _rerun(engine)
            if cols[1].button("放弃", key=f"br_{b.id}_dropped", disabled=b.status == "dropped"):
                engine.set_branch_status(b.id, "dropped")
                _rerun(engine)
            if state.stage >= 4 and len(state.elements) >= 2:
                with st.form(f"merge_{b.id}"):
                    st.caption("并入主线时，请说明采用哪部分，并更新一条元素关系。")
                    reason = st.text_area("采用理由与变化解释", value=b.merge_reason, key=f"merge_reason_{b.id}")
                    reframed = st.text_area("整合后的问题定义", value=state.reframed_problem, key=f"merge_problem_{b.id}")
                    relation = _relation_inputs(state, f"merge_rel_{b.id}")
                    if st.form_submit_button("确认并入主线"):
                        if engine.merge_branch(b.id, reason, reframed, relation):
                            _rerun(engine)
                        else:
                            st.info("请填写至少8字的解释与新定义，关系两端需不同。")
            elif b.status != "merged":
                st.caption("阶段4可把分支内容整合进主线结构。")
            if b.merge_reason:
                st.write("整合理由：" + b.merge_reason)
    with st.form("new_branch"):
        title = st.text_input("分支名称", key="new_branch_title")
        summary = st.text_input("一句话描述", key="new_branch_summary")
        parents = [""] + [b.id for b in state.branches]
        parent = st.selectbox("所属分支", parents, format_func=lambda i: "主线" if not i else next(b.title for b in state.branches if b.id == i))
        if st.form_submit_button("保存分支"):
            if engine.create_branch(title, summary, parent or None):
                _rerun(engine)
            else:
                st.info("请填写一个尚未保存的分支名称。")


def _relation_inputs(state, key, item=None):
    ids = [e.id for e in state.elements]
    names = {e.id: e.name for e in state.elements}
    def idx(value, fallback):
        return ids.index(value) if value in ids else min(fallback, len(ids)-1)
    source = st.selectbox("起点", ids, index=idx(item.source_id if item else "", 0), format_func=names.get, key=key+"_source")
    target = st.selectbox("终点", ids, index=idx(item.target_id if item else "", 1), format_func=names.get, key=key+"_target")
    kind = st.selectbox("关系", RELATION_KINDS, index=RELATION_KINDS.index(item.kind) if item and item.kind in RELATION_KINDS else 0, key=key+"_kind")
    note = st.text_input("关系说明", value=item.note if item else "", key=key+"_note")
    return {"source_id": source, "target_id": target, "source": names[source], "target": names[target], "kind": kind, "note": note}


def _render_memory(engine):
    state = engine.state
    revision = state.revision
    with st.form(f"core_form_{revision}"):
        cp = st.text_area("核心问题", value=state.core_problem, key=f"edit_core_{revision}")
        confusion = st.text_area("当前困惑（每行一条）", value="\n".join(state.confusions))
        if st.form_submit_button("保存问题与困惑"):
            engine.update_fields({"core_problem": cp.strip(), "confusions": [x.strip() for x in confusion.splitlines() if x.strip()]})
            _rerun(engine)
    for group in ("materials", "assumptions", "analogies", "elements", "relations", "tensions", "contributions"):
        items = getattr(state, group)
        with st.expander(f"{LABELS[group]}（{len(items)}）", expanded=group == "assumptions"):
            for item in list(items):
                st.markdown(f"**{_title(item)}**")
                st.caption(f"{ORIGIN_LABELS.get(item.origin, item.origin)} · {'已确认' if item.confirmed else '待确认'} · 第{item.turn}轮")
                if item.evidence:
                    with st.expander("查看原话与确认记录"):
                        for ev in item.evidence:
                            st.write(f"第{ev.get('turn',0)}轮 · {ev.get('quote') or '用户修改：' + str(ev.get('fields',''))}")
                _edit_item(engine, group, item)
    with st.form("manual_add"):
        kind = st.selectbox("补充类型", ["关键元素", "隐含假设", "问题张力", "个人材料", "类比与新视角", "用户贡献"], key="add_kind")
        text = st.text_input("内容（张力用 A vs B）", key="add_text")
        detail = st.text_input("补充说明／类比映射", key="add_detail")
        if st.form_submit_button("添加") and text.strip():
            if kind == "隐含假设":
                engine.add_item("assumptions", {"text": text.strip()})
            elif kind == "问题张力":
                parts = text.split("vs", 1)
                if len(parts) != 2:
                    st.info("请填写张力的两端，例如：效率 vs 独立思考。")
                    return
                engine.add_item("tensions", {"pole_a": parts[0].strip(), "pole_b": parts[1].strip(), "note": detail})
            elif kind == "个人材料":
                engine.add_item("materials", {"content": text.strip(), "kind": "经验"})
            elif kind == "类比与新视角":
                engine.add_item("analogies", {"source_domain": text.strip(), "mapping": detail})
            elif kind == "用户贡献":
                engine.add_item("contributions", {"content": text.strip(), "stage": state.stage})
            else:
                engine.add_item("elements", {"name": text.strip(), "note": detail})
            _rerun(engine)
    if len(state.elements) >= 2:
        with st.form("add_relation"):
            st.markdown("**补充一条元素关系**")
            relation = _relation_inputs(state, "new_relation")
            if st.form_submit_button("添加关系"):
                if relation["source_id"] != relation["target_id"]:
                    engine.add_item("relations", relation)
                    _rerun(engine)
                else:
                    st.info("请选择两个不同元素。")
    if state.tombstones:
        with st.expander("恢复已删除的记录"):
            deleted = {x["id"]: x for x in state.tombstones}
            selected = st.selectbox("选择记录", list(deleted), format_func=lambda ident:
                LABELS.get(deleted[ident]["collection"], deleted[ident]["collection"]) + " · " +
                str(next((deleted[ident]["item"].get(k) for k in ("name","text","content","source_domain","source","pole_a") if deleted[ident]["item"].get(k)), ident)))
            if st.button("恢复这条记录"):
                if engine.restore_deleted(selected):
                    _rerun(engine)
                else:
                    st.info("恢复关系前，请先恢复它涉及的元素。")
    with st.expander("结构重组与验证", expanded=state.stage >= 4):
        with st.form(f"reframe_{revision}"):
            rp = st.text_area("新问题定义", state.reframed_problem, key=f"reframe_text_{revision}")
            framework = st.text_area("新方案框架", state.solution_framework)
            reason = st.text_area("哪条假设或元素关系改变了，为什么", state.change_reason, key=f"change_reason_{revision}")
            if st.form_submit_button("保存重组记录"):
                engine.update_fields({"reframed_problem": rp.strip(), "solution_framework": framework.strip(), "change_reason": reason.strip()})
                _rerun(engine)
        with st.form(f"validation_{revision}"):
            values = {k: st.text_area(label, value=getattr(state.validation, k), key=f"val_{k}_{revision}") for k, label in VALIDATION_LABELS.items()}
            if st.form_submit_button("保存验证结果"):
                engine.update_fields({"validation": values})
                _rerun(engine)


def _edit_item(engine, group, item):
    state = engine.state
    key = f"{item.id}_{state.revision}"
    with st.form(f"edit_{key}"):
        values = {}
        if group == "relations":
            if len(state.elements) < 2:
                st.caption("请先添加关系涉及的两个元素。")
                st.form_submit_button("保存修改", disabled=True)
                return
            values = _relation_inputs(state, key, item)
        else:
            names = {"elements": ("name", "名称"), "assumptions": ("text", "假设"),
                     "analogies": ("source_domain", "类比来源"), "materials": ("content", "个人材料"),
                     "contributions": ("content", "贡献内容"), "tensions": ("pole_a", "张力一端")}
            attr, label = names[group]
            values[attr] = st.text_input(label, getattr(item, attr), key=f"ed_{key}")
            if group == "elements":
                values["kind"] = st.selectbox("元素类型", ELEMENT_KINDS, index=ELEMENT_KINDS.index(item.kind))
                values["note"] = st.text_input("说明", item.note)
            if group == "assumptions":
                statuses = ["identified", "challenged", "reversed"]
                values["status"] = st.selectbox("假设状态", statuses, index=statuses.index(item.status), format_func=lambda x: {"identified":"已识别", "challenged":"已检验", "reversed":"已反转"}[x])
            if group == "tensions":
                values["pole_b"] = st.text_input("张力另一端", item.pole_b)
                values["note"] = st.text_input("如何理解或转化这组张力", item.note)
                values["status"] = st.selectbox("张力状态", ["open", "transformed"], index=0 if item.status == "open" else 1,
                                                format_func=lambda v: "待探索" if v == "open" else "已转化")
            if group == "analogies":
                values["mapping"] = st.text_area("由你完成的映射", item.mapping, key=f"mapping_{key}")
                values["insight"] = st.text_area("带来的新理解", item.insight)
            if group == "materials":
                kinds = ["经验", "偏好", "价值判断", "限制"]
                values["kind"] = st.selectbox("材料类型", kinds, index=kinds.index(item.kind) if item.kind in kinds else 0)
                related = {x.id: _title(x) for group2 in ("assumptions", "analogies", "elements") for x in getattr(state, group2)}
                values["used_in"] = st.multiselect("这条材料支持哪些想法", list(related), default=[i for i in item.used_in if i in related], format_func=related.get)
        values["origin"] = st.selectbox("内容归属", list(ORIGIN_LABELS), index=list(ORIGIN_LABELS).index("co" if item.origin == "ai" else item.origin), format_func=ORIGIN_LABELS.get)
        values["pinned"] = st.checkbox("后续对话优先保留", value=item.pinned)
        if st.form_submit_button("保存修改并查收"):
            if group == "relations" and values["source_id"] == values["target_id"]:
                st.info("关系两端需为不同元素。")
            elif group == "analogies" and len(values["mapping"].strip()) < 4:
                st.info("请先补充你的具体映射，再查收。")
            else:
                engine.update_item(group, item.id, values)
                _rerun(engine)
    c1, c2 = st.columns(2)
    if c1.button("查收此条", key=f"claim_{item.id}", disabled=item.confirmed):
        if engine.confirm_item(group, item.id):
            _rerun(engine)
        else:
            st.info("请先填写自己的类比映射。")
    if c2.button("删除", key=f"del_{item.id}"):
        engine.delete_item(group, item.id)
        _rerun(engine)


def _render_cards(engine):
    state = engine.state
    if st.button(f"生成阶段 {state.stage} 成果卡片"):
        engine.generate_card()
        _rerun(engine)
    for card in sorted(state.cards, key=lambda c: c.stage):
        st.markdown(f"### {card.title}")
        stale = card.source_signature != fingerprint(state.stage_payload(card.stage))
        st.caption("历史成果，当前记录已变化，可重新生成" if stale else "已确认成果" if card.status == "confirmed" else "草稿，部分内容待确认")
        for label, text in card.fields.items():
            st.write(f"**{label}**：{text or '尚未记录'}")
    if state.completed_at:
        with st.form("feedback"):
            st.markdown("**回顾这次思考**")
            values = {}
            for key, label in (("ownership", "最终想法属于我"), ("control", "我能掌控过程"), ("self_efficacy", "我更有信心独立处理类似问题")):
                values[key] = st.selectbox(label, [1,2,3,4,5], index=None, placeholder="1 很不同意 — 5 很同意", key=f"fb_{key}")
            values["explanation"] = st.text_area("用自己的话说明理解发生了什么变化")
            if st.form_submit_button("保存反馈"):
                engine.save_feedback(values)
                _rerun(engine)
        if state.feedback:
            st.caption("你的反馈已保存。")


def _render_shift(engine):
    state = engine.state
    st.caption("对比已保存的原始结构与当前结构，标出节点、关系和假设的增删与变化。")
    st.graphviz_chart(before_after(state), width="stretch")
    baseline = state.baseline()
    if baseline:
        changes = graph_diff(baseline["graph"], state.graph())
        for c in changes:
            st.write(f"{LABELS[c['collection']]} · { {'add':'新增','delete':'删除','update':'调整'}[c['operation']]}")
            if c["collection"] == "relations":
                for label, obj in (("原来", c["before"]), ("现在", c["after"])):
                    if obj:
                        st.caption(f"{label}：{obj['source']} →{obj['kind']}→ {obj['target']}")
        with st.expander(f"结构版本（{len(state.snapshots)}）"):
            for snap in state.snapshots:
                st.caption(f"阶段{snap['stage']} · 第{snap['turn']}轮 · {'已确认' if snap['confirmed'] else '未完成'} · {snap['at']}")
    else:
        st.info("完成阶段1后会保存原始结构，用于后续比较。")
    if st.button("生成思维变化报告", type="primary"):
        engine.generate_report()
        _rerun(engine)
    if state.report:
        if state.report_signature != state.artifact_signature():
            st.warning("认知记录已有变化，请重新生成报告。")
        st.markdown(state.report)
        st.download_button("下载报告（Markdown）", state.report, file_name=f"思维变化报告_{state.session_id}.md", mime="text/markdown")
