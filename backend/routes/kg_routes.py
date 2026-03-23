"""
知识图谱路由 - 无鉴权，使用配置文件中的 USER_ID
"""
import asyncio
import json
import threading
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, HTMLResponse

from config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD, EMBEDDING_KEYS, USER_ID

router = APIRouter(prefix="/api/kg", tags=["kg"])

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

_neo4j_driver = None
_neo4j_driver_lock = threading.Lock()


def _filter_props(props: dict) -> dict:
    if not props:
        return {}
    return {k: v for k, v in props.items() if k not in EMBEDDING_KEYS}


def _get_driver():
    global _neo4j_driver
    if _neo4j_driver is None:
        with _neo4j_driver_lock:
            if _neo4j_driver is None:
                from neo4j import GraphDatabase
                _neo4j_driver = GraphDatabase.driver(
                    NEO4J_URI,
                    auth=(NEO4J_USER, NEO4J_PASSWORD),
                    notifications_min_severity="WARNING",
                    notifications_disabled_categories=["SCHEMA"],
                )
    return _neo4j_driver


def close_neo4j_driver():
    global _neo4j_driver
    with _neo4j_driver_lock:
        if _neo4j_driver is not None:
            try:
                _neo4j_driver.close()
            except Exception:
                pass
            _neo4j_driver = None


def _fetch_kg_data(group_id: str) -> dict:
    driver = _get_driver()
    nodes_list = []
    edges_list = []
    with driver.session() as session:
        result = session.run(
            "MATCH (n) WHERE n.group_id = $group_id AND (n:Entity OR n:Episodic) RETURN n, labels(n) AS labels",
            group_id=group_id,
        )
        for record in result:
            n = record["n"]
            labels = record["labels"] or []
            props = dict(n) if n else {}
            nid = props.get("uuid") or (str(n.element_id) if hasattr(n, "element_id") else str(id(n)))
            filtered = _filter_props(props)
            for k, v in list(filtered.items()):
                if isinstance(v, list) and len(v) > 20 and all(isinstance(x, (int, float)) for x in (v[:3] or [])):
                    filtered[k] = None
                elif hasattr(v, "isoformat"):
                    filtered[k] = v.isoformat() if v else None
                elif isinstance(v, dict) and "year" in v and "month" in v:
                    filtered[k] = str(v)
            filtered = {k: v for k, v in filtered.items() if v is not None and k not in EMBEDDING_KEYS}
            nodes_list.append({
                "id": nid,
                "name": filtered.get("name") or (str(filtered.get("content", ""))[:50] if filtered.get("content") else "未命名"),
                "labels": labels,
                "summary": filtered.get("summary", ""),
                "type": "Episodic" if "Episodic" in labels else "Entity",
                "group_id": filtered.get("group_id") or group_id,
                **{k: v for k, v in filtered.items() if k not in ("name", "summary", "group_id")},
            })

        result = session.run(
            "MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity) WHERE a.group_id = $group_id AND b.group_id = $group_id RETURN a, r, b",
            group_id=group_id,
        )
        for record in result:
            a, r, b = record["a"], record["r"], record["b"]
            ap = dict(a) if a else {}
            bp = dict(b) if b else {}
            aid = ap.get("uuid") or (str(a.element_id) if hasattr(a, "element_id") else str(id(a)))
            bid = bp.get("uuid") or (str(b.element_id) if hasattr(b, "element_id") else str(id(b)))
            rprops = _filter_props(dict(r)) if r else {}
            edges_list.append({"source": aid, "target": bid, "type": rprops.get("name", "RELATES_TO"), "fact": rprops.get("fact", "")})

        result = session.run(
            "MATCH (ep:Episodic)-[r]->(e:Entity) WHERE ep.group_id = $group_id AND e.group_id = $group_id RETURN type(r) AS rel_type, ep, e",
            group_id=group_id,
        )
        for record in result:
            ep, e = record["ep"], record["e"]
            epp = dict(ep) if ep else {}
            ep_props = dict(e) if e else {}
            epid = epp.get("uuid") or (str(ep.element_id) if hasattr(ep, "element_id") else str(id(ep)))
            eid = ep_props.get("uuid") or (str(e.element_id) if hasattr(e, "element_id") else str(id(e)))
            edges_list.append({"source": epid, "target": eid, "type": record.get("rel_type", "REFERENCES") or "REFERENCES", "fact": ""})

    return {"nodes": nodes_list, "edges": edges_list, "group_id": group_id}


@router.get("/graph")
async def get_kg_graph(group_id: str = Query(None, description="用户 ID，留空使用配置的 USER_ID")):
    """按 group_id 查询知识图谱 JSON 数据"""
    gid = (group_id or USER_ID).strip()
    if not NEO4J_URI or not NEO4J_PASSWORD:
        return JSONResponse({"error": "知识图谱服务未配置（NEO4J_URI/NEO4J_PASSWORD 缺失）"}, status_code=503)
    try:
        data = await asyncio.to_thread(_fetch_kg_data, gid)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": f"查询失败: {str(e)}"}, status_code=500)


@router.get("/page", response_class=HTMLResponse)
async def get_kg_page(group_id: str = Query(None, description="用户 ID，留空使用配置的 USER_ID")):
    """返回嵌入数据的知识图谱 HTML 页面（供 iframe 加载）"""
    gid = (group_id or USER_ID).strip()
    if not NEO4J_URI or not NEO4J_PASSWORD:
        return HTMLResponse("<html><body style='font-family:sans-serif;padding:2rem'>知识图谱服务未配置（NEO4J_URI/NEO4J_PASSWORD 缺失）</body></html>", status_code=503)
    try:
        data = await asyncio.to_thread(_fetch_kg_data, gid)
    except Exception as e:
        return HTMLResponse(f"<html><body style='font-family:sans-serif;padding:2rem'>查询失败: {e}</body></html>", status_code=500)

    template_path = _TEMPLATE_DIR / "kg_graph.html"
    if not template_path.exists():
        return HTMLResponse("<html><body style='font-family:sans-serif;padding:2rem'>模板文件不存在</body></html>", status_code=500)

    html = template_path.read_text(encoding="utf-8")
    html = html.replace("{{KG_DATA}}", json.dumps(data, ensure_ascii=False))
    return HTMLResponse(html)
