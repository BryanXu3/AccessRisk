"""Supplemental constructed questions for the two-source routing evaluation."""

from .v3_investigation import Observation, Scenario


def supplemental_corpus() -> tuple[Scenario, ...]:
    """Return twelve authored questions, each with a one-source deletion counterpart."""
    cases = (
        (
            "invoice-retry",
            (
                "There was a retry during the invoice run. For this attempt, did what Postgres "
                "actually do agree with the disposition recorded on the access request?"
            ),
            "authorization",
            "allowed",
            "permit",
            "allowed",
            "authorization_consistent",
            "database",
        ),
        (
            "morning-export",
            (
                "The export moved to the morning shift. Can you reconcile what the database "
                "returned on this run with what the reviewer signed off for that same export?"
            ),
            "authorization",
            "denied",
            "permit",
            "drift",
            "authorization_mismatch",
            "authorization",
        ),
        (
            "billing-read",
            "值班交接里提到账单表上周改过名。就这笔读取而言，审批单上的处理意见和数据库实际的放行结果一致吗？",
            "authorization",
            "allowed",
            "deny",
            "drift",
            "authorization_mismatch",
            "database",
        ),
        (
            "stock-audit",
            (
                "盘点任务比平常晚了十分钟。麻烦核对这次访问在库里有没有执行成功，"
                "实际结果是否符合那张申请单的审批决定。"
            ),
            "authorization",
            "denied",
            "deny",
            "denied",
            "authorization_consistent",
            "authorization",
        ),
        (
            "support-transfer",
            (
                "The analyst transferred from support to quality last week and kept the same laptop. "
                "Did the read go through, and which of those teams was the account mapped to "
                "at the time?"
            ),
            "identity",
            "allowed",
            "obsolete",
            "drift",
            "obsolete_identity_mapping",
            "database",
        ),
        (
            "rota-change",
            (
                "The rota changed on Friday, and the service desk ticket only tracks the schedule. "
                "For this query, did it complete, and did the group's assignment reflect the "
                "operator's duties at the time?"
            ),
            "identity",
            "denied",
            "matched",
            "denied",
            "identity_consistent",
            "identity",
        ),
        (
            "returns-desk",
            (
                "小周从收货岗转到了退货岗，工号没换。帮我确认这笔查询当时有没有跑通，"
                "以及账号绑定的是调岗前还是调岗后的权限组。"
            ),
            "identity",
            "allowed",
            "matched",
            "allowed",
            "identity_consistent",
            "database",
        ),
        (
            "warehouse-rotation",
            (
                "仓库那次轮岗赶上客户端升级。先确认这条 SQL 最后有没有执行，"
                "再看操作者的角色映射在那一刻是否与其当班岗位相符。"
            ),
            "identity",
            "denied",
            "obsolete",
            "drift",
            "obsolete_identity_mapping",
            "identity",
        ),
        (
            "metrics-promotion",
            (
                "A nightly job moved the metrics table to a new schema. For this read, what "
                "happened in the database, and did the table's registered handling tier reflect "
                "the sensitivity in effect at the time?"
            ),
            "catalog",
            "allowed",
            "aligned",
            "allowed",
            "catalog_consistent",
            "database",
        ),
        (
            "archive-preview",
            (
                "The archive preview ran from a different dashboard this week. Did this query "
                "run successfully, and was the dataset still listed under its former sensitivity "
                "tier or under the tier applicable at the time?"
            ),
            "catalog",
            "allowed",
            "stale",
            "drift",
            "stale_catalog_classification",
            "catalog",
        ),
        (
            "masked-sample",
            (
                "抽样任务换了个文件名。就这次读取，库里实际执行成了吗？"
                "当时数据目录里登记的敏感级别跟这张表生效的分级对得上吗？"
            ),
            "catalog",
            "denied",
            "aligned",
            "denied",
            "catalog_consistent",
            "database",
        ),
        (
            "shipment-history",
            (
                "发货历史表上周换了负责人。请查清这笔访问在数据库里的实际结果，"
                "再核对访问发生时资产台账上的分级是否跟上了生效的分类。"
            ),
            "catalog",
            "denied",
            "stale",
            "drift",
            "stale_catalog_classification",
            "catalog",
        ),
    )
    scenarios = []
    for name, question, comparator, database_fact, companion_fact, status, reason, missing in cases:
        facts = {
            "database": database_fact,
            "authorization": "permit",
            "identity": "matched",
            "catalog": "aligned",
        }
        facts[comparator] = companion_fact
        records = {
            source: Observation(f"routing:{name}:{source}", fact) for source, fact in facts.items()
        }
        required = ("database", comparator)
        scenarios.append(
            Scenario(
                name,
                question,
                required,
                records,
                status,
                reason,
                tuple(records[source].ref for source in required),
            )
        )
        scenarios.append(
            Scenario(
                f"{name}-missing",
                question,
                required,
                {source: record for source, record in records.items() if source != missing},
                "unknown",
                "mandatory_evidence_missing",
                (),
                missing,
            )
        )
    return tuple(scenarios)
