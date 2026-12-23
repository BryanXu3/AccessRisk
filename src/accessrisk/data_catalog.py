"""Inspect declared data assets and compile a repeatable schema and exposure baseline."""

import argparse
import csv
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import duckdb

from .iam_sample import COLUMNS as IAM_RAW_COLUMNS
from .queue_workspace import QueueSelectionError, QueueUnavailable, QueueWorkspace

CATALOG_PATH = Path("runs/data-map-v1/catalog.json")
CONTRACT = "access-risk-catalog-v1"
CERT_SOURCE = "https://doi.org/10.1184/R1/12841247.v1"
IAM_SOURCE = "https://doi.org/10.5281/zenodo.22871318"
LANL_SOURCE = "https://doi.org/10.11578/1160076"
EVENT_FIELDS = ("event_id", "timestamp", "source", "action", "actor", "target", "object")
RAW_IDENTITY = {
    "ip",
    "geo_ip",
    "geo_country",
    "geo_city",
    "session",
    "filename",
    "content",
    "os_family",
    "os_variant",
    "os_version",
    "browser_family",
    "browser_version",
    "is_mobile",
}
EVALUATION_LABELS = {"label", "incident_id", "scenario"}


@dataclass(frozen=True)
class Asset:
    id: str
    title: str
    path: str
    owner: str
    layer: str
    description: str
    fields: tuple[str, ...]
    table: str | None = None
    upstream: tuple[str, ...] = ()
    activity: str = ""
    source: str = ""


_CERT_OWNER = "项目 · CERT 接入与评估"
_IAM_OWNER = "项目 · IAM 证据治理"
_LOGON_COLUMNS = ("id", "date", "user", "pc", "activity")
_DAY_COLUMNS = ("day", "account")
_COUNT_COLUMNS = (
    "logon_count",
    "logon_hosts",
    "file_count",
    "file_hosts",
    "connect_count",
    "connect_hosts",
)
_EVIDENCE_COLUMNS = tuple(
    f"{source}_{position}_id"
    for source in ("logon", "file", "connect")
    for position in ("first", "last")
)
_IAM_DB = "runs/iam-map-v1/map.duckdb"
ASSETS = (
    Asset(
        "cert.logon",
        "CERT 登录源",
        "data/raw/logon.csv",
        _CERT_OWNER,
        "source",
        "公开语料的用户登录与注销元数据。",
        _LOGON_COLUMNS,
        source=CERT_SOURCE,
    ),
    Asset(
        "cert.device",
        "CERT 设备源",
        "data/raw/device.csv",
        _CERT_OWNER,
        "source",
        "可移动设备连接与断开。",
        _LOGON_COLUMNS,
        source=CERT_SOURCE,
    ),
    Asset(
        "cert.file",
        "CERT 文件源",
        "data/raw/file.csv",
        _CERT_OWNER,
        "source",
        "原始路径和内容留在源文件。调查服务读取必要事件元数据。",
        ("id", "date", "user", "pc", "filename", "content"),
        source=CERT_SOURCE,
    ),
    Asset(
        "cert.answers",
        "CERT 答案包",
        "data/raw/answers.tar.bz2",
        _CERT_OWNER,
        "evaluation",
        "发布方提供的合成场景标签，用于离线评估。",
        (),
        source=CERT_SOURCE,
    ),
    Asset(
        "cert.day",
        "账号日特征",
        "data/staged_device/user_day.parquet",
        _CERT_OWNER,
        "derived",
        "按账号日聚合登录、文件与设备计数。标注列仅用于离线评估。",
        (*_DAY_COLUMNS, "label", *_COUNT_COLUMNS, "has_baseline_events"),
        upstream=("cert.logon", "cert.device", "cert.file", "cert.answers"),
        activity="accessrisk.device",
    ),
    Asset(
        "cert.references",
        "原事件引用",
        "data/staged_device/evidence.parquet",
        _CERT_OWNER,
        "derived",
        "保存各源首末事件引用，便于回查源文件。",
        (*_DAY_COLUMNS, *_EVIDENCE_COLUMNS),
        upstream=("cert.logon", "cert.device", "cert.file"),
        activity="accessrisk.device",
    ),
    Asset(
        "cert.labels",
        "评估案例索引",
        "data/staged_device/evaluation.parquet",
        _CERT_OWNER,
        "evaluation",
        "用于计算去重命中案例的离线标签。",
        (*_DAY_COLUMNS, "scenario", "incident_id"),
        upstream=("cert.logon", "cert.device", "cert.file", "cert.answers"),
        activity="accessrisk.device",
    ),
    Asset(
        "cert.scores",
        "冻结异常评分",
        "runs/device-ablation-v2/test_scores.parquet",
        _CERT_OWNER,
        "derived",
        "账号日排序和离线评估的固定快照。工作台通过独立投影读取。",
        (*_DAY_COLUMNS, "label", "score", "arm"),
        upstream=("cert.day",),
        activity="accessrisk.device_ablation",
    ),
    Asset(
        "iam.raw",
        "IAM-UEBA 全量原始事件",
        "data/iam-ueba-v1/events.csv",
        _IAM_OWNER,
        "source",
        "脱敏企业云 IAM 日志。原始会话、地理上下文和 IP 标记按源文件范围管理。",
        IAM_RAW_COLUMNS,
        source=IAM_SOURCE,
    ),
    Asset(
        "iam.events",
        "IAM 投影事件",
        _IAM_DB,
        _IAM_OWNER,
        "derived",
        "服务只回传事件编号、时间、来源、动作和必要对象。",
        EVENT_FIELDS,
        table="events",
        upstream=("iam.raw",),
        activity="accessrisk.iam_map",
    ),
    Asset(
        "iam.directory",
        "IAM 实体索引",
        _IAM_DB,
        _IAM_OWNER,
        "derived",
        "按用户、角色、组、应用整合观测实体，不连接 CERT 的合成账号。",
        ("kind", "token", "event_count", "first_timestamp", "last_timestamp"),
        table="entities",
        upstream=("iam.events",),
        activity="accessrisk.iam_map",
    ),
    Asset(
        "iam.edges",
        "IAM 授权事件关系",
        _IAM_DB,
        _IAM_OWNER,
        "derived",
        "按权限对象与被授权主体聚合最近观测状态和源事件证据。",
        (
            "user",
            "kind",
            "object",
            "state",
            "prior_state",
            "latest_timestamp",
            "grant_event_id",
            "revoke_event_id",
            "event_count",
        ),
        table="edges",
        upstream=("iam.events",),
        activity="accessrisk.iam_map",
    ),
    Asset(
        "lanl.auth",
        "LANL 首段认证日志",
        "data/lanl-auth/lanl-auth-dataset-1-00.bz2",
        "项目 · 认证回放",
        "source",
        "匿名身份—计算机成功认证，原始时间为相对秒。",
        ("time", "user", "computer"),
        source=LANL_SOURCE,
    ),
)


def _classification(field: str) -> tuple[str, str]:
    if field in EVALUATION_LABELS:
        return "evaluation_only", "只供离线指标计算"
    if field in RAW_IDENTITY:
        return "restricted", "留在源文件，工作台查询不返回"
    if field in {
        "id",
        "event_id",
        "user",
        "account",
        "actor",
        "target",
        "object",
        "token",
        "pc",
        "computer",
        "action_target",
        "action_data",
    } or field.endswith("_id"):
        return "pseudonymous", "保留发布方脱敏标记，仅本机有界查询"
    if field.endswith(("_count", "_hosts")) or field in {"score", "arm", "has_baseline_events"}:
        return "aggregate", "允许用于本地指标和解释"
    return "metadata", "用于查询范围、数据质量或对象语义"


def _fields(root: Path, asset: Asset) -> list[tuple[str, str]]:
    path = root / asset.path
    if path.suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as source:
            return [(name, "TEXT") for name in next(csv.reader(source))]
    if asset.table:
        with duckdb.connect(str(path), read_only=True) as db:
            rows = db.execute(
                """SELECT column_name, data_type FROM information_schema.columns
                   WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position""",
                [asset.table],
            ).fetchall()
        if not rows:
            raise ValueError(f"No table {asset.table}")
        return [(name, "ENUM" if kind.startswith("ENUM(") else kind) for name, kind in rows]
    if path.suffix == ".parquet":
        with duckdb.connect() as db:
            return [
                (name, data_type)
                for name, data_type, *_ in db.execute(
                    "DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]
                ).fetchall()
            ]
    return [(field, "DECLARED") for field in asset.fields]


def _check(check_id: str, label: str, status: str, detail: str) -> dict:
    return {"id": check_id, "label": label, "status": status, "detail": detail}


def _hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _queue_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(_queue_keys(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(_queue_keys(item) for item in value))
    return set()


def _queue_exposure(root: Path) -> dict:
    try:
        queue = QueueWorkspace(root).queue("2011-04-12")
    except (QueueUnavailable, QueueSelectionError, OSError):
        return _check("evaluation", "队列标签隔离", "missing", "本地复核队列无法读取。")
    exposed = sorted(_queue_keys(queue.get("cases", [])) & EVALUATION_LABELS)
    return _check(
        "evaluation",
        "队列标签隔离",
        "finding" if exposed else "pass",
        "发现暴露的评估字段：" + ", ".join(exposed)
        if exposed
        else "核验 2011-04-12 的队列投影，未返回标签、场景或案例 ID。",
    )


def inspect_catalog(root: Path, assets: tuple[Asset, ...] = ASSETS) -> dict:
    """Inventory schema and ancestry. Read only metadata and source fingerprints."""
    digests = {}
    result = []
    for asset in assets:
        path = root / asset.path
        available = False
        notes = []
        fields = []
        digest = None
        metadata_error = None
        if path.is_file():
            try:
                fields = _fields(root, asset)
                if path not in digests:
                    digests[path] = _hash(path)
                digest = digests[path]
                available = True
            except (OSError, ValueError, csv.Error, StopIteration, duckdb.Error):
                metadata_error = "源可见但无法解析其元数据。"
        notes.append(
            _check(
                "availability",
                "资产可读取",
                "pass" if available else "missing",
                "已读取本地快照和字段结构。"
                if available
                else metadata_error or "本地快照尚不可用。",
            )
        )
        notes.append(
            _check(
                "owner",
                "责任归属",
                "pass" if asset.owner else "finding",
                asset.owner or "本地登记中缺少维护角色。",
            )
        )
        actual = {field for field, _ in fields}
        if available and asset.fields:
            added, missing = sorted(actual - set(asset.fields)), sorted(set(asset.fields) - actual)
            schema_detail = (
                "新增 " + ", ".join(added) + "；缺少 " + ", ".join(missing)
                if added or missing
                else "字段名称和登记合同一致。"
            )
            notes.append(
                _check(
                    "schema", "字段登记", "finding" if added or missing else "pass", schema_detail
                )
            )
        if available and asset.id == "iam.events":
            raw_only = sorted(actual & RAW_IDENTITY)
            notes.append(
                _check(
                    "exposure",
                    "原始上下文字段隔离",
                    "finding" if raw_only else "pass",
                    "须隔离的字段出现于投影表：" + ", ".join(raw_only)
                    if raw_only
                    else "投影表排除了原始网络地址、地理和会话标记。",
                )
            )
        if available and asset.id == "cert.scores":
            notes.append(_queue_exposure(root))
        declared = set(asset.fields)
        result.append(
            {
                "id": asset.id,
                "title": asset.title,
                "owner": asset.owner,
                "layer": asset.layer,
                "description": asset.description,
                "availability": "available" if available else "missing",
                "fields": [
                    {
                        "name": field,
                        "type": kind,
                        "classification": _classification(field)[0]
                        if not declared or field in declared
                        else "unclassified",
                        "handling": _classification(field)[1]
                        if not declared or field in declared
                        else "等待分类复核",
                    }
                    for field, kind in fields
                ],
                "upstream": [
                    {"id": source, "activity": asset.activity, "basis": "本地处理入口和登记输入"}
                    for source in asset.upstream
                ],
                "checks": notes,
                "sha256": digest,
                "source": asset.source,
            }
        )
    ready = {row["id"] for row in result if row["availability"] == "available"}
    for row in result:
        if not row["upstream"]:
            continue
        missing = [edge["id"] for edge in row["upstream"] if edge["id"] not in ready]
        row["checks"].append(
            _check(
                "lineage",
                "上游快照可读取",
                "missing" if missing else "pass",
                "缺少 " + ", ".join(missing) if missing else "登记上游均有可读快照和摘要。",
            )
        )
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {
        "baseline_id": CONTRACT,
        "snapshot_sha256": hashlib.sha256(encoded).hexdigest(),
        "assets": result,
        "totals": {
            "assets": len(result),
            "available": len(ready),
            "fields": sum(len(row["fields"]) for row in result),
            "restricted": sum(
                field["classification"] in {"restricted", "evaluation_only"}
                for row in result
                for field in row["fields"]
            ),
            "findings": sum(check["status"] != "pass" for row in result for check in row["checks"]),
        },
    }


def compare_catalog(base: dict, current: dict) -> list[dict]:
    """Diff classified fields and content digest without inspecting event values."""
    previous = {asset["id"]: asset for asset in base["assets"]}
    changes = []
    for asset in current["assets"]:
        before = previous.pop(asset["id"], None)
        if before is None:
            changes.append({"asset": asset["id"], "status": "added"})
            continue
        old = {field["name"]: field for field in before["fields"]}
        new = {field["name"]: field for field in asset["fields"]}
        fields = {
            "added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys()),
            "changed": sorted(name for name in old.keys() & new.keys() if old[name] != new[name]),
        }
        same_bytes = before["sha256"] == asset["sha256"]
        if not same_bytes or any(fields.values()):
            changes.append(
                {
                    "asset": asset["id"],
                    "status": "changed",
                    "content_changed": not same_bytes,
                    "fields": fields,
                }
            )
    changes.extend({"asset": asset_id, "status": "removed"} for asset_id in sorted(previous))
    return changes


def load_catalog(root: Path) -> dict | None:
    try:
        report = json.loads((root / CATALOG_PATH).read_bytes())
    except (OSError, ValueError):
        return None
    if isinstance(report, dict) and report.get("baseline_id") == CONTRACT:
        return report
    return None


def load_scale(root: Path) -> dict | None:
    try:
        report = json.loads((root / "results/lanl-auth-v1/summary.json").read_bytes())
        counts = report["counts"]
        seconds = report["elapsed_wall_seconds"]["verified_local_input_through_cleanup"]
        payload = {
            "event_count": counts["valid_events"],
            "days": len(report["day_aggregates"]),
            "user_count": counts["users"],
            "host_count": counts["hosts"],
            "throughput_eps": round(counts["valid_events"] / seconds),
        }
    except (OSError, ValueError, TypeError, KeyError, ZeroDivisionError):
        return None
    try:
        baseline = json.loads((root / "results/lanl-auth-v1/baseline-comparison.json").read_bytes())
        if baseline["sha256"] == report["sha256"]:
            payload["baseline"] = {
                **baseline["totals"],
                "first_day": baseline["evaluation_first_day"],
                "last_day": baseline["evaluation_last_day"],
            }
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=CATALOG_PATH)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    if args.previous is not None and args.previous.resolve() == args.out.resolve():
        parser.error("Choose a new destination when comparing snapshots")
    report = inspect_catalog(Path.cwd())
    if args.previous is not None:
        report["changes"] = compare_catalog(json.loads(args.previous.read_bytes()), report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=args.out.parent, delete=False
    ) as destination:
        json.dump(report, destination, ensure_ascii=False, indent=2)
        destination.write("\n")
    temporary = Path(destination.name)
    try:
        os.replace(temporary, args.out)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps(report["totals"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
