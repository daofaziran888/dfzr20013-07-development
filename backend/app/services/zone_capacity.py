"""搭建承载复核领域服务。

场地方按布置分区维护可核验的承载能力：复核记录生效后成为该分区当前
放行依据，旧许可保留当时版本、区域与重量，历史结果仍可查。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def to_weight(value: Any) -> float | None:
    """把登记表里的重量解析成数值；非法或缺失返回 None。"""
    if value is None or value == "":
        return None
    try:
        weight = float(value)
    except (TypeError, ValueError):
        return None
    return weight if weight >= 0 else None


def bump_version(version: Any) -> str:
    """同一分区再次复核时自动递增小版本号。"""
    text = str(version or "v0").strip()
    if text.startswith("v") and text[1:].isdigit():
        return f"v{int(text[1:]) + 1}"
    return "v2"


class ZoneCapacityService(BaseModuleService):
    MODULE = "zone_capacity"
    ENTITY = "承载复核"
    OPERATION_TERM = "生效复核"
    LIST_FIELDS = [
        "场地分区", "复核版本", "承载上限", "核定依据", "生效日期",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["场地分区", "承载上限", "生效日期"]
    STATUS_ORDER = ["草稿", "待复核", "已确认", "已撤回"]
    ACTION_RULES = {"提交复核": "待复核", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def effective_zone(self, zone: str) -> dict[str, Any] | None:
        """返回分区当前生效（已确认且版本最新）的承载复核。"""
        matches = [
            row for row in store.rows(self.MODULE)
            if row.get("场地分区") == zone and row.get("status") == "已确认"
        ]
        if not matches:
            return None
        return max(matches, key=lambda row: str(row.get("复核版本") or ""))

    def effective_limit(self, zone: str) -> float | None:
        zone_row = self.effective_zone(zone)
        if zone_row is None:
            return None
        return to_weight(zone_row.get("承载上限"))

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        if to_weight(values.get("承载上限")) is None:
            return None, ["承载上限"]
        rows = store.rows(self.MODULE)
        zone = str(values.get("场地分区")).strip()
        current = self.effective_zone(zone)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # 同分区续核时版本号自动接续，保证新许可始终能对应到可核验版本。
        entry["复核版本"] = (
            str(values.get("复核版本")).strip()
            if str(values.get("复核版本") or "").strip()
            else bump_version(current.get("复核版本") if current else "v0")
        )
        entry["承载上限"] = to_weight(entry["承载上限"])
        entry["生效版本"] = current.get("复核版本") if current else entry["复核版本"]
        entry["status"] = "待复核"
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "生效复核":
            if entry.get("status") == "已确认":
                return None, "该承载复核已经生效，无需重复生效"
            if to_weight(entry.get("承载上限")) is None:
                return None, "承载上限不是有效数值，无法生效"
            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            # 生效后当前放行能力即切换到本版本；旧版本记录保留可查。
            entry["生效版本"] = entry["复核版本"]
            return entry, f"{entry['场地分区']}承载复核{entry['复核版本']}已生效，放行上限调整为{entry['承载上限']}公斤"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"
