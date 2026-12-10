from __future__ import annotations

import networkx as nx
from networkx.algorithms.community import louvain_communities

DISCLAIMER = "图谱只统计已采集消息中的显式回复和提及，不推断真实关系、亲疏或个人属性。"


def _pagerank(graph: nx.DiGraph) -> dict:
    if graph.number_of_nodes() == 0:
        return {}
    if graph.number_of_edges() == 0:
        share = 1 / graph.number_of_nodes()
        return {node: share for node in graph.nodes}
    try:
        return nx.pagerank(graph, alpha=0.85, weight="weight")
    except ModuleNotFoundError:
        from networkx.algorithms.link_analysis.pagerank_alg import _pagerank_python

        return _pagerank_python(graph, alpha=0.85, weight="weight")


def build_graph(nodes: list[dict], typed_links: dict[str, list[dict]], weights: dict[str, float], seed: int, resolution: float) -> dict:
    def pack(links: list[dict], weight_of) -> dict:
        graph = nx.DiGraph()
        for node in nodes:
            graph.add_node(node["id"])
        for link in links:
            if link["source"] == link["target"] or link["count"] <= 0:
                continue
            weight = float(weight_of(link))
            if graph.has_edge(link["source"], link["target"]):
                graph[link["source"]][link["target"]]["weight"] += weight
            else:
                graph.add_edge(link["source"], link["target"], weight=weight)
        metrics = _metrics(graph, nodes, seed, resolution)
        visible = nodes
        truncated = False
        if len(nodes) > 80:
            visible = sorted(nodes, key=lambda item: item["messages"], reverse=True)[:80]
            truncated = True
        visible_ids = {item["id"] for item in visible}
        display_links = [
            {
                "source": source,
                "target": target,
                "value": data.get("weight", 1),
            }
            for source, target, data in graph.edges(data=True)
            if source in visible_ids and target in visible_ids
        ]
        return {
            "nodes": [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "external_id": item["external_id"],
                    "messages": item["messages"],
                    "value": item["messages"],
                }
                for item in visible
            ],
            "links": display_links,
            "metrics": metrics,
            "truncated": truncated,
            "node_count": len(nodes),
            "edge_count": graph.number_of_edges(),
        }

    by_type = {kind: pack(links, lambda link: link["count"]) for kind, links in typed_links.items()}
    merged_links = []
    for kind, links in typed_links.items():
        weight = float(weights.get(kind, 1))
        for link in links:
            merged_links.append({**link, "count": link["count"] * weight})
    return {
        "algorithm_version": "graph-v1",
        "seed": seed,
        "resolution": resolution,
        "weights": weights,
        "disclaimer": DISCLAIMER,
        "by_type": by_type,
        "merged": pack(merged_links, lambda link: link["count"]),
    }


def _metrics(graph: nx.DiGraph, nodes: list[dict], seed: int, resolution: float) -> list[dict]:
    if graph.number_of_nodes() == 0:
        return []
    in_degree = nx.in_degree_centrality(graph) if graph.number_of_nodes() > 1 else {node: 0 for node in graph.nodes}
    out_degree = nx.out_degree_centrality(graph) if graph.number_of_nodes() > 1 else {node: 0 for node in graph.nodes}
    pagerank = _pagerank(graph)
    betweenness = {}
    betweenness_note = None
    if graph.number_of_nodes() > 500:
        betweenness_note = "节点过多，未计算介数中心性"
    else:
        betweenness = nx.betweenness_centrality(graph, weight=None, normalized=True)
    communities = {}
    if graph.number_of_edges() == 0:
        communities = {node: index for index, node in enumerate(graph.nodes)}
    else:
        undirected = graph.to_undirected()
        try:
            parts = louvain_communities(undirected, weight="weight", resolution=resolution, seed=seed)
            for index, part in enumerate(parts):
                for node in part:
                    communities[node] = index
        except Exception:
            communities = {node: 0 for node in graph.nodes}
    names = {item["id"]: item for item in nodes}
    payload = []
    for node in graph.nodes:
        info = names.get(node, {})
        payload.append(
            {
                "id": node,
                "external_id": info.get("external_id"),
                "name": info.get("name"),
                "messages": info.get("messages", 0),
                "in_degree_centrality": in_degree.get(node, 0),
                "out_degree_centrality": out_degree.get(node, 0),
                "pagerank": pagerank.get(node, 0),
                "betweenness": None if betweenness_note else betweenness.get(node, 0),
                "community": communities.get(node, 0),
            }
        )
    if betweenness_note:
        for item in payload:
            item["betweenness_note"] = betweenness_note
    return payload


def graph_for_group(db, group_id: str, start, end, weights: dict[str, float], seed: int, resolution: float) -> dict:
    from sqlalchemy import func, select

    from app.models.tables import InteractionEdge, Member, Message
    from app.modules.statistics.service import ensure_fresh

    ensure_fresh(db, group_id)
    rows = db.execute(
        select(
            InteractionEdge.from_member_id,
            InteractionEdge.to_member_id,
            InteractionEdge.type,
            func.sum(InteractionEdge.count),
        )
        .where(
            InteractionEdge.group_id == group_id,
            InteractionEdge.date_bucket >= start.isoformat(),
            InteractionEdge.date_bucket < end.isoformat(),
        )
        .group_by(InteractionEdge.from_member_id, InteractionEdge.to_member_id, InteractionEdge.type)
    ).all()
    counts = db.execute(
        select(Message.sender_member_id, func.count())
        .where(
            Message.group_id == group_id,
            Message.type != "system",
            Message.sender_member_id.is_not(None),
            Message.local_date >= start.isoformat(),
            Message.local_date < end.isoformat(),
        )
        .group_by(Message.sender_member_id)
    ).all()
    message_counts = {member_id: int(count) for member_id, count in counts}
    member_ids = set(message_counts)
    typed: dict[str, list[dict]] = {"reply": [], "mention": []}
    for source, target, edge_type, count in rows:
        member_ids.add(source)
        member_ids.add(target)
        typed.setdefault(edge_type, []).append({"source": source, "target": target, "count": int(count)})
    members = {member.id: member for member in db.scalars(select(Member).where(Member.id.in_(member_ids) if member_ids else Member.id == "")).all()} if member_ids else {}
    nodes = [
        {
            "id": member_id,
            "name": members[member_id].display_name or members[member_id].external_id,
            "external_id": members[member_id].external_id,
            "messages": message_counts.get(member_id, 0),
        }
        for member_id in member_ids
        if member_id in members
    ]
    return build_graph(nodes, typed, weights, seed, resolution)

