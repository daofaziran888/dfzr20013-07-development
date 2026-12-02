"""布置工程领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DecorationService(BaseModuleService):
    MODULE = "decoration"
    ENTITY = "布置方案"
    OPERATION_TERM = "确认搭建"
    ACTION_HOLD = None
    LIST_FIELDS = ["设计效果", "材料清单", "设备件号", "搭建日期", "验收情况", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["设计效果", "材料清单", "搭建日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认搭建": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
