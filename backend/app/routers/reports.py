"""运维周报 / 月报统计。"""
import sqlite3
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends

from ..db import get_db
from ..security import has_perm, require_permissions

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

    materials = [
        {"name": r["material_name"], "unit": r["unit"] or "", "qty": r["qty"], "tickets": r["tickets"]}
        for r in conn.execute(
            """SELECT tm.material_name, tm.unit, SUM(tm.qty) qty, COUNT(DISTINCT tm.ticket_id) tickets
               FROM (SELECT ticket_id, material_name, unit, qty FROM ticket_materials
                     UNION ALL SELECT ticket_id, material_name, unit, qty FROM archived_ticket_materials) tm
               JOIN tickets t ON t.id = tm.ticket_id
               WHERE t.status='confirmed' AND substr(t.confirm_at,1,10) BETWEEN ? AND ?
               GROUP BY tm.material_name, tm.unit ORDER BY qty DESC LIMIT 8""",
            (s, e),
        )
    ]

    # 每日趋势
    trend = []
    day = start
    while day <= end:
        ds = day.isoformat()
        created = scalar(
            "SELECT COUNT(*) FROM tickets t WHERE substr(t.created_at,1,10) = ?", (ds,)
        )
        done = scalar(
            "SELECT COUNT(*) FROM tickets t WHERE t.status='confirmed'"
            " AND substr(t.confirm_at,1,10) = ?", (ds,)
        )
        trend.append({"date": ds, "created": created, "done": done})
        day += timedelta(days=1)

    cutoff = (datetime.now() - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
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
            "open_total": open_total,
        },
        "status": status_counts,
        "faults": faults,
        "engineers": engineers,
        "rooms": rooms,
        "materials": materials,
        "trend": trend,
    }
