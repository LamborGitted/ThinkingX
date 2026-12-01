"""Ground next-step cards in the saved map, condition analysis and accepted patch."""
from contracts.models import CardAction, Exploration, GraphPatch, NextStepCard, Node
from research.conditions import ConditionImpact


def brief(text: str, limit: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit - 1] + "…"


def follow_up_card(node: Node, review_reason: str | None) -> NextStepCard:
    subject = f"「{brief(node.text, 100)}」"
    if node.kind == "question":
        title = "拆解研究问题"
        ask = f"围绕{subject}，目前最需要区分哪些子问题？哪些缺少材料？"
    elif node.basis == "inference":
        title = "核对推断所需的证据"
        ask = f"要验证{subject}，还需要哪些证据？现有材料能支持到哪一步？"
    elif node.basis == "source":
        title = "追问观点的适用范围"
        ask = f"针对{subject}，原文覆盖了哪些人或情境？当前条件下还能沿用吗？"
    else:
        title = "澄清这个判断的前提"
        ask = f"在当前条件下，{subject}依赖哪些前提？应先验证哪一项？"
    return NextStepCard(
        id=f"follow-up-{node.id}", kind="follow-up", eyebrow="可以继续追问",
        title=title, body=brief(review_reason, 160) if review_reason else subject,
        node_id=node.id, ask=ask,
        actions=[CardAction(id="ask", label="用它追问", kind="ask")],
    )


def condition_card(snapshot: Exploration, impact: ConditionImpact | None) -> NextStepCard:
    summary = "、".join(f"{name}「{value}」" for name, value in snapshot.conditions.items())
    body = f"当前条件：{brief(summary, 100)}。" if summary else "尚未设置条件。可以先限定目标、人群或使用方式。"
    if impact and impact.review:
        body += f"本次有 {len(impact.review)} 条观点待复查。{brief(impact.review[0].reason, 100)}"
    elif impact and impact.applicable_node_ids:
        body += f"条件分析确认 {len(impact.applicable_node_ids)} 条观点仍可沿用。"
    return NextStepCard(
        id=f"conditions-{snapshot.condition_version}", kind="condition", eyebrow="适用条件",
        title="检查条件是否需要调整", body=body,
        actions=[CardAction(id="conditions", label="调整条件", kind="conditions")],
    )


def build_next_step_cards(
    snapshot: Exploration, impact: ConditionImpact | None = None,
) -> list[NextStepCard]:
    reasons = {item.node_id: item.reason for item in impact.review} if impact else {}
    return [
        *(follow_up_card(node, reasons.get(node.id)) for node in snapshot.nodes),
        condition_card(snapshot, impact),
    ]


def discovery_card(
    snapshot: Exploration, patch: GraphPatch, *, added_citations: dict[str, list[str]], updated_review_ids: set[str],
) -> NextStepCard | None:
    additions = [
        f"{count} {label}"
        for count, label in (
            (len(patch.add_nodes), "个观点"), (len(patch.add_sources), "条材料"), (len(patch.add_edges), "条关系"),
        ) if count
    ]
    if not (additions or added_citations or updated_review_ids):
        return None

    new_points = [node for node in patch.add_nodes if node.kind != "question"]
    new_point = next((node for node in new_points if node.basis == "source"), new_points[0] if new_points else None)
    node = new_point or next((node for node in snapshot.nodes if node.id in added_citations), None)
    if new_point is not None:
        body = f"新增观点「{brief(new_point.text, 140)}」。"
    elif node is not None:
        source_id = added_citations[node.id][0]
        source = next(source for source in snapshot.sources if source.id == source_id)
        body = f"新增材料《{brief(source.title, 90)}》为「{brief(node.text, 120)}」补充了佐证。"
    elif patch.add_nodes:
        body = f"新增问题「{brief(patch.add_nodes[0].text, 140)}」。"
    elif patch.add_sources:
        body = f"新增材料《{brief(patch.add_sources[0].title, 140)}》。"
    elif patch.add_edges:
        edge = patch.add_edges[0]
        points = {point.id: point.text for point in snapshot.nodes}
        body = f"新增关系连接了「{brief(points[edge.origin], 65)}」与「{brief(points[edge.target], 65)}」。"
    else:
        point = next(point for point in snapshot.nodes if point.id in updated_review_ids)
        body = f"「{brief(point.text, 140)}」已标记为待复查。"

    subject = node.text if node else (patch.add_sources[0].title if patch.add_sources else snapshot.question)
    condition_values = brief(" ".join(snapshot.conditions.values()), 100)
    query = " ".join(filter(None, (brief(subject, 110), condition_values, "适用范围与独立佐证")))
    actions = [CardAction(id="research", label="再补一轮", kind="research")]
    if node:
        actions.append(CardAction(id="ask", label="追问新观点" if new_point else "追问这条观点", kind="ask"))
    return NextStepCard(
        id=f"discovery-{patch.task_id}", kind="discovery", eyebrow="本轮新发现",
        title=f"补查带回了{'、'.join(additions)}" if additions else "补查更新了已有观点",
        body=body,
        actions=actions, query=query,
        node_id=node.id if node else None,
        ask=f"本轮材料如何支持或限定「{brief(node.text, 100)}」？" if node else None,
    )
