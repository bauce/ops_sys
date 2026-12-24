"""请求/响应数据结构。"""
from typing import List, Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str = ""


class TicketCreateIn(BaseModel):
    qr: str = ""
    room_id: Optional[int] = None
    device: str = Field(..., min_length=1, max_length=100)
    fault_type: str = Field(..., min_length=1, max_length=50)
    description: str = ""
    contact_name: str = Field(..., min_length=1, max_length=50)
    contact_phone: str = Field(..., min_length=5, max_length=20)
    expect_time: str = ""
    photos: List[str] = []


class ConfirmIn(BaseModel):
    rating: int = 5
    comment: str = ""
    signature: str = ""


class AcceptIn(BaseModel):
    assignee_id: Optional[int] = None


class MaterialUse(BaseModel):
    material_id: int
    qty: float = 1


class ExtraMaterialUse(BaseModel):
    name: str
    spec: str = ""
    unit: str = "个"
    qty: float = 1


class FinishIn(BaseModel):
    final_fault_type: str = ""
    fault_cause: str = ""
    solve_note: str = ""
    solve_photos: List[str] = []
    materials: List[MaterialUse] = []
    extra_materials: List[ExtraMaterialUse] = []


class RoomIn(BaseModel):
    building: str
    floor: str
    room_no: str
    name: str = ""
    note: str = ""
    importance: str = "普通"
    active: int = 1


class CategoryIn(BaseModel):
    name: str
    prefix: str
    sort: int = 0


class DictIn(BaseModel):
    name: str
    sort: int = 0


class MaterialIn(BaseModel):
    code: Optional[str] = None
    name: str
    category: str = ""
    category_id: Optional[int] = None
    spec: str = ""
    unit: str = "个"
    measure_mode: str = "quantity"
    stock: float = 0
    warn_stock: float = 0
    location: str = ""
    unit_price: float = 0
    remark: str = ""


class MaterialUpdate(BaseModel):
    name: Optional[str] = None
    measure_mode: Optional[str] = None
    category: Optional[str] = None
    category_id: Optional[int] = None
    spec: Optional[str] = None
    unit: Optional[str] = None
    warn_stock: Optional[float] = None
    location: Optional[str] = None
    unit_price: Optional[float] = None
    remark: Optional[str] = None
    active: Optional[int] = None


class StockIn(BaseModel):
    qty: float
    note: str = ""
    ticket_id: Optional[int] = None


class StockAdjustIn(BaseModel):
    target_stock: float
    note: str = ""


class RejectIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=300)


class ChangePasswordIn(BaseModel):
    old_password: str = ""
    new_password: str = Field(..., min_length=6, max_length=128)


class ImportIn(BaseModel):
    content: str
    filename: str = ""


class StaffIn(BaseModel):
    username: str
    name: str
    role: str = "engineer"
    roles: List[str] = []
    role_ids: List[int] = []
    phone: str = ""
    email: str = ""
    password: str


class EmailConfigIn(BaseModel):
    smtp_host: str = ""
    smtp_port: str = "587"
    smtp_secure: str = "starttls"
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    mail_from_name: str = "信息化运维系统"
    mail_enabled: int = 0


class EmailTestIn(BaseModel):
    to: str = ""


class ManualTicketIn(BaseModel):
    room_id: Optional[int] = None
    location_text: str = ""
    device: str
    fault_type: str
    description: str = ""
    contact_name: str
    contact_phone: str
    expect_time: str = ""
    assignee_id: Optional[int] = None


class SelfTicketIn(BaseModel):
    room_id: Optional[int] = None
    location_text: str = ""
    asset_id: Optional[int] = None
    device: str = ""
    fault_type: str = "其他"
    description: str = ""
    contact_name: str = ""
    contact_phone: str = ""
    reporter_staff_id: Optional[int] = None
    expect_time: str = ""
    photos: List[str] = []
    videos: List[str] = []
    assignee_id: Optional[int] = None
