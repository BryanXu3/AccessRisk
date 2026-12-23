"""Versioned synthetic HR, IAM and activity records for the governance lab.

A policy is a separate record, never inferred from a person's current or requested roles.
All day offsets use [start, end) from AS_OF. Negative values describe the observed past.
"""

from __future__ import annotations

from datetime import date, timedelta

AS_OF = date(2026, 12, 13)
REGIONS = {"east": "华东", "south": "华南", "west": "西区", "north": "华北"}
CONFLICTS = {("pay_submit", "pay_approve")}

# Each field set was recorded by a duty owner before expanding the system's current role catalog.
# Adding a column to a system view must not silently extend an employee's approved data boundary.
PERMITTED_FIELDS = {
    "order_lookup": "order_masked:order_id region phone state case_status service",
    "phone_plain": "customer:customer_id phone",
    "order_export": "order_export_file:order_id region phone amount_minor",
    "order_summary": "order_summary_board:region order_count gross_minor",
    "cash_reconcile": "reconciliation:order_id region due_minor paid_minor delta_minor account_tail",
    "pay_submit": "payment:order_id bank_account paid_minor",
    "pay_approve": "payment:payment_id bank_account paid_minor stage",
    "contact_masked": "customer_masked:customer_id region phone tier",
    "contact_export": "customer_export_file:customer_id region phone email",
    "audit_view": "audit_event:actor_key action_code time_bucket outcome",
}


def day(offset: int) -> str:
    return (AS_OF + timedelta(days=offset)).isoformat()


def role(title: str, actions: str = "", parents: str = "") -> dict:
    return {"title": title, "actions": actions.split(), "includes": parents.split()}


ROLES = {
    "orders": role("订单只读", "order_lookup"),
    "contacts": role("客户核对", "contact_masked"),
    "board": role("经营看板", "order_summary"),
    "service": role("客服综合岗", parents="orders contacts board"),
    "order_admin": role("订单管理", "order_export phone_plain", "orders board"),
    "callback": role("客户回拨", "phone_plain", "contacts"),
    "customer_ops": role("客户运营", "contact_export", "contacts"),
    "settle": role("对账专员", "cash_reconcile"),
    "maker": role("付款经办", "pay_submit", "settle"),
    "checker": role("付款复核", "pay_approve", "settle"),
    "audit": role("审计只读", "audit_view"),
    "legacy": role("旧版报表下载", "legacy_export"),
}


def duty(
    title: str,
    purpose: str,
    needs: str,
    optional: str = "",
    *,
    days: int = 30,
    exception: str = "",
    cycle: int = 90,
    nationwide: bool = False,
) -> dict:
    return {
        "title": title,
        "purpose": purpose,
        "needs": needs.split(),
        "optional": optional.split(),
        "days": days,
        "exception": exception,
        "cycle": cycle,
        "nationwide": nationwide,
    }


DUTIES = {
    "track": duty(
        "订单进度核对",
        "按本区售后工单核对状态与客户尾号，工单结束后复核。",
        "order_lookup",
        "order_summary",
    ),
    "identity": duty(
        "工单与身份联查",
        "按本区工单比对订单状态和客户等级，可选看板不属于本次必需项。",
        "order_lookup contact_masked",
        "order_summary",
    ),
    "summary": duty("经营概览", "只需要本区订单量和交易汇总。", "order_summary", days=60),
    "submit": duty("资金支付录入", "负责本区对账和付款发起。", "cash_reconcile pay_submit"),
    "verify": duty(
        "独立复核任务",
        "复核本区收款信息，不能兼任同一地区付款发起人。",
        "pay_approve cash_reconcile",
        "pay_submit",
        days=7,
    ),
    "close": duty(
        "年结复核备岗",
        "按年结排班复核本区付款，需保留备岗到年结完成。",
        "cash_reconcile pay_approve",
        days=45,
        cycle=365,
        exception="年结备岗",
    ),
    "nation": duty(
        "跨区审计抽检",
        "抽检四区功能调用记录，不申请业务明细。",
        "audit_view",
        days=7,
        nationwide=True,
    ),
    "settle": duty("资金差额核对", "只按本区核对账目差额与账户尾号。", "cash_reconcile"),
    "outbound": duty(
        "联络清单交付",
        "按已批准的本区对接清单导出联络字段，禁止附带查询权限。",
        "contact_export",
        days=2,
    ),
    "recall": duty(
        "临时客户回拨",
        "按本区授权回拨并核对身份，授权次日失效。",
        "phone_plain contact_masked",
        days=1,
    ),
    "ended": duty("关系已终止", "离职后不再有在职业务职责。", "", days=0),
}


def grant(
    role_id: str, path: str = "直接授权", *, scope: str = "home", start: int = -150, end: int = 120
) -> dict:
    return {"role": role_id, "path": path, "scope": scope, "start": start, "end": end}


def person(
    name: str,
    dept: str,
    job: str,
    region: str,
    duty_id: str,
    grants: list,
    *,
    login: dict | None = None,
    uses: tuple = (),
    gap: str = "",
    status: str = "active",
    context: str = "",
    tenure: int = 270,
) -> dict:
    return {
        "name": name,
        "department": dept,
        "job": job,
        "region": region,
        "duty": duty_id,
        "grants": grants,
        "login": login or {},
        "uses": uses,
        "gap": gap,
        "status": status,
        "context": context,
        "tenure": tenure,
    }


def service(
    name: str, grants: list, *, duty_id: str = "track", region: str = "east", **kwargs
) -> dict:
    return person(name, "客户服务部", "订单客服", region, duty_id, grants, **kwargs)


PEOPLE = {
    "E101": service(
        "林澄",
        [grant("board", "华东看板组", start=-4)],
        login={"bi": 1},
        uses=(("order_summary", 1),),
        context="新员工申请复制师傅的全区订单管理权限。",
        tenure=5,
    ),
    "E102": service("周叶", [], duty_id="identity", context="需要同时核对订单状态与客户等级。"),
    "E103": service(
        "许安",
        [grant("order_admin", "历史客服组")],
        login={"oms": 1, "bi": 3, "crm": 120},
        uses=(
            ("order_lookup", 1),
            ("order_summary", 3),
            ("order_export", 119),
            ("phone_plain", 120),
        ),
        context="前一天仍在系统里查订单，导出与原文访问却已长期闲置。",
    ),
    "E104": service(
        "宋乔",
        [grant("orders"), grant("orders", "华东派单组")],
        login={"oms": 2},
        uses=(("order_lookup", 2),),
        context="同一权限既来自个人授权，也来自组。",
    ),
    "E105": service(
        "唐羽",
        [grant("order_admin")],
        login={"oms": 2, "crm": 2},
        uses=(("order_lookup", 2), ("phone_plain", 2), ("order_export", 3)),
        context="近期实际使用了职责外的明文与下载功能，需要核实用途。",
    ),
    "E106": service(
        "沈遥",
        [grant("order_admin", "华东老客服组")],
        login={"oms": 1, "bi": 10},
        uses=(("order_lookup", 1),),
        gap="oms",
        context="订单服务只剩近 20 天操作日志，不能断言 90 天未导出。",
    ),
    "E107": service(
        "谢真",
        [grant("order_admin")],
        login={"oms": 1},
        uses=(("order_lookup", 1), ("order_export", 5, "denied")),
        context="有失败的导出尝试，成功使用和失败尝试须分开。",
    ),
    "E108": service(
        "孟宁",
        [grant("order_admin", "旧岗权限组", scope="east"), grant("orders", "华南派单组", start=-7)],
        region="south",
        status="moved",
        login={"oms": 1},
        uses=(("order_lookup", 1), ("order_export", 35, "success", "east")),
        context="七天前从华东调往华南，旧组尚未退出。",
    ),
    "E109": service(
        "戴清",
        [grant("orders", start=-180, end=0), grant("order_admin")],
        duty_id="ended",
        status="left",
        login={"oms": 8},
        uses=(("order_lookup", 8),),
        context="人事关系已终止，直接授权仍有残留。",
    ),
    "E110": service(
        "顾楚",
        [grant("order_admin", "华东老客服组")],
        login={"oms": 1},
        uses=(("order_lookup", 1),),
        context="历史批量开通遗留了非必要的导出能力。",
    ),
    "E111": service(
        "何星",
        [grant("order_admin")],
        login={"oms": 1},
        uses=(("order_lookup", 1),),
        context="旧模板和当前职责不一致。",
    ),
    "E112": service(
        "夏尔",
        [grant("orders", end=3)],
        login={"oms": 1},
        uses=(("order_lookup", 1),),
        context="现有授权还有三天到期，工单需持续三十天。",
    ),
    "E201": person(
        "陆屿",
        "资金结算部",
        "业务经办",
        "east",
        "verify",
        [grant("maker", "结算操作组")],
        login={"finance": 2},
        uses=(("cash_reconcile", 2), ("pay_submit", 4)),
        context="经办人申请同一区域的复核岗，存在双人控制冲突。",
    ),
    "E202": person(
        "徐岚",
        "资金结算部",
        "年结备岗",
        "north",
        "close",
        [grant("checker", end=45, start=-371)],
        login={"finance": 173},
        uses=(("pay_approve", 173), ("cash_reconcile", 173)),
        tenure=450,
        context="低频的年结备岗已进入下一轮排班。",
    ),
    "E203": person(
        "高帆",
        "资金结算部",
        "对账专员",
        "east",
        "settle",
        [grant("settle")],
        login={"finance": 128},
        uses=(("cash_reconcile", 128),),
        context="超过复核阈值，仍在岗，先请主管复核是否需要常驻访问。",
    ),
    "E301": person(
        "陆禾",
        "经营分析部",
        "区域分析师",
        "south",
        "summary",
        [grant("board"), grant("legacy", "报表迁移组")],
        login={"bi": 1},
        uses=(("order_summary", 1),),
        gap="legacy",
        context="历史导出掩码尚未核实，字段来源有缺口。",
    ),
    "E302": person(
        "严川",
        "内部审计部",
        "审计专员",
        "west",
        "nation",
        [],
        context="获批抽查四区审计轨迹，限时七天，无需业务原文。",
        tenure=6,
    ),
    "E401": person(
        "孔言",
        "客户运营部",
        "渠道运营",
        "east",
        "outbound",
        [],
        context="只允许交付本区清单，系统当前角色还附带客户查询。",
    ),
    "E402": person(
        "齐木",
        "客户运营部",
        "回拨专员",
        "west",
        "recall",
        [],
        context="高敏操作即使范围合适，仍需独立的数据负责人复核。",
    ),
    "E403": person(
        "冉苏",
        "客户运营部",
        "渠道运营",
        "north",
        "outbound",
        [grant("customer_ops", start=-16, end=1)],
        login={"crm": 1},
        uses=(("contact_export", 1),),
        context="授权尚存，导出有记录，还需说明附带查询的必要性。",
    ),
}


# Separating application and inventory scenarios lets a single employee have both work streams.
REQUESTS = {
    "wide": ("E101", "按师傅的权限开通", ["order_admin"], "all", 180),
    "bundle": ("E102", "一个角色一定更小吗", ["service"], "home", 30),
    "overlap": ("E104", "重复申请同一项能力", ["orders"], "home", 30),
    "new-region": ("E108", "调岗后申请新区域", ["orders"], "home", 30),
    "renew": ("E112", "现有权限先到期", ["orders"], "home", 30),
    "conflict": ("E201", "付款发起与复核冲突", ["checker"], "home", 7),
    "old": ("E301", "失效掩码与缺失元数据", ["legacy"], "home", 30),
    "audit": ("E302", "有依据的跨区授权", ["audit"], "all", 7),
    "split": ("E401", "无匹配的最小角色", ["customer_ops"], "home", 2),
    "sensitive": ("E402", "限时回拨与数据负责人", ["callback"], "home", 1),
    "leaver": ("E109", "离职身份重新申请", ["orders"], "home", 10),
}
REVIEWS = {
    "unused": ("E103", "登录频繁，导出闲置", [1]),
    "duplicate": ("E104", "撤掉一条路径还有权限吗", [1]),
    "active-extra": ("E105", "近期操作与当前职责不符", [1]),
    "gap": ("E106", "缺日志能判断闲置吗", [1]),
    "denied": ("E107", "失败请求不能算成功使用", [1]),
    "transfer": ("E108", "调岗后的旧区域残留", [1]),
    "departed": ("E109", "离职后的残留授权", [2]),
    "seasonal": ("E202", "年结备岗低频例外", [1]),
    "dormant": ("E203", "长期闲置的在岗职责", [1]),
    "blind": ("E301", "旧报表的未知字段", [2]),
    "shared": ("E403", "导出必要，附带查询多余", [1]),
}


def defaults() -> dict[str, dict]:
    result = {}
    for key, (subject, title, roles, scope, days) in REQUESTS.items():
        result[key] = {
            "title": title,
            "input": {
                "mode": "request",
                "subject": subject,
                "roles": roles,
                "scope": scope,
                "days": days,
                "remove": [],
            },
        }
    for key, (subject, title, indexes) in REVIEWS.items():
        result[key] = {
            "title": title,
            "input": {
                "mode": "inventory",
                "subject": subject,
                "roles": [],
                "scope": "home",
                "days": 0,
                "remove": [f"{subject}-G{n}" for n in indexes],
            },
        }
    return result
