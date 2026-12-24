"""按提交处理结果的时间，自动完成超时未确认的扫码报障。"""
import asyncio
import logging
import time
from contextlib import closing
from datetime import datetime, timedelta

from starlette.concurrency import run_in_threadpool

from .db import connect, get_setting
from .media import cleanup_orphan_uploads
from .tickets_common import add_log

NOTICE = "报障人员未及时确认，已由系统自动确认完成"
SETTING = "auto_confirm_hours"
DEFAULT_HOURS = 72
MAX_HOURS = 8760
BATCH_SIZE = 200
logger = logging.getLogger(__name__)


def timeout_hours(conn):
    return int(get_setting(conn, SETTING, str(DEFAULT_HOURS)))


def confirm_due(current=None):
    with closing(connect()) as conn:
        hours = timeout_hours(conn)
        if not 0 < hours <= MAX_HOURS:
            return 0
        current = current or datetime.now()
        cutoff = (current - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        ts = current.strftime("%Y-%m-%d %H:%M:%S")
        rows = conn.execute(
            "SELECT id, solve_note, finished_at FROM tickets "
            "WHERE status='pending_confirm' AND source='qr' AND finished_at<>'' AND finished_at<=? "
            "ORDER BY finished_at, id LIMIT ?", (cutoff, BATCH_SIZE),
        ).fetchall()
        completed = 0
        for row in rows:
            original = row["solve_note"] or ""
            note = original + ("\n" if original else "") + NOTICE
            result = conn.execute(
                "UPDATE tickets SET status='confirmed', confirm_at=?, updated_at=?, solve_note=?, rating=NULL "
                "WHERE id=? AND status='pending_confirm' AND source='qr' AND finished_at=?",
                (ts, ts, note, row["id"], row["finished_at"]),
            )
            if result.rowcount == 1:
                add_log(conn, row["id"], "系统", "超时自动结单", NOTICE)
                completed += 1
        conn.commit()
        return completed


def _cleanup_uploads_job():
    with closing(connect()) as conn:
        return cleanup_orphan_uploads(conn)


async def run_auto_confirm(stop: asyncio.Event):
    last_cleanup = 0.0
    while not stop.is_set():
        try:
            if await run_in_threadpool(confirm_due) == BATCH_SIZE:
                continue
        except Exception:
            logger.exception("检查超时待确认工单失败，下一分钟重试")
        now_ts = time.monotonic()
        if last_cleanup == 0.0 or now_ts - last_cleanup >= 86400:
            last_cleanup = now_ts
            try:
                removed = await run_in_threadpool(_cleanup_uploads_job)
                if removed:
                    logger.info("已清理 %s 个孤儿上传文件", removed)
            except Exception:
                logger.exception("清理孤儿上传文件失败，将在下次周期重试")
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass
