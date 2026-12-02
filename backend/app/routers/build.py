"""搭建调度专用接口：分区承载看板，供场地面审核对实际放行区域与余量。"""
from __future__ import annotations

from fastapi import APIRouter

from app.services import service_for

router = APIRouter(prefix="/api/build", tags=["搭建承载调度"])

permit_service = service_for("build_permit")


@router.get("/zone-board")
def zone_board() -> dict:
    """按布置分区汇总生效承载、已占用重量、可放行余量和排队/在场设备。"""
    return permit_service.zone_board()
