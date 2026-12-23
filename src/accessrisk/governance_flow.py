"""Isolated, scripted separation-of-duties exercise. Only simulation receipts are writable."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from copy import deepcopy

from .enterprise_fixture import DUTIES
from .governance import digest, review

MODES = {
    "normal": "正常复核与重复提交",
    "self": "申请人尝试自批",
    "shared": "同一人兼任两级复核",
    "changed": "复核后员工调岗",
    "expired": "任务期已过",
}


def _steps(record: dict) -> list:
    subjects = [record["input"]["subject"], "主管 01", "数据负责人 02", "执行复核"]
    return [
        {"stage": name, "actor": actor}
        for name, actor in zip(
            ("提交", "直属主管", "数据负责人", "执行前核对"), subjects, strict=True
        )
    ]


class ReceiptBook:
    """The server supplies the reviewer assignments. These local identities have no login rights."""

    def __init__(self, con: sqlite3.Connection, record: dict):
        self.con = con
        self.record = record
        self.steps = _steps(record)
        con.executescript("""
            CREATE TABLE review (position INTEGER PRIMARY KEY, actor TEXT UNIQUE, reference TEXT);
            CREATE TABLE simulation (reference TEXT PRIMARY KEY, payload TEXT NOT NULL);
        """)

    def advance(self, position: int, actor: str, live: dict, *, elapsed: int = 0) -> str:
        reference = self.record["evidence"]
        if type(position) is not int or position not in range(len(self.steps)):
            raise ValueError("Unknown simulation stage")
        if type(elapsed) is not int or elapsed < 0:
            raise ValueError("Invalid simulation time")
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")
            if self.record["decision"]["code"] not in {"ready", "sensitive"}:
                return "blocked"
            if self.record["input"]["mode"] != "request":
                return "blocked"
            if actor != self.steps[position]["actor"]:
                return "identity"
            if elapsed >= self.record["input"]["days"]:
                return "expired"
            try:
                fresh = review(live, self.record["input"])
            except (ValueError, KeyError, TypeError):
                return "stale"
            if fresh["evidence"] != reference or digest(fresh) != digest(self.record):
                return "stale"
            count = self.con.execute("SELECT count(*) FROM review").fetchone()[0]
            if position < count:
                return "duplicate"
            if position != count:
                return "sequence"
            self.con.execute("INSERT INTO review VALUES (?,?,?)", (position, actor, reference))
            if position == len(self.steps) - 1:
                self.con.execute("INSERT INTO simulation VALUES (?,?)", (reference, "dry_run"))
                return "receipt"
            return "recorded"


REASONS = {
    "blocked": "申请未通过范围检查，不进入审批链。",
    "identity": "当前身份不具备独立复核资格，链路停止。",
    "expired": "有效期已结束，原申请不能继续。",
    "stale": "岗位或证据发生变化，旧结论作废，需重新评估。",
    "sequence": "前一环节尚未完成。",
    "recorded": "已记录模拟意见。",
    "receipt": "产生一条模拟回执，未调用任何授权系统。",
    "duplicate": "已处理相同请求，保留原回执，未重复写入。",
}


def simulate(company: dict, selection: dict, evidence: str, scenario: str) -> dict:
    if type(scenario) is not str or scenario not in MODES:
        raise ValueError("Unknown workflow")
    record = review(company, selection)
    if record["evidence"] != evidence:
        raise ValueError("Selection or evidence has changed. Review it again.")
    events = []
    with closing(sqlite3.connect(":memory:")) as con:
        book = ReceiptBook(con, record)
        live = deepcopy(company)
        for position, step in enumerate(book.steps):
            actor = step["actor"]
            elapsed = 0
            if scenario == "self" and position == 1:
                actor = selection["subject"]
            if scenario == "shared" and position == 2:
                actor = book.steps[1]["actor"]
            if position == 3:
                if scenario == "changed":
                    subject = live["people"][selection["subject"]]
                    subject["region"] = "south" if subject["region"] != "south" else "west"
                    subject["status"] = "moved"
                if scenario == "expired":
                    elapsed = selection["days"]
            code = book.advance(position, actor, live, elapsed=elapsed)
            events.append({**step, "actor": actor, "code": code, "detail": REASONS[code]})
            if code == "receipt":
                repeat = book.advance(position, actor, live, elapsed=elapsed)
                events.append(
                    {
                        "stage": "相同请求重交",
                        "actor": actor,
                        "code": repeat,
                        "detail": REASONS[repeat],
                    }
                )
            if code != "recorded":
                break
        receipts = con.execute("SELECT count(*) FROM simulation").fetchone()[0]
    return {
        "scenario": scenario,
        "title": MODES[scenario],
        "events": events,
        "receipts": receipts,
        "evidence": evidence,
        "dry_run": True,
    }


def workbench_snapshot() -> dict:
    """Include replayable, content-bound examples even when opened directly as a file."""
    from .governance import snapshot

    data = snapshot()
    data["flows"] = {}
    data["alternatives"] = {}
    data["scenarios"] = MODES
    for item in data["cases"].values():
        record = item["report"]
        params = record["input"]
        if params["mode"] != "request":
            continue
        options = record["facts"]["solution"]["plans"]
        if (
            record["decision"]["code"] in ("narrow", "missing", "realign", "substitute")
            and options
            and options[0]["roles"]
        ):
            plan = options[0]
            params = {
                **params,
                "roles": plan["roles"],
                "scope": plan["scope"],
                "days": DUTIES[data["company"]["people"][params["subject"]]["duty"]]["days"],
            }
            other = review(data["company"], params)
            data["alternatives"][record["evidence"]] = other
            record = other
        if record["decision"]["code"] in ("ready", "sensitive"):
            evidence = record["evidence"]
            data["flows"][evidence] = {
                scenario: simulate(data["company"], params, evidence, scenario)
                for scenario in MODES
            }
    return data
