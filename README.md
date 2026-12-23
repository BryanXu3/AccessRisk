# AccessRisk

An access review workbench for testing least-privilege decisions. It expands a role into operations, fields and regions, compares the result with a business task, and checks what remains accessible after a grant changes.

[Open the workbench](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide) · [中文](README.zh-CN.md) · [Reproduce the studies](project-docs/REPRODUCE.md) · [Data sources](project-docs/DATA_SOURCES.md)

## Which requests get a second look?

With 3,276 review slots for [32,769 historical requests](project-docs/APPROVAL_QUEUE.md), which ranking puts more of the 1,897 non-approvals in front of a reviewer? Hold the test cases, training size and slots fixed. Change whose history the model can see.

| Training condition | Logistic regression | Boosted trees | Difference |
| --- | ---: | ---: | ---: |
| Size-matched control | 1,092 | **1,141** | +49 |
| Both manager and resource held out | **535.75** | 474.42 | −61.33 |

These are expected hits under random tie-breaking in one split. **The ranking reversed on all ten partitions** at 5%, 10% and 20% capacity, both with per-cell quotas and a pooled cutoff. The partitions reuse the same OpenML 4135 records. Historical non-approval is a label for evaluating the queue. It cannot establish misuse or justify automatic denial.

**What caused the reversal?** Both the features and the learner changed. In a [follow-up comparison](research/representation_check/), keeping logistic regression and switching to 32 historical statistics reproduced the reversal on 10/10 partitions at 10% capacity. Changing the learner on those statistics did so on 2/10. After dropping entity histories, changing the learner on the remaining 20 statistics did so on 10/10. The answer depends on the feature set.

[Change the budget](https://bryanxu3.github.io/BryanXu3/?lang=en#transfer) · [Protocol and results](research/review_transfer/) · [Compare your own ranked CSV](research/review_transfer/pooling/) · [Try the offline calculator](https://bryanxu3.github.io/BryanXu3/tools.html?lang=en#queue)

```sh
# Check the published aggregates with Python 3.12. No data download needed.
python3 -I -S -B research/review_transfer/verify.py
python3 -I -S -B research/review_transfer/pooling/verify.py
python3 -I -S -B research/representation_check/verify.py
```

## Would you approve this request?

A support analyst needs 30 days of read access for local returns. The request asks for 180 days of order management across four regions. Six of nine peers can export local orders. None can export across all four regions.

[![The review matrix highlights the six required permissions and 51 additional grants outside the task.](docs/images/review.png)](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide)

The requested role covers 60 combinations of operation, field and region. The analyst already holds three. Of the **57 new permissions**, six are required for the task. Choose **试算建议方案** in the [synthetic case](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide) to compare a six-permission local role. The task defines the requirement. Peer access provides a comparison.

## Run a review

Open [the static workbench](https://bryanxu3.github.io/AccessRisk/) without an account, or run Python 3.12 and [uv](https://docs.astral.sh/uv/) locally to recompute decisions.

```sh
uv sync --locked --python 3.12
.venv/bin/python -m accessrisk.replay_server --port 18860
```

Visit the [local workbench](http://127.0.0.1:18860/governance.html#request/wide). Change a role, region or expiry and inspect the new decision. The server binds to loopback. No operation changes an external directory.

## Inspect the evidence

| Review question | Method |
| --- | --- |
| Is there a smaller grant that still covers the task? | [Search the role catalogue](project-docs/LEAST_PRIVILEGE.md) against task constraints and the user's existing rights. |
| Whose work would a shared-role edit interrupt? | [Simulate a change](https://bryanxu3.github.io/AccessRisk/governance.html#shared/base~least) and check affected users against [independent rules](project-docs/SHARED_REVIEW.md). |
| Can a removed permission survive through a group? | [Replay inherited access](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/inherited) and compare effective reads with the expected scope. |
| How much evidence is enough to decide? | [Vary missing task facts](project-docs/PURPOSE_REVIEW.md) across 4,096 states in an eight-task case. |

## Verify locally

```sh
.venv/bin/python scripts/rehearse_access.py --check
.venv/bin/python scripts/synthetic_replay.py
make verify
```

The first command checks 11 requests from [four CSV inputs](examples/access-review/csv). The second generates 2,560 account-days in DuckDB and compares four rankings. Its evidence checks distinguish an observed event, an event absent from covered logs and missing coverage. The full external IAM replay requires a separate dataset and local index.

The workbench uses synthetic identities. Public dataset studies report aggregates under their [respective terms](project-docs/DATA_SOURCES.md). Counts in a catalogue measure permission scope. They cannot estimate how often real data would leak.

[MIT license](LICENSE)
