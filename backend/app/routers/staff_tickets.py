"""运维端工单接口：受理、派单、处理、完成、统计。"""
import json
import sqlite3
from typing import Optional
from urllib.parse import unquote
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from .. import mailer
from ..db import get_db, get_settings_by_prefix, now
from ..media import (
    MAX_IMAGE_BYTES,
    MAX_SELF_PHOTOS,
    MAX_VIDEOS,
    MAX_VIDEO_BYTES,
    detect_media_type,
    save_data_url,
    save_media_bytes,
    validate_media_url,
)
from .duty import today_duty
from ..schemas import AcceptIn, ConfirmIn, FinishIn, ManualTicketIn, SelfTicketIn
from ..security import current_staff, has_perm, has_role, parse_roles, require_permissions
from ..tickets_common import (
    STATUS_TEXT,
    add_log,
    gen_code,
    staff_actor,
    ticket_detail, hide_confirmation,
)

router = APIRouter(prefix="/api/staff/tickets", tags=["staff-tickets"])

OPEN_STATUSES = ("pending", "accepted", "processing", "pending_confirm")


def _get_ticket(conn: sqlite3.Connection, ticket_id: int):
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="工单不存在")
    return row


def _check_can_handle(ticket, staff: dict) -> None:
    if has_perm(staff, "ticket.dispatch") or has_role(staff, "admin"):
        return
    if ticket["assignee_id"] != staff["id"]:
        raise HTTPException(status_code=403, detail="该工单未指派给你，无法操作")


@router.get("")
def list_tickets(
    status: str = "",
    keyword: str = "",
    assignee_id: Optional[int] = None,
    mine: int = 0,
    page: int = 1,
    page_size: int = 20,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    where, params = ["1=1"], []
    if status:
        statuses = [s for s in status.split(",") if s in STATUS_TEXT]
        if statuses:
            where.append("t.status IN (%s)" % ",".join("?" * len(statuses)))
            params += statuses
    if keyword:
        kw = f"%{keyword.strip()}%"
        where.append(
            "(t.code LIKE ? OR t.device LIKE ? OR t.location LIKE ?"
            " OR t.contact_name LIKE ? OR t.contact_phone LIKE ?)"
        )
        params += [kw] * 5
    if mine:
        where.append("t.assignee_id = ?")
        params.append(staff["id"])
    elif assignee_id:
        where.append("t.assignee_id = ?")
        params.append(assignee_id)

    total = conn.execute(
        "SELECT COUNT(*) FROM tickets t WHERE " + " AND ".join(where), params
    ).fetchone()[0]

    page = max(1, page)
    page_size = min(100, max(1, page_size))
    sql = (
        """SELECT t.id, t.code, t.status, t.location, t.device, t.fault_type,
                  t.contact_name, t.contact_phone, t.expect_time, t.created_at,
                  t.accepted_at, t.finished_at, t.rating, t.assignee_id, t.room_id,
                  t.source, t.asset_id, t.final_fault_type, ast.code AS asset_code, ast.name AS asset_name,
                  COALESCE(a.name, t.archived_assignee) AS assignee_name
           FROM tickets t
           LEFT JOIN staff a ON a.id = t.assignee_id
           LEFT JOIN assets ast ON ast.id = t.asset_id
           WHERE """
        + " AND ".join(where)
        + " ORDER BY CASE t.status WHEN 'pending' THEN 0 WHEN 'accepted' THEN 1"
        " WHEN 'processing' THEN 2 WHEN 'pending_confirm' THEN 3 ELSE 4 END,"
        " t.id DESC LIMIT ? OFFSET ?"
    )
    rows = conn.execute(sql, params + [page_size, (page - 1) * page_size]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["status_text"] = STATUS_TEXT.get(d["status"], d["status"])
        if not has_perm(staff, "ticket.confirm_result"):
            hide_confirmation(d)
        items.append(d)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/stats/overview")
def stats_overview(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    counts = {k: 0 for k in STATUS_TEXT}
    for r in conn.execute("SELECT status, COUNT(*) c FROM tickets GROUP BY status"):
        counts[r["status"]] = r["c"]

    today = datetime.now().strftime("%Y-%m-%d")
    today_new = conn.execute(
        "SELECT COUNT(*) FROM tickets WHERE substr(created_at,1,10) = ?", (today,)
    ).fetchone()[0]

    week = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    week_done = conn.execute(
        "SELECT COUNT(*) FROM tickets WHERE status='confirmed' AND substr(confirm_at,1,10) >= ?",
        (week,),
    ).fetchone()[0]

    dur_rows = conn.execute(
        "SELECT created_at, finished_at FROM tickets WHERE finished_at IS NOT NULL AND finished_at != ''"
    ).fetchall()
    durs = []
    for dr in dur_rows:
        try:
            t0 = datetime.strptime(str(dr["created_at"])[:19], "%Y-%m-%d %H:%M:%S")
            t1 = datetime.strptime(str(dr["finished_at"])[:19], "%Y-%m-%d %H:%M:%S")
            durs.append((t1 - t0).total_seconds() / 3600.0)
        except (TypeError, ValueError):
            continue
    avg_hours = (sum(durs) / len(durs)) if durs else 0

    rating = conn.execute(
        "SELECT AVG(rating), COUNT(rating) FROM tickets WHERE rating IS NOT NULL"
    ).fetchone()

    low_stock = conn.execute(
        "SELECT COUNT(*) FROM materials WHERE active=1 AND stock <= warn_stock"
    ).fetchone()[0]

    top_rooms = [
        dict(r)
        for r in conn.execute(
            """SELECT t.location, COUNT(*) c FROM tickets t
               WHERE t.created_at >= ? GROUP BY t.location ORDER BY c DESC LIMIT 5""",
            ((datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"),),
        )
    ]
    fault_types = [
        dict(r)
        for r in conn.execute(
            "SELECT COALESCE(NULLIF(final_fault_type, ''), fault_type) AS fault_type, COUNT(*) c"
            " FROM tickets GROUP BY COALESCE(NULLIF(final_fault_type, ''), fault_type)"
            " ORDER BY c DESC LIMIT 6"
        )
    ]
    return {
        "counts": counts,
        "today_new": today_new,
        "week_done": week_done,
        "avg_hours": round(avg_hours or 0, 1),
        "avg_rating": round(rating[0] or 0, 1) if has_perm(staff, "ticket.confirm_result") else None,
        "rating_count": rating[1] if has_perm(staff, "ticket.confirm_result") else None,
        "low_stock": low_stock,
        "top_rooms": top_rooms,
        "fault_types": fault_types,
    }


@router.post("/manual")
def create_manual(
    payload: ManualTicketIn,
    background: BackgroundTasks,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("ticket.dispatch")),
):
    """受理员代录电话报障，可同时派单。"""
    location = (payload.location_text or "").strip()
    room_id = None
    if payload.room_id:
        room = conn.execute(
            "SELECT * FROM rooms WHERE id = ? AND active = 1", (payload.room_id,)
        ).fetchone()
        if not room:
            raise HTTPException(status_code=400, detail="报障地点不存在")
        room_id = room["id"]
        location = f"{room['building']}{room['floor']}层 {room['room_no']}室"
        if room["name"]:
            location += f"（{room['name']}）"
    if not location:
        raise HTTPException(status_code=400, detail="请选择或填写报障地点")

    assignee = None
    if payload.assignee_id:
        assignee = conn.execute(
            "SELECT id, name, role FROM staff WHERE id = ? AND active = 1",
            (payload.assignee_id,),
        ).fetchone()
        if not assignee:
            raise HTTPException(status_code=400, detail="处理人不存在")

    expect_time = (payload.expect_time or "").strip()[:60] or "立即上门"
    code = gen_code(conn)
    ts = now()
    status = "accepted" if assignee else "pending"
    cur = conn.execute(
        """INSERT INTO tickets(code, room_id, location, device, fault_type, description,
               contact_name, contact_phone, expect_time, source, status, dispatcher_id,
               assignee_id, accepted_at, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,'phone',?,?,?,?,?,?)""",
        (
            code, room_id, location, payload.device.strip(), payload.fault_type,
            payload.description.strip(), payload.contact_name.strip(),
            payload.contact_phone.strip(), expect_time, status,
            staff["id"], assignee["id"] if assignee else None,
            ts if assignee else None, ts, ts,
        ),
    )
    ticket_id = cur.lastrowid
    add_log(
        conn, ticket_id, staff_actor(staff), "电话报障代录",
        f"{payload.contact_name} · {payload.contact_phone}",
    )
    if assignee:
        add_log(conn, ticket_id, staff_actor(staff), "受理并指派处理人", assignee["name"])
    conn.commit()
    if assignee:
        background.add_task(mailer.send_assigned, ticket_id)
    return {
        "ok": True,
        "id": ticket_id,
        "code": code,
        "status": status,
        "status_text": STATUS_TEXT.get(status),
        "assignee_name": assignee["name"] if assignee else None,
    }


@router.post("/upload")
async def upload_media(
    request: Request,
    staff: dict = Depends(current_staff),
):
    """流式上传报障图片或视频（不依赖 python-multipart）。"""
    content_type = request.headers.get("content-type", "")
    filename = unquote(request.headers.get("x-file-name", "") or "")
    try:
        kind, _ = detect_media_type(content_type, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > limit:
            label = "图片" if kind == "image" else "视频"
            mb = limit // (1024 * 1024)
            raise HTTPException(status_code=413, detail=f"单个{label}不能超过 {mb}MB")
    if not buf:
        raise HTTPException(status_code=400, detail="文件内容为空")
    try:
        saved = save_media_bytes(bytes(buf), content_type, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {**saved, "name": filename}


@router.post("/self")
def create_self(
    payload: SelfTicketIn,
    background: BackgroundTasks,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    """运维人员自主报障录入，支持图片/视频与关联设备台账。"""
    asset = None
    if payload.asset_id:
        asset = conn.execute(
            "SELECT * FROM assets WHERE id = ? AND active = 1", (payload.asset_id,)
        ).fetchone()
        if not asset:
            raise HTTPException(status_code=400, detail="关联的设备台账不存在")

    room_id = None
    location = (payload.location_text or "").strip()
    if payload.room_id:
        room = conn.execute(
            "SELECT * FROM rooms WHERE id = ? AND active = 1", (payload.room_id,)
        ).fetchone()
        if not room:
            raise HTTPException(status_code=400, detail="报障地点不存在")
        room_id = room["id"]
        location = f"{room['building']}{room['floor']}层 {room['room_no']}室"
        if room["name"]:
            location += f"（{room['name']}）"
    elif not location and asset:
        room_id = asset["room_id"]
        location = (asset["location"] or "").strip()
    if not location:
        raise HTTPException(status_code=400, detail="请选择或填写报障地点")

    device = (payload.device or "").strip() or (asset["name"] if asset else "")
    if not device:
        raise HTTPException(status_code=400, detail="请填写故障设备")
    fault_type = (payload.fault_type or "").strip() or "其他"

    photo_urls = []
    for item in (payload.photos or [])[:MAX_SELF_PHOTOS]:
        s = (item or "").strip()
        if not s:
            continue
        try:
            if s.startswith("data:image/"):
                photo_urls.append(save_data_url(s))
            else:
                photo_urls.append(validate_media_url(s, "image"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    video_urls = []
    for item in (payload.videos or [])[:MAX_VIDEOS]:
        s = (item or "").strip()
        if not s:
            continue
        try:
            video_urls.append(validate_media_url(s, "video"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    if payload.reporter_staff_id:
        rep = conn.execute(
            "SELECT id, name, phone FROM staff WHERE id = ? AND active = 1",
            (payload.reporter_staff_id,),
        ).fetchone()
        if not rep:
            raise HTTPException(status_code=400, detail="所选报障人不存在")
        contact_name = rep["name"]
        contact_phone = rep["phone"] or ""
    else:
        contact_name = (payload.contact_name or "").strip() or staff["name"]
        contact_phone = (payload.contact_phone or "").strip() or (staff.get("phone") or "")
    expect_time = (payload.expect_time or "").strip()[:60]

    assignee = None
    if payload.assignee_id:
        if payload.assignee_id != staff["id"] and not has_perm(staff, "ticket.dispatch"):
            raise HTTPException(status_code=403, detail="仅受理员或管理员可指派给其他人员")
        assignee = conn.execute(
            "SELECT id, name, role FROM staff WHERE id = ? AND active = 1",
            (payload.assignee_id,),
        ).fetchone()
        if not assignee:
            raise HTTPException(status_code=400, detail="处理人不存在")

    code = gen_code(conn)
    ts = now()
    status = "accepted" if assignee else "pending"
    dispatcher_id = staff["id"] if assignee else None
    cur = conn.execute(
        """INSERT INTO tickets(code, room_id, location, device, fault_type, description,
               contact_name, contact_phone, expect_time, source, photos, videos, asset_id,
               status, dispatcher_id, assignee_id, accepted_at, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,'self',?,?,?,?,?,?,?,?,?)""",
        (
            code, room_id, location, device, fault_type,
            (payload.description or "").strip(), contact_name, contact_phone, expect_time,
            json.dumps(photo_urls, ensure_ascii=False),
            json.dumps(video_urls, ensure_ascii=False),
            asset["id"] if asset else None,
            status, dispatcher_id, assignee["id"] if assignee else None,
            ts if assignee else None, ts, ts,
        ),
    )
    ticket_id = cur.lastrowid
    note_parts = []
    if asset:
        note_parts.append(f"关联台账：{asset['code']} {asset['name']}")
    if (payload.description or "").strip():
        note_parts.append(payload.description.strip())
    add_log(conn, ticket_id, staff_actor(staff), "自主报障录入", "；".join(note_parts))
    if assignee:
        if assignee["id"] == staff["id"]:
            add_log(conn, ticket_id, staff_actor(staff), "自主接单处理")
        else:
            add_log(conn, ticket_id, staff_actor(staff), "受理并指派处理人", assignee["name"])
    conn.commit()
    if assignee and assignee["id"] != staff["id"]:
        background.add_task(mailer.send_assigned, ticket_id)
    return {
        "ok": True,
        "id": ticket_id,
        "code": code,
        "status": status,
        "status_text": STATUS_TEXT.get(status),
        "assignee_name": assignee["name"] if assignee else None,
    }


@router.get("/board")
def board_data(
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    """报障大屏数据：待受理、超时预警、今日统计与今日值班。"""
    settings = get_settings_by_prefix(conn, ("sla_",))
    try:
        sla_pending = int(settings.get("sla_pending_minutes", 15))
    except ValueError:
        sla_pending = 15
    try:
        sla_accept = int(settings.get("sla_accept_minutes", 60))
    except ValueError:
        sla_accept = 60
    try:
        sla_processing = float(settings.get("sla_processing_hours", 4))
    except ValueError:
        sla_processing = 4.0

    now_dt = datetime.now()

    def minutes_since(value):
        if not value:
            return 0
        try:
            return int((now_dt - datetime.strptime(value, "%Y-%m-%d %H:%M:%S")).total_seconds() // 60)
        except ValueError:
            return 0

    rows = conn.execute(
        """SELECT t.id, t.code, t.status, t.location, t.device, t.fault_type,
                  t.contact_name, t.contact_phone, t.expect_time, t.created_at,
                  t.accepted_at, t.started_at, COALESCE(a.name, t.archived_assignee) AS assignee_name
           FROM tickets t LEFT JOIN staff a ON a.id = t.assignee_id
           WHERE t.status IN ('pending', 'accepted', 'processing')
           ORDER BY t.id DESC"""
    ).fetchall()

    pending, overdue = [], []
    for r in rows:
        d = dict(r)
        d["status_text"] = STATUS_TEXT.get(d["status"], d["status"])
        d["wait_minutes"] = minutes_since(d["created_at"])
        reason = None
        if d["status"] == "pending" and d["wait_minutes"] > sla_pending:
            reason = "待受理超时"
        elif d["status"] == "accepted":
            waited = minutes_since(d["accepted_at"])
            if waited > sla_accept:
                reason = "上门超时"
            d["wait_minutes"] = waited
        elif d["status"] == "processing":
            spent = minutes_since(d["started_at"]) / 60
            if spent > sla_processing:
                reason = "处理超时"
            d["wait_minutes"] = int(spent * 60)
        if reason:
            d["overdue_reason"] = reason
            overdue.append(d)
        if d["status"] == "pending":
            pending.append(d)

    counts = {"pending": 0, "accepted": 0, "processing": 0, "pending_confirm": 0,
              "confirmed": 0, "cancelled": 0}
    for r in conn.execute("SELECT status, COUNT(*) c FROM tickets GROUP BY status"):
        counts[r["status"]] = r["c"]
    today = datetime.now().strftime("%Y-%m-%d")
    today_new = conn.execute(
        "SELECT COUNT(*) FROM tickets WHERE substr(created_at,1,10) = ?", (today,)
    ).fetchone()[0]
    today_done = conn.execute(
        "SELECT COUNT(*) FROM tickets WHERE status='confirmed' AND substr(confirm_at,1,10) = ?",
        (today,),
    ).fetchone()[0]
    duty_items, _ = today_duty(conn)
    overdue_map = {t["id"]: t.get("overdue_reason") for t in overdue}
    all_rows = conn.execute(
        """SELECT t.id, t.code, t.status, t.location, t.device, t.fault_type,
                  t.contact_name, t.contact_phone, t.expect_time, t.created_at,
                  COALESCE(a.name, t.archived_assignee) AS assignee_name
           FROM tickets t LEFT JOIN staff a ON a.id = t.assignee_id
           ORDER BY t.id DESC LIMIT 200"""
    ).fetchall()
    tickets = []
    for r in all_rows:
        d = dict(r)
        d["status_text"] = STATUS_TEXT.get(d["status"], d["status"])
        d["wait_minutes"] = minutes_since(d["created_at"])
        d["overdue_reason"] = overdue_map.get(d["id"])
        tickets.append(d)

    return {
        "pending": pending,
        "overdue": overdue,
        "tickets": tickets,
        "stats": {
            "pending": counts.get("pending", 0),
            "processing": counts.get("accepted", 0) + counts.get("processing", 0),
            "pending_confirm": counts.get("pending_confirm", 0),
            "today_new": today_new,
            "today_done": today_done,
        },
        "duty": duty_items,
        "sla": {
            "pending_minutes": sla_pending,
            "accept_minutes": sla_accept,
            "processing_hours": sla_processing,
        },
    }


@router.get("/notifications")
def notifications(before: int = 0, conn: sqlite3.Connection = Depends(get_db),
                  staff: dict = Depends(current_staff)):
    """仅返回办理动态，不包含联系方式、评价和日志备注。"""
    where, params = [], []
    if not has_perm(staff, "ticket.view"):
        where.append("(t.assignee_id=? OR t.dispatcher_id=?)")
        params.extend([staff["id"], staff["id"]])
    if before:
        where.append("l.id < ?")
        params.append(before)
    rows = conn.execute(
        "SELECT l.id, l.ticket_id, l.action, l.created_at, t.code, t.device, t.status, t.source "
        "FROM ticket_logs l JOIN tickets t ON t.id=l.ticket_id "
        + ("WHERE " + " AND ".join(where) if where else "")
        + " ORDER BY l.id DESC LIMIT 31", params).fetchall()
    items = []
    for row in rows[:30]:
        item = dict(row)
        item["status_text"] = STATUS_TEXT.get(item["status"], item["status"])
        if "确认完成" in item["action"]:
            item["action"] = "已完成"
        items.append(item)
    return {"items": items, "more": len(rows) > 30}


@router.get("/{ticket_id}")
def detail(
    ticket_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    data = ticket_detail(conn, ticket_id)
    if not data:
        raise HTTPException(status_code=404, detail="工单不存在")
    if not has_perm(staff, "ticket.confirm_result"):
        hide_confirmation(data)
    return data


@router.post("/{ticket_id}/accept")
def accept(
    ticket_id: int,
    payload: AcceptIn,
    background: BackgroundTasks,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("ticket.dispatch")),
):
    t = _get_ticket(conn, ticket_id)
    if t["status"] != "pending":
        raise HTTPException(status_code=400, detail="该工单已被受理")
    assignee_id = payload.assignee_id or (staff["id"] if has_role(staff, "engineer") else None)
    ts = now()
    conn.execute(
        "UPDATE tickets SET status='accepted', dispatcher_id=?, assignee_id=?,"
        " accepted_at=?, updated_at=? WHERE id=?",
        (staff["id"], assignee_id, ts, ts, ticket_id),
    )
    add_log(conn, ticket_id, staff_actor(staff), "受理工单")
    if assignee_id:
        name = conn.execute("SELECT name FROM staff WHERE id=?", (assignee_id,)).fetchone()
        add_log(conn, ticket_id, staff_actor(staff), "指派处理人", name["name"] if name else "")
    conn.commit()
    if assignee_id:
        background.add_task(mailer.send_assigned, ticket_id)
    return {"ok": True, "status": "accepted", "status_text": "已受理"}


@router.post("/{ticket_id}/assign")
def assign(
    ticket_id: int,
    payload: AcceptIn,
    background: BackgroundTasks,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("ticket.dispatch")),
):
    if not payload.assignee_id:
        raise HTTPException(status_code=400, detail="请选择处理人")
    t = _get_ticket(conn, ticket_id)
    if t["status"] in ("confirmed", "cancelled"):
        raise HTTPException(status_code=400, detail="工单已结束，无法改派")
    row = conn.execute(
        "SELECT id, name, role FROM staff WHERE id = ? AND active = 1",
        (payload.assignee_id,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="处理人不存在")
    ts = now()
    new_status = "accepted" if t["status"] == "pending" else t["status"]
    result = conn.execute(
        "UPDATE tickets SET assignee_id = ?, status = ?, dispatcher_id = COALESCE(dispatcher_id, ?),"
        " accepted_at = COALESCE(accepted_at, ?), updated_at = ? WHERE id = ? AND status=?",
        (row["id"], new_status, staff["id"], ts, ts, ticket_id, t["status"]),
    )
    if result.rowcount != 1:
        raise HTTPException(409, "工单状态已变更，请刷新")
    conn.execute(
        "UPDATE transfers SET status = 'cancelled', resolved_at = ?"
        " WHERE ticket_id = ? AND status = 'pending'",
        (ts, ticket_id),
    )
    add_log(conn, ticket_id, staff_actor(staff), "改派处理人", row["name"])
    conn.commit()
    background.add_task(mailer.send_assigned, ticket_id)
    return {"ok": True, "assignee_id": row["id"], "assignee_name": row["name"]}


@router.post("/{ticket_id}/start")
def start(
    ticket_id: int,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    t = _get_ticket(conn, ticket_id)
    _check_can_handle(t, staff)
    if t["status"] not in ("accepted", "processing"):
        raise HTTPException(status_code=400, detail="当前状态不能开始处理")
    ts = now()
    conn.execute(
        "UPDATE tickets SET status='processing', started_at=COALESCE(started_at, ?),"
        " updated_at=?, assignee_id=COALESCE(assignee_id, ?) WHERE id=?",
        (ts, ts, staff["id"], ticket_id),
    )
    add_log(conn, ticket_id, staff_actor(staff), "开始上门处理")
    conn.commit()
    return {"ok": True, "status": "processing", "status_text": "处理中"}


@router.post("/{ticket_id}/finish")
def finish(
    ticket_id: int,
    payload: FinishIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    t = _get_ticket(conn, ticket_id)
    _check_can_handle(t, staff)
    if t["status"] not in ("accepted", "processing"):
        raise HTTPException(status_code=400, detail="当前状态不能提交处理结果")
    if not payload.solve_note.strip():
        raise HTTPException(status_code=400, detail="请填写处理说明")

    # 汇总同物资领用总量校验库存，避免多行同物资扣成负库存
    qty_by_mat = {}
    for use in payload.materials:
        if use.qty <= 0:
            raise HTTPException(status_code=400, detail="物资数量必须大于 0")
        qty_by_mat[use.material_id] = qty_by_mat.get(use.material_id, 0) + float(use.qty)
    for mat_id, total_qty in qty_by_mat.items():
        mat = conn.execute(
            "SELECT * FROM materials WHERE id = ? AND active = 1", (mat_id,)
        ).fetchone()
        if not mat:
            raise HTTPException(status_code=400, detail="物资不存在或已停用")
        if mat["stock"] < total_qty:
            raise HTTPException(
                status_code=400,
                detail=f"物资「{mat['name']}」库存不足（现有 {mat['stock']}{mat['unit']}）",
            )

    solve_photo_urls = []
    for item in (payload.solve_photos or [])[:MAX_SELF_PHOTOS]:
        s = (item or "").strip()
        if not s:
            continue
        try:
            if s.startswith("data:image/"):
                solve_photo_urls.append(save_data_url(s))
            else:
                solve_photo_urls.append(validate_media_url(s, "image"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    extra_mats = []
    for ex in (payload.extra_materials or []):
        name = (ex.name or "").strip()
        if not name:
            continue
        if ex.qty <= 0:
            raise HTTPException(status_code=400, detail=f"库外物资「{name}」数量必须大于 0")
        extra_mats.append({
            "material_name": name[:80],
            "spec": (ex.spec or "").strip()[:80],
            "unit": (ex.unit or "").strip()[:20] or "个",
            "qty": float(ex.qty),
            "is_external": True,
        })

    ts = now()
    for use in payload.materials:
        mat = conn.execute(
            "SELECT * FROM materials WHERE id = ?", (use.material_id,)
        ).fetchone()
        before = mat["stock"]
        after = before - use.qty
        conn.execute(
            "UPDATE materials SET stock = ?, updated_at = ? WHERE id = ?",
            (after, ts, mat["id"]),
        )
        conn.execute(
            "INSERT INTO stock_logs(material_id, kind, qty, before_stock, after_stock,"
            " ticket_id, operator, note, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                mat["id"], "out", use.qty, before, after, ticket_id,
                staff["name"], f"工单 {t['code']} 维修领用", ts,
            ),
        )
        conn.execute(
            "INSERT INTO ticket_materials(ticket_id, material_id, material_name, spec,"
            " unit, qty, created_at) VALUES(?,?,?,?,?,?,?)",
            (
                ticket_id, mat["id"], mat["name"], mat["spec"], mat["unit"], use.qty, ts,
            ),
        )

    final_fault_type = (payload.final_fault_type or "").strip()[:50]
    conn.execute(
        "UPDATE tickets SET status='pending_confirm', final_fault_type=?, fault_cause=?, solve_note=?,"
        " solve_photos=?, extra_materials=?, finished_at=?, updated_at=?,"
        " assignee_id=COALESCE(assignee_id, ?) WHERE id=?",
        (
            final_fault_type,
            payload.fault_cause.strip(),
            payload.solve_note.strip(),
            json.dumps(solve_photo_urls, ensure_ascii=False),
            json.dumps(extra_mats, ensure_ascii=False),
            ts, ts, staff["id"], ticket_id,
        ),
    )
    used_parts = [
        f"{m['material_name']}×{m['qty']}" for m in conn.execute(
            "SELECT material_name, qty FROM ticket_materials WHERE ticket_id=?", (ticket_id,)
        )
    ]
    used_parts += [f"{m['material_name']}×{m['qty']}（库外）" for m in extra_mats]
    used = "、".join(used_parts)
    log_parts = [payload.solve_note.strip()]
    if final_fault_type and final_fault_type != t["fault_type"]:
        log_parts.append(f"最终故障类型：{final_fault_type}")
    if used:
        log_parts.append(f"领用物资：{used}")
    add_log(conn, ticket_id, staff_actor(staff), "提交处理结果", "；".join(log_parts))
    conn.commit()
    return {"ok": True, "status": "pending_confirm", "status_text": "待确认"}


@router.post("/{ticket_id}/confirm")
def confirm_staff_ticket(
    ticket_id: int,
    payload: ConfirmIn,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(current_staff),
):
    t = _get_ticket(conn, ticket_id)
    source = t["source"]
    if source not in ("self", "phone") or not has_perm(staff, f"ticket.{source}_confirm"):
        raise HTTPException(status_code=403, detail="无权确认该来源的工单")
    if t["status"] == "confirmed":
        raise HTTPException(status_code=400, detail="该工单已确认")
    if t["status"] != "pending_confirm":
        raise HTTPException(status_code=400, detail="工单尚未处理完成，暂不能确认")

    signature = (payload.signature or "").strip()
    if signature:
        if not signature.startswith("data:image/png;base64,"):
            raise HTTPException(status_code=400, detail="签名格式不正确，请重新签名")
        if len(signature) > 600_000:
            raise HTTPException(status_code=400, detail="签名图片过大，请重签")

    rating = max(1, min(5, int(payload.rating)))
    comment = (payload.comment or "").strip()
    ts = now()
    result = conn.execute(
        "UPDATE tickets SET status='confirmed', confirm_at=?, rating=?,"
        " confirm_comment=?, signature=?, updated_at=? WHERE id=? AND status='pending_confirm' ",
        (ts, rating, comment, signature, ts, ticket_id),
    )
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail="工单状态已变更，请刷新")
    label = "自主报障" if source == "self" else "电话报障"
    note = f"满意度 {rating} 星" + (f"；{comment}" if comment else "")
    add_log(conn, ticket_id, staff_actor(staff), f"后台确认完成（{label}）", note)
    conn.commit()
    return {"ok": True, "status": "confirmed", "status_text": "已完成"}


@router.post("/{ticket_id}/close")
def close(
    ticket_id: int,
    payload: dict,
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("ticket.dispatch")),
):
    t = _get_ticket(conn, ticket_id)
    if t["status"] in ("confirmed", "cancelled"):
        raise HTTPException(status_code=400, detail="工单已结束")
    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="请填写关闭原因")
    ts = now()
    result = conn.execute(
        "UPDATE tickets SET status='cancelled', solve_note=?, updated_at=? WHERE id=? AND status=?",
        (reason, ts, ticket_id, t["status"]),
    )
    if result.rowcount != 1:
        raise HTTPException(409, "工单状态已变更，请刷新")
    add_log(conn, ticket_id, staff_actor(staff), "关闭工单", reason)
    conn.commit()
    return {"ok": True}
