"""搭建入场许可领域服务。

场地方凭布置分区许可决定搭建班组当天可在哪个分区进场：
- 放行必须按分区当前生效的承载复核计算，已入场（含尚未验收）和已验收
  设备的重量都持续占用分区承载，撤场后才释放；
- 同一设备件号只允许存在一份有效许可，换组交接复用原记录，既不会重复
  计重，也不会同时给两个班组进场资格；
- 超出分区承载的请求保留在改排队列，不占承载，改到有余量的分区后再放行。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.zone_capacity import ZoneCapacityService, to_weight
from app.store import store

# 已进场但未验收、已验收但未撤场的设备都持续占用分区承载。
OCCUPYING_STATUSES = {"已入场", "已验收"}
# 仍在排队、尚未占承载的状态。
WAITING_STATUSES = {"待复核", "待改排"}


class BuildPermitService(BaseModuleService):
    MODULE = "build_permit"
    ENTITY = "入场许可"
    OPERATION_TERM = "放行进场"
    LIST_FIELDS = [
        "设备件号", "设备名称", "设备重量", "搭建分区", "搭建班组", "材料来源",
        "核定重量", "核定区域", "核定版本",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["设备件号", "设备名称", "设备重量", "搭建分区", "搭建班组"]
    STATUS_ORDER = ["待复核", "待改排", "已入场", "已验收", "已撤回"]
    ACTION_RULES = {
        "放行进场": "已入场",
        "验收设备": "已验收",
        "撤场拆除": "已撤回",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤场拆除", "撤回记录"]

    def __init__(self) -> None:
        self.capacity = ZoneCapacityService()

    # ---- 读取辅助 --------------------------------------------------------

    def _known_zones(self) -> set[str]:
        return {
            str(row.get("场地分区"))
            for row in store.rows("zone_capacity")
            if row.get("场地分区")
        }

    def _active_permit(self, part_no: str) -> dict[str, Any] | None:
        """同一设备件号当前有效的许可（已撤回的不占号）。"""
        return next(
            (
                row for row in store.rows(self.MODULE)
                if str(row.get("设备件号")) == part_no
                and row.get("status") != "已撤回"
            ),
            None,
        )

    def zone_usage(self, zone: str) -> float:
        """分区当前被占用承载：已入场未验收与已验收未撤场设备合计。"""
        return sum(
            to_weight(row.get("核定重量")) or to_weight(row.get("设备重量")) or 0.0
            for row in store.rows(self.MODULE)
            if row.get("搭建分区") == zone and row.get("status") in OCCUPYING_STATUSES
        )

    def zone_board(self) -> dict[str, Any]:
        """场地面审看板：按分区给出生效承载、占用、余量和排队设备。"""
        zones: list[dict[str, Any]] = []
        for zone in sorted(self._known_zones()):
            effective = self.capacity.effective_zone(zone)
            limit = to_weight(effective.get("承载上限")) if effective else None
            occupied = self.zone_usage(zone)
            permits = [
                row for row in store.rows(self.MODULE)
                if row.get("搭建分区") == zone and row.get("status") != "已撤回"
            ]
            waiting = []
            for row in permits:
                if row.get("status") not in WAITING_STATUSES:
                    continue
                weight = to_weight(row.get("设备重量")) or 0.0
                waiting.append({
                    "id": row["id"],
                    "设备件号": row.get("设备件号"),
                    "设备名称": row.get("设备名称"),
                    "设备重量": weight,
                    "搭建班组": row.get("搭建班组"),
                    "status": row.get("status"),
                    "当前能否放行": limit is not None and occupied + weight <= limit,
                })
            zones.append({
                "场地分区": zone,
                "生效版本": effective.get("复核版本") if effective else None,
                "承载上限": limit,
                "已占用承载": occupied,
                "剩余可放行": None if limit is None else limit - occupied,
                "在场设备": [
                    {
                        "id": row["id"],
                        "设备件号": row.get("设备件号"),
                        "设备名称": row.get("设备名称"),
                        "占用重量": to_weight(row.get("核定重量"))
                        or to_weight(row.get("设备重量")) or 0.0,
                        "搭建班组": row.get("搭建班组"),
                        "核定版本": row.get("核定版本"),
                        "status": row.get("status"),
                    }
                    for row in permits if row.get("status") in OCCUPYING_STATUSES
                ],
                "等候进场": waiting,
            })
        return {"模块": self.MODULE, "分区": zones}

    # ---- 登记 ------------------------------------------------------------

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        weight = to_weight(values.get("设备重量"))
        if weight is None:
            return None, ["设备重量"]
        part_no = str(values.get("设备件号")).strip()
        duplicate = self._active_permit(part_no)
        if duplicate is not None:
            # 一件设备只能有一份有效许可，重发入场确认走原记录，不另加重量。
            return None, [f"设备件号{part_no}已存在有效许可（{self.ENTITY}{duplicate['id']}），不得重复登记"]
        zone = str(values.get("搭建分区")).strip()
        if zone not in self._known_zones():
            return None, [f"分区「{zone}」没有承载复核记录，无法关联布置分区许可"]
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["设备件号"] = part_no
        entry["搭建分区"] = zone
        entry["设备重量"] = weight
        # 尚未放行时不写核定结果，放行时再按当时生效的复核版本盖章。
        entry["核定重量"] = None
        entry["核定区域"] = None
        entry["核定版本"] = None
        entry["status"] = "待复核"
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    # ---- 动作 ------------------------------------------------------------

    def _run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "放行进场":
            return self._admit(entry)
        if action == "改排区域":
            return self._rezone(entry, str(remark or "").strip())
        if action == "换组交接":
            return self._handover(entry, str(remark or "").strip())
        if action == "验收设备":
            return self._accept(entry)
        if action == "撤场拆除":
            return self._remove(entry)
        if action == "撤回记录":
            if entry.get("status") in OCCUPYING_STATUSES:
                return None, "设备已在场，请走撤场拆除释放分区承载"
            entry["status"] = "已撤回"
            entry["pending"] = False
            entry["abnormal"] = True
            return entry, f"{self.ENTITY}已撤回"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _admit(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") in OCCUPYING_STATUSES:
            return None, f"设备{entry.get('设备件号')}已在{entry.get('搭建分区')}进场，不得重复放行"
        if entry.get("status") == "已撤回":
            return None, "许可已撤回，不能放行，请重新登记"
        zone = str(entry.get("搭建分区"))
        effective = self.capacity.effective_zone(zone)
        if effective is None:
            return None, f"分区「{zone}」没有生效的承载复核，无可核验区域能力，不能放行"
        limit = to_weight(effective.get("承载上限"))
        weight = to_weight(entry.get("设备重量")) or 0.0
        occupied = self.zone_usage(zone)
        if limit is None or occupied + weight > limit:
            # 留待改排：不切换为已入场、不占承载，给出实际还能放行的重量。
            remaining = None if limit is None else limit - occupied
            entry["status"] = "待改排"
            entry["pending"] = True
            return None, (
                f"分区「{zone}」按{effective.get('复核版本')}承载上限{limit}公斤，"
                f"已占用{occupied}公斤、仅剩{remaining}公斤，"
                f"设备{entry.get('设备件号')}重{weight}公斤超出承载，留待改排"
            )
        # 以可核验的区域能力盖章：记录当时版本、区域与实际计重。
        entry["核定重量"] = weight
        entry["核定区域"] = zone
        entry["核定版本"] = effective.get("复核版本")
        entry["搭建分区"] = zone
        entry["status"] = "已入场"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, (
            f"设备{entry.get('设备件号')}已放行进入{zone}（{effective.get('复核版本')}），"
            f"本次{weight}公斤，分区累计{occupied + weight}/{limit}公斤"
        )

    def _rezone(self, entry: dict[str, Any], target: str) -> tuple[dict[str, Any] | None, str]:
        if not target:
            return None, "改排区域需要在备注中给出目标分区"
        if target not in self._known_zones():
            return None, f"分区「{target}」没有承载复核记录，不能改排"
        if entry.get("status") in OCCUPYING_STATUSES:
            return None, "设备已在场，须先撤场拆除才能改排分区"
        if entry.get("status") == "已撤回":
            return None, "许可已撤回，不能改排"
        old_zone = entry.get("搭建分区")
        entry["搭建分区"] = target
        # 改排后回到放行队列，按新分区的生效承载重新核验，原核定盖章作废。
        entry["核定重量"] = None
        entry["核定区域"] = None
        entry["核定版本"] = None
        entry["status"] = "待复核"
        entry["pending"] = True
        return entry, f"设备{entry.get('设备件号')}已由{old_zone}改排到{target}，等待重新放行"

    def _handover(self, entry: dict[str, Any], new_crew: str) -> tuple[dict[str, Any] | None, str]:
        if not new_crew:
            return None, "换组交接需要在备注中给出接手班组"
        if entry.get("status") != "待搬运":
            return None, "只有待搬运的物料允许换组交接"
        old_crew = entry.get("搭建班组")
        # 复用原许可记录：件号与重量不变，班组替换，旧班组同步失去进场资格。
        entry["搭建班组"] = new_crew
        entry["status"] = "待复核"
        entry["pending"] = True
        entry.setdefault("交接记录", []).append(
            {"原班组": old_crew, "接手班组": new_crew}
        )
        return entry, (
            f"设备{entry.get('设备件号')}由{old_crew}交接给{new_crew}，"
            "沿用原入场确认，不重复计重、不另发进场资格"
        )

    def _accept(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "已入场":
            return None, "只有已入场待验收的设备可以验收"
        entry["status"] = "已验收"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, f"设备{entry.get('设备件号')}已验收，重量仍占用{entry.get('搭建分区')}承载直至撤场"

    def _remove(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") not in OCCUPYING_STATUSES:
            return None, "设备尚未进场，无需撤场"
        zone = entry.get("搭建分区")
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = True
        return entry, f"设备{entry.get('设备件号')}已从{zone}撤场，占用承载已释放"
