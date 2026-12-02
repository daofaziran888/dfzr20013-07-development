"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import build, resource

# build 含固定路径 /api/build/zone-board，必须排在动态资源路由之前。
ROUTERS = [build, resource]
