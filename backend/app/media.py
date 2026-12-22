"""报障现场照片：保存 base64 图片到 data/uploads。"""
import base64
import re
import uuid
from datetime import datetime
from pathlib import Path

from .db import DATA_DIR

UPLOAD_DIR = DATA_DIR / "uploads"
MAX_BYTES = 2 * 1024 * 1024
MAX_PHOTOS = 3
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_SELF_PHOTOS = 6
MAX_VIDEOS = 2
DATA_URL_RE = re.compile(r"^data:image/(jpeg|jpg|png|webp);base64,(.+)$", re.S)
IMAGE_MIME_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}
VIDEO_MIME_EXT = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "video/x-m4v": "m4v",
}
IMAGE_EXTS = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".webp": "webp", ".gif": "gif"}
VIDEO_EXTS = {".mp4": "mp4", ".webm": "webm", ".mov": "mov", ".m4v": "m4v"}


def detect_media_type(content_type: str, filename: str) -> tuple[str, str]:
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime in IMAGE_MIME_EXT:
        return "image", IMAGE_MIME_EXT[mime]
    if mime in VIDEO_MIME_EXT:
        return "video", VIDEO_MIME_EXT[mime]
    if mime in ("", "application/octet-stream"):
        ext = Path(filename or "").suffix.lower()
        if ext in IMAGE_EXTS:
            return "image", IMAGE_EXTS[ext]
        if ext in VIDEO_EXTS:
            return "video", VIDEO_EXTS[ext]
    raise ValueError("仅支持上传 JPG/PNG/WebP/GIF 图片或 MP4/WebM/MOV 视频")


def save_media_bytes(raw: bytes, content_type: str, filename: str) -> dict:
    kind, ext = detect_media_type(content_type, filename)
    if not raw:
        raise ValueError("文件内容为空")
    limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
    if len(raw) > limit:
        label = "图片" if kind == "image" else "视频"
        mb = limit // (1024 * 1024)
        raise ValueError(f"单个{label}不能超过 {mb}MB")
    month = datetime.now().strftime("%Y%m")
    folder = UPLOAD_DIR / month
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(raw)
    return {"url": f"/uploads/{month}/{name}", "kind": kind, "size": len(raw)}


def validate_media_url(url: str, kind: str) -> str:
    clean = (url or "").strip()
    if not clean.startswith("/uploads/") or ".." in clean:
        raise ValueError("附件路径无效")
    ext = Path(clean).suffix.lower()
    allowed = IMAGE_EXTS if kind == "image" else VIDEO_EXTS
    if ext not in allowed:
        label = "图片" if kind == "image" else "视频"
        raise ValueError(f"{label}文件类型无效")
    return clean


def save_data_url(data_url: str) -> str:
    """保存图片，返回可访问的相对路径；格式不合法时抛 ValueError。"""
    match = DATA_URL_RE.match((data_url or "").strip())
    if not match:
        raise ValueError("图片格式不支持，请上传 JPG/PNG")
    ext = "jpg" if match.group(1) in ("jpeg", "jpg") else match.group(1)
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception:
        raise ValueError("图片数据损坏")
    if len(raw) > MAX_BYTES:
        raise ValueError("单张照片不能超过 2MB")
    month = datetime.now().strftime("%Y%m")
    folder = UPLOAD_DIR / month
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(raw)
    return f"/uploads/{month}/{name}"
