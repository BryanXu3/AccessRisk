"""Fictional staffing decisions. Job owners specify duties separately from IAM assignments."""

from __future__ import annotations


def post(key, duty, region, start, end):
    return {"id": key, "duty": duty, "region": region, "start": start, "end": end}


def source(key, role, scope, via, mode, start, end):
    return {
        "id": key,
        "role": role,
        "scope": scope,
        "via": via,
        "mode": mode,
        "start": start,
        "end": end,
    }


def request(subject, horizon, posts, sources, template):
    return {
        "subject": subject,
        "horizon": horizon,
        "verified": True,
        "posts": posts,
        "sources": sources,
        "template": template,
    }


def _rotation(subject, mode, end):
    return request(
        subject,
        10,
        [post("D1", "submit", "east", 0, 3), post("D2", "verify", "east", 3, 10)],
        [
            source("G1", "maker", "east", "group", mode, -40, end),
            source("G2", "checker", "east", "direct", "candidate", 0, 10),
        ],
        ["G2"],
    )


def cases():
    """Return clean inputs for every call, including both sides of a control change."""
    return [
        {
            "id": "handover",
            "title": "跨区调岗，旧工单还要交接四天",
            "department": "客户服务部",
            "from_job": "华东订单客服",
            "to_job": "华南客户核验",
            "story": (
                "新岗要核对华南订单和客户等级。华东只留四天查单，旧组还带明文和导出。"
                "两天后派单组自动失效，交接负责人需核实剩下的查单路径。"
            ),
            "request": request(
                "P101",
                14,
                [post("D1", "track", "east", 0, 4), post("D2", "identity", "south", 0, 14)],
                [
                    source("G1", "order_admin", "east", "group", "held", -180, 90),
                    source("G2", "orders", "east", "direct", "held", -9, 8),
                    source("G3", "orders", "east", "group", "fixed", -7, 2),
                    source("G4", "service", "south", "group", "candidate", 0, 14),
                    source("G5", "orders", "south", "direct", "candidate", 0, 14),
                    source("G6", "contacts", "south", "direct", "candidate", 0, 14),
                ],
                ["G4"],
            ),
        },
        {
            "id": "support",
            "title": "临时支援，明文回拨只开一天",
            "department": "客户运营部",
            "from_job": "西区订单客服",
            "to_job": "兼任回拨专员",
            "story": (
                "本职查单贯穿十天。第三天支援一天回拨，需查看手机号原文并核对身份。"
                "客户数据负责人确认工单范围，排班结束即复查两项能力。"
            ),
            "request": request(
                "P102",
                10,
                [post("D1", "track", "west", 0, 10), post("D2", "recall", "west", 2, 3)],
                [
                    source("G1", "orders", "west", "group", "held", -90, 60),
                    source("G2", "callback", "west", "direct", "candidate", 0, 10),
                ],
                ["G2"],
            ),
        },
        {
            "id": "rotation",
            "title": "经办转复核，切换顺序影响双人控制",
            "department": "资金结算部",
            "from_job": "华东付款经办",
            "to_job": "华东付款复核",
            "story": (
                "前三天仍要发起付款，第四天起只做复核。两岗都要对账。"
                "资金主管与权限管理员应共同确认切换时点，避免经办与复核短时并存。"
            ),
            "request": _rotation("P201", "held", 20),
        },
        {
            "id": "blocked",
            "title": "固定组晚退两天，复核需另派人",
            "department": "资金结算部",
            "from_job": "华东付款经办",
            "to_job": "华东付款复核",
            "story": (
                "第四天就要复核，经办组却到第六天才退出。本次无权调整该组。"
                "请组负责人确认提前退组，或由资金主管安排另一人先复核两天。"
            ),
            "request": _rotation("P202", "fixed", 5),
        },
        {
            "id": "backup",
            "title": "年结备岗，两轮复核之间回到日常对账",
            "department": "资金结算部",
            "from_job": "华北对账专员",
            "to_job": "兼任年结复核",
            "story": (
                "两轮年结复核之间有四天只需对账。第一次复核尚未交班，原复核授权就会到期。"
                "即使平时很少操作，仍要按会计主管排班补齐当日的缺口。"
            ),
            "request": request(
                "P203",
                10,
                [
                    post("D1", "settle", "north", 0, 10),
                    post("D2", "close", "north", 0, 3),
                    post("D3", "close", "north", 7, 10),
                ],
                [
                    source("G1", "settle", "north", "group", "fixed", -365, 90),
                    source("G2", "checker", "north", "direct", "held", -20, 2),
                    source("G3", "checker", "north", "direct", "candidate", 0, 10),
                ],
                ["G3"],
            ),
        },
        {
            "id": "choice",
            "title": "跨区审计，同样能查却多办一次授权",
            "department": "内部审计部",
            "from_job": "区域审计员",
            "to_job": "四区抽检专员",
            "story": (
                "一周内抽查四区操作记录。跨区审计组两天后解散，四区各自的只读授权能覆盖整周。"
                "先加一个组看似省事，两天后仍需逐区申请，合计多一次变更。"
            ),
            "request": request(
                "P301",
                7,
                [post("D1", "nation", "south", 0, 7)],
                [
                    source("G1", "audit", "all", "group", "candidate", 0, 2),
                    source("G2", "audit", "east", "direct", "candidate", 0, 7),
                    source("G3", "audit", "south", "direct", "candidate", 0, 7),
                    source("G4", "audit", "west", "direct", "candidate", 0, 7),
                    source("G5", "audit", "north", "direct", "candidate", 0, 7),
                ],
                ["G1"],
            ),
        },
        {
            "id": "gap",
            "title": "排班缺两天，先核实职责",
            "department": "经营分析部",
            "from_job": "华南分析师",
            "to_job": "华东分析师",
            "story": (
                "华南交接记录只到第三天，华东排班从第六天起生效。"
                "请两地主管核实中间两天由谁值守，不能据此建议撤空权限。"
            ),
            "request": request(
                "P401",
                10,
                [post("D1", "summary", "south", 0, 3), post("D2", "summary", "east", 5, 10)],
                [
                    source("G1", "board", "south", "group", "held", -30, 10),
                    source("G2", "board", "east", "direct", "candidate", 5, 10),
                ],
                ["G2"],
            ),
        },
    ]
