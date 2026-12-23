"""Purpose inference must preserve ambiguity and distinguish no change from no solution."""

from collections import Counter
from copy import deepcopy

import pytest

from accessrisk import purpose_review as model
from accessrisk.governance import dataset
from scripts import study_purpose_review as cli


@pytest.fixture(scope="module")
def study():
    return model.build_study()


def group(study, answers, mode="current"):
    mask = study["states"][answers][0]
    return study["modes"][mode]["groups"][str(mask)]


def test_permission_is_not_necessity(study):
    assert study["states"]["1----1"] == [12, 1, 1, 1]
    assert group(study, "1----1") == {
        "lower": 3,
        "upper": 3,
        "blocked": 0,
        "safe": 4,
        "least": None,
        "kind": "ask",
    }
    assert group(study, "1u---1") == group(study, "1----1")
    assert study["states"]["1u---1"][1:] == [None, None, None]
    assert group(study, "10---1")["least"] == 1
    assert group(study, "11---1")["least"] == 4
    # The two compatible work descriptions agree on the best grant.
    assert study["states"]["10000-"] == [6, 0, None, 0]
    assert group(study, "10000-")["least"] == 1


def test_missing_source_can_be_irrelevant_expensive_or_essential(study):
    assert study["states"]["------"] == study["states"]["-----u"] == [255, 3, 0, 4]
    assert study["states"]["--u---"] == [255, 4, 0, 4]
    assert study["states"]["u-----"] == [255, None, None, None]
    assert group(study, "uuuuuu")["kind"] == "ask"
    assert group(study, "000000")["least"] == 0
    assert group(study, "111111") == {
        "lower": 0,
        "upper": 0,
        "blocked": 0,
        "safe": None,
        "least": None,
        "kind": "conflict",
    }


def test_redesign_only_after_resolving_duty(study):
    assert group(study, "1-----")["blocked"] == 128
    assert group(study, "1-----")["kind"] == "ask"
    assert group(study, "1---1-") == {
        "lower": 9,
        "upper": 9,
        "blocked": 128,
        "safe": None,
        "least": None,
        "kind": "redesign",
    }
    assert group(study, "1---1-", "split") == {
        "lower": 9,
        "upper": 9,
        "blocked": 0,
        "safe": 65,
        "least": 65,
        "kind": "ready",
    }
    roles = study["roles"]
    assert len(model._plans(roles[:-1])) == 64
    plans = model._plans(roles)
    assert len(plans) == 128
    assert plans[32] == 13 and plans[65] == 9
    assert plans[1 | 2] == plans[4] == plans[1 | 2 | 4] == 3


def test_every_answer_has_a_monotone_evidence_transition(study):
    states = study["states"]
    assert len(states) == 4096
    counts = Counter()
    for code, (mask, depth, question, fixed) in states.items():
        info = group(study, code)
        counts[info["kind"]] += 1
        if depth is not None:
            assert depth <= fixed
        if question is not None:
            assert code[question] == "-" and info["kind"] == "ask"
        for i, symbol in enumerate(code):
            if symbol != "-":
                continue
            no, yes, missing = (states[code[:i] + answer + code[i + 1 :]] for answer in "01u")
            assert mask == missing[0] == no[0] | yes[0]
            assert not (no[0] & yes[0])
            if missing[1] is not None:
                assert depth is not None and missing[1] >= depth and missing[3] >= fixed
            if question == i:
                assert no[0] and yes[0] and max(no[1], yes[1]) + 1 == depth
            if info["kind"] == "ready":
                for sub in (no[0], yes[0]):
                    if sub:
                        assert (
                            study["modes"]["current"]["groups"][str(sub)]["least"] == info["least"]
                        )
    assert counts == {"conflict": 1516, "ready": 933, "ask": 1362, "redesign": 285}


def test_old_duty_and_peers_do_not_supply_ticket_evidence(study):
    company = dataset()[1]
    company["people"]["E101"]["duty"] = "identity"
    company["people"]["E103"]["grants"].clear()
    pristine = deepcopy(company)
    changed = model.build_study(company)
    assert changed["states"] == study["states"] and changed["modes"] == study["modes"]
    assert changed["fingerprint"] != study["fingerprint"]
    with pytest.raises(model.StalePurpose):
        model.check_purpose(
            company, mode="current", answers="100---", fingerprint=study["fingerprint"]
        )
    assert company == pristine


@pytest.mark.parametrize(
    "path,value",
    [
        ("as_of", "2026-12-14"),
        ("people.E101.status", "left"),
        ("people.E101.region", "west"),
        ("people.E101.grants.0.end", 0),
        ("people.E101.grants.0.areas", ["west"]),
        ("people.E101.audit.0.result", "denied"),
        ("people.E101.effective.0.sources.0.grant", "other"),
        ("roles.service.effective", ["order_lookup"]),
        ("roles.order_admin.includes", ["orders"]),
        ("actions.contact_masked.fields.0", "customer.phone"),
        ("actions.order_export.external", False),
        ("actions.phone_plain.exposure", "masked"),
        ("actions.order_lookup.complete", False),
        ("protection.order_summary", ["unverified"]),
    ],
)
def test_refuse_inputs_outside_the_studied_case(path, value):
    company = dataset()[1]
    target = company
    *parents, key = path.split(".")
    for member in parents:
        target = target[int(member) if member.isdecimal() else member]
    target[int(key) if key.isdecimal() else key] = value
    with pytest.raises(RuntimeError):
        model.build_study(company)


def test_publish_is_explicit_and_check_never_repairs(monkeypatch, tmp_path):
    published = cli.OUTPUT.read_bytes()
    target = tmp_path / "study.js"
    monkeypatch.setattr(cli, "OUTPUT", target)
    assert cli.main([]) == 0 and cli.main(["--check"]) == 1 and not target.exists()
    assert cli.main(["--build"]) == 0 and cli.main(["--check"]) == 0
    assert target.read_bytes() == published
    broken = published.replace(b'"least":0', b'"least":null', 1)
    target.write_bytes(broken)
    assert cli.main(["--check"]) == 1 and target.read_bytes() == broken
    with pytest.raises(SystemExit):
        cli.main(["--check", "--build"])
    assert target.read_bytes() == broken
