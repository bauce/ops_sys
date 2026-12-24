"""运维周报 / 月报统计。"""
import json
import sqlite3
from datetime import date, datetime, timedelta
from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter

from ..db import get_db, get_setting
from ..security import has_perm, require_permissions
from ..tickets_common import STATUS_TEXT

router = APIRouter(prefix="/api/staff/reports", tags=["reports"])


def _range(period: str, anchor: str):
    try:
        d = datetime.strptime(anchor, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        d = date.today()
    if period == "month":
        start = d.replace(day=1)
        if start.month == 12:
            nxt = start.replace(year=start.year + 1, month=1, day=1)
        else:
            nxt = start.replace(month=start.month + 1, day=1)
        end = nxt - timedelta(days=1)
    else:
        start = d - timedelta(days=d.weekday())
        end = start + timedelta(days=6)
    return start, end


@router.get("/summary")
def summary(
    period: str = "week",
    anchor: str = "",
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("report.view")),
):
    period = "month" if period == "month" else "week"
    start, end = _range(period, anchor)
    s, e = start.isoformat(), end.isoformat()
    base = "substr(t.created_at,1,10) BETWEEN ? AND ?"

    def scalar(sql, params=()):
        row = conn.execute(sql, params).fetchone()
        return row[0] if row else 0

    def _hours_between(start_ts, end_ts):
        if not start_ts or not end_ts:
            return None
        try:
            t0 = datetime.strptime(str(start_ts)[:19], "%Y-%m-%d %H:%M:%S")
            t1 = datetime.strptime(str(end_ts)[:19], "%Y-%m-%d %H:%M:%S")
            return (t1 - t0).total_seconds() / 3600.0
        except (TypeError, ValueError):
            return None

    created_total = scalar(f"SELECT COUNT(*) FROM tickets t WHERE {base}", (s, e))
    confirmed_total = scalar(
        "SELECT COUNT(*) FROM tickets t WHERE t.status='confirmed'"
        " AND substr(t.confirm_at,1,10) BETWEEN ? AND ?",
        (s, e),
    )
    cancelled_total = scalar(f"SELECT COUNT(*) FROM tickets t WHERE {base} AND t.status='cancelled'", (s, e))
    time_rows = conn.execute(
        f"SELECT t.created_at, t.accepted_at, t.finished_at FROM tickets t WHERE {base}",
        (s, e),
    ).fetchall()
    resp_list = [h for r in time_rows if (h := _hours_between(r["created_at"], r["accepted_at"])) is not None]
    repair_list = [h for r in time_rows if (h := _hours_between(r["created_at"], r["finished_at"])) is not None]
    avg_response = (sum(resp_list) / len(resp_list)) if resp_list else 0
    avg_repair = (sum(repair_list) / len(repair_list)) if repair_list else 0
    rating = conn.execute(
        "SELECT AVG(rating), COUNT(rating) FROM tickets t WHERE t.status='confirmed'"
        " AND substr(t.confirm_at,1,10) BETWEEN ? AND ?",
        (s, e),
    ).fetchone()

    status_counts = [
        {"status": r["status"], "count": r["c"]}
        for r in conn.execute(
            f"SELECT t.status, COUNT(*) c FROM tickets t WHERE {base} GROUP BY t.status"
            " ORDER BY c DESC",
            (s, e),
        )
    ]
    faults = [
        {"name": r["fault_type"], "count": r["c"]}
        for r in conn.execute(
            f"SELECT COALESCE(NULLIF(t.final_fault_type, ''), t.fault_type) AS fault_type, COUNT(*) c"
            f" FROM tickets t WHERE {base}"
            " GROUP BY COALESCE(NULLIF(t.final_fault_type, ''), t.fault_type)"
            " ORDER BY c DESC LIMIT 8",
            (s, e),
        )
    ]

    eng_map = {}
    for r in conn.execute(
        f"""SELECT COALESCE(t.assignee_id, t.archived_assignee_id) AS assignee_id,
                   COALESCE(st.name, t.archived_assignee) AS name, t.status, t.created_at, t.finished_at
            FROM tickets t LEFT JOIN staff st ON st.id = t.assignee_id
            WHERE {base} AND (st.id IS NOT NULL OR t.archived_assignee_id IS NOT NULL)""",
        (s, e),
    ):
        bucket = eng_map.setdefault(
            r["assignee_id"],
            {"name": r["name"], "assigned": 0, "done": 0, "hours": []},
        )
        bucket["assigned"] += 1
        if r["status"] == "confirmed":
            bucket["done"] += 1
        h = _hours_between(r["created_at"], r["finished_at"])
        if h is not None:
            bucket["hours"].append(h)
    engineers = [
        {
            "name": v["name"],
            "assigned": v["assigned"],
            "done": v["done"],
            "avg_hours": round(sum(v["hours"]) / len(v["hours"]), 1) if v["hours"] else 0,
        }
        for v in sorted(eng_map.values(), key=lambda x: x["assigned"], reverse=True)
    ]

    rooms = [
        {
            "location": r["location"],
            "importance": r["importance"] or "普通",
            "count": r["c"],
        }
        for r in conn.execute(
            f"""SELECT t.location, MAX(r.importance) AS importance, COUNT(*) c
                FROM tickets t LEFT JOIN rooms r ON r.id = t.room_id
                WHERE {base} GROUP BY t.location ORDER BY c DESC LIMIT 8""",
            (s, e),
        )
    ]

    stock_mats = [
        {
            "name": r["material_name"],
            "unit": r["unit"] or "",
            "qty": r["qty"],
            "tickets": r["tickets"],
            "cost": round(float(r["cost"] or 0), 2),
            "is_external": False,
        }
        for r in conn.execute(
            """SELECT tm.material_name, tm.unit, SUM(tm.qty) qty, COUNT(DISTINCT tm.ticket_id) tickets,
                      SUM(tm.qty * COALESCE(m.unit_price, tm.archived_unit_price, 0)) cost
               FROM (SELECT ticket_id, material_id, material_name, unit, qty, NULL AS archived_unit_price FROM ticket_materials
                     UNION ALL SELECT ticket_id, NULL AS material_id, material_name, unit, qty, unit_price AS archived_unit_price FROM archived_ticket_materials) tm
               JOIN tickets t ON t.id = tm.ticket_id
               LEFT JOIN materials m ON m.id = tm.material_id
               WHERE t.status='confirmed' AND substr(t.confirm_at,1,10) BETWEEN ? AND ?
               GROUP BY tm.material_name, tm.unit ORDER BY qty DESC LIMIT 20""",
            (s, e),
        )
    ]
    material_cost = round(sum(item["cost"] for item in stock_mats), 2)

    # 汇总库外物资使用情况
    ext_map = {}
    ext_rows = conn.execute(
        "SELECT id, extra_materials FROM tickets"
        " WHERE status='confirmed' AND substr(confirm_at,1,10) BETWEEN ? AND ?"
        " AND extra_materials IS NOT NULL AND extra_materials != '' AND extra_materials != '[]'",
        (s, e),
    ).fetchall()
    for er in ext_rows:
        try:
            items = json.loads(er["extra_materials"] or "[]")
            if not isinstance(items, list):
                continue
        except (TypeError, ValueError):
            continue
        seen_for_ticket = set()
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("material_name") or it.get("name") or "").strip()
            if not name:
                continue
            unit = str(it.get("unit") or "个").strip()
            try:
                qty = float(it.get("qty") or 0)
            except (TypeError, ValueError):
                qty = 0
            key = (name, unit)
            bucket = ext_map.setdefault(
                key, {"name": name, "unit": unit, "qty": 0.0, "tickets": 0, "cost": 0.0, "is_external": True}
            )
            bucket["qty"] = round(bucket["qty"] + qty, 4)
            if key not in seen_for_ticket:
                seen_for_ticket.add(key)
                bucket["tickets"] += 1
    extra_materials = sorted(ext_map.values(), key=lambda x: x["qty"], reverse=True)
    materials = stock_mats[:8] + extra_materials[:8]

    # 每日趋势（合并为 2 次聚合查询）
    created_by_day = {
        r["d"]: r["c"]
        for r in conn.execute(
            "SELECT substr(created_at,1,10) AS d, COUNT(*) AS c FROM tickets"
            " WHERE substr(created_at,1,10) BETWEEN ? AND ? GROUP BY substr(created_at,1,10)",
            (s, e),
        )
    }
    done_by_day = {
        r["d"]: r["c"]
        for r in conn.execute(
            "SELECT substr(confirm_at,1,10) AS d, COUNT(*) AS c FROM tickets"
            " WHERE status='confirmed' AND substr(confirm_at,1,10) BETWEEN ? AND ?"
            " GROUP BY substr(confirm_at,1,10)",
            (s, e),
        )
    }
    trend = []
    day = start
    while day <= end:
        ds = day.isoformat()
        trend.append({
            "date": ds,
            "created": int(created_by_day.get(ds, 0)),
            "done": int(done_by_day.get(ds, 0)),
        })
        day += timedelta(days=1)

    try:
        sla_pending_minutes = max(1, int(get_setting(conn, "sla_pending_minutes", "15")))
    except ValueError:
        sla_pending_minutes = 15
    cutoff = (datetime.now() - timedelta(minutes=sla_pending_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    overdue_pending = scalar(
        "SELECT COUNT(*) FROM tickets t WHERE t.status='pending'"
        " AND t.created_at < ?",
        (cutoff,),
    )
    open_total = scalar(
        "SELECT COUNT(*) FROM tickets t WHERE t.status IN"
        " ('pending','accepted','processing','pending_confirm')"
    )

    return {
        "period": period,
        "start": s,
        "end": e,
        "label": f"{s} ~ {e}",
        "summary": {
            "created": created_total,
            "confirmed": confirmed_total,
            "cancelled": cancelled_total,
            "avg_response_hours": round(avg_response, 1),
            "avg_repair_hours": round(avg_repair, 1),
            "avg_rating": round(rating[0] or 0, 1) if has_perm(staff, "ticket.confirm_result") else None,
            "rating_count": rating[1] if has_perm(staff, "ticket.confirm_result") else None,
            "overdue_pending": overdue_pending,
            "sla_pending_minutes": sla_pending_minutes,
            "open_total": open_total,
            "material_cost": material_cost,
        },
        "status": status_counts,
        "faults": faults,
        "engineers": engineers,
        "rooms": rooms,
        "materials": materials,
        "extra_materials": extra_materials,
        "trend": trend,
    }


def _safe_append(sheet, row_values):
    cells = []
    for value in row_values:
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = "s"
        cells.append(cell)
    sheet.append(cells)


@router.get("/export.xlsx")
def export_report(
    period: str = "week",
    anchor: str = "",
    conn: sqlite3.Connection = Depends(get_db),
    staff: dict = Depends(require_permissions("report.view")),
):
    data = summary(period=period, anchor=anchor, conn=conn, staff=staff)
    s = data["summary"]
    book = Workbook(write_only=True)

    # Sheet 1: 概览与趋势
    ws1 = book.create_sheet("概览与趋势")
    for i in range(1, 5):
        ws1.column_dimensions[get_column_letter(i)].width = 22
    _safe_append(ws1, ["统计周期", data["label"], "报表类型", "月报" if data["period"] == "month" else "周报"])
    _safe_append(ws1, ["指标", "数值"])
    _safe_append(ws1, ["新增工单", s["created"]])
    _safe_append(ws1, ["已完成", s["confirmed"]])
    _safe_append(ws1, ["已取消", s["cancelled"]])
    _safe_append(ws1, ["平均响应(小时)", s["avg_response_hours"]])
    _safe_append(ws1, ["平均修复(小时)", s["avg_repair_hours"]])
    if s["avg_rating"] is not None:
        _safe_append(ws1, ["服务评分", s["avg_rating"]])
        _safe_append(ws1, ["评价条数", s["rating_count"]])
    _safe_append(ws1, [f"超时未受理(>{s['sla_pending_minutes']}分钟)", s["overdue_pending"]])
    _safe_append(ws1, ["未结单总数", s["open_total"]])
    _safe_append(ws1, ["库内耗材估算费用(元)", s["material_cost"]])
    _safe_append(ws1, [])
    _safe_append(ws1, ["日期", "新增工单", "已完成工单"])
    for item in data["trend"]:
        _safe_append(ws1, [item["date"], item["created"], item["done"]])

    # Sheet 2: 故障与房间
    ws2 = book.create_sheet("故障与房间")
    for i in range(1, 5):
        ws2.column_dimensions[get_column_letter(i)].width = 24
    _safe_append(ws2, ["工单状态", "数量"])
    for row in data["status"]:
        _safe_append(ws2, [STATUS_TEXT.get(row["status"], row["status"]), row["count"]])
    _safe_append(ws2, [])
    _safe_append(ws2, ["故障类型", "数量"])
    for row in data["faults"]:
        _safe_append(ws2, [row["name"], row["count"]])
    _safe_append(ws2, [])
    _safe_append(ws2, ["报障房间", "重要等级", "报障次数"])
    for row in data["rooms"]:
        _safe_append(ws2, [row["location"], row["importance"], row["count"]])

    # Sheet 3: 工程师工作量
    ws3 = book.create_sheet("工程师工作量")
    for i in range(1, 5):
        ws3.column_dimensions[get_column_letter(i)].width = 18
    _safe_append(ws3, ["工程师", "接单数", "完成数", "平均修复(小时)"])
    for row in data["engineers"]:
        _safe_append(ws3, [row["name"], row["assigned"], row["done"], row["avg_hours"]])

    # Sheet 4: 物资领用与成本
    ws4 = book.create_sheet("物资领用与成本")
    for i in range(1, 7):
        ws4.column_dimensions[get_column_letter(i)].width = 20
    _safe_append(ws4, ["物资名称", "来源", "领用数量", "单位", "关联工单", "估算费用(元)"])
    for row in data["materials"]:
        _safe_append(ws4, [
            row["name"],
            "库外临时" if row.get("is_external") else "库内台账",
            row["qty"],
            row["unit"],
            row["tickets"],
            row.get("cost", 0),
        ])

    buf = BytesIO()
    book.save(buf)
    title = f"运维{'月报' if data['period'] == 'month' else '周报'}-{data['start']}"
    return Response(
        buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(title + ".xlsx"),
            "Cache-Control": "private, no-store",
        },
    )
