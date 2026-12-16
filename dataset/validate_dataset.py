"""Validate the release files independently of the case builder."""

import argparse
from collections import Counter, defaultdict
from functools import reduce
from graphlib import TopologicalSorter
from hashlib import sha256
import json
from operator import mul
from pathlib import Path
import re


DOMAINS = {"expense_reimbursement", "project_acceptance"}
TYPES = {"shared_change", "shared_stable", "independent_branches", "new_fact"}
HAN = re.compile(r"[\u3400-\u9fff]")


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def truth(op, values, parameter):
    if op == "sum":
        return sum(x if x is not None else 0 for x in values)
    if op == "product":
        return reduce(mul, values)
    if op == "at_most":
        return not values[0] > parameter
    if op == "at_least":
        return not values[0] < parameter
    if op == "all":
        return sum(x is True for x in values) == len(values)
    if op == "any":
        return sum(x is True for x in values) > 0
    raise ValueError(op)


def spans_valid(text, spans):
    blocks = text.split("\n\n")
    offsets = [0]
    for block in blocks[:-1]:
        offsets.append(offsets[-1] + len(block) + 2)
    for span in spans:
        start, end = span["start"], span["end"]
        assert span["text"] == text[start:end] and end > start
        block = span["section"] - 1
        assert offsets[block] <= start < end <= offsets[block] + len(blocks[block])


def graph(edges, nodes):
    pairs = {(row["from"], row["to"]) for row in edges}
    assert len(pairs) == len(edges)
    assert all(source in nodes and target in nodes for source, target in pairs)
    parents = {node: [] for node in nodes}
    for source, target in pairs:
        parents[target].append(source)
    return pairs, list(TopologicalSorter(parents).static_order())


def derive(facts, rules, order):
    values = facts.copy()
    for key in order:
        if key in rules:
            rule = rules[key]
            values[key] = truth(rule["operation"], [values[arg] for arg in rule["inputs"]], rule["parameter"])
    return values


def audit_case(public, gold):
    identity = public["case_id"]
    assert set(public) == {"case_id", "split", "original_answer", "feedback"}, identity
    assert gold["case_id"] == identity and public["split"] == gold["split"], identity
    original = public["original_answer"]
    revised = gold["reference_answer"]
    assert 800 <= len(HAN.findall(original)) <= 1400
    assert "[[" not in original and "[[" not in revised and original != revised
    assert 4 <= len(original.split("\n\n")) <= 7
    mapped = gold["feedback_map"]
    assert public["feedback"] == [row["text"] for row in mapped]
    assert len({row["target"] for row in mapped}) == len(mapped) == len(set(public["feedback"]))
    assert 2 <= len(mapped) <= 4

    props = {claim["id"]: claim for claim in gold["propositions"]}
    inputs = {key: row["before"] for key, row in props.items() if row["role"] == "fact"}
    changes = {update["target"]: props[update["target"]]["after"] for update in mapped}
    rules = {row["result"]: row for row in gold["rules"]}
    terminals = {key for key, claim in props.items() if claim["role"] == "conclusion"}
    assert terminals, identity
    assert all(len({span["section"] for span in props[key]["old_mentions"]}) >= 2 for key in terminals)
    active_old = set(props) - {key for key, value in inputs.items() if value is None}
    old_edges, _ = graph(gold["graph_before"], active_old)
    new_edges, order = graph(gold["graph_after"], set(props))
    declared = {(source, key) for key, rule in rules.items() for source in rule["inputs"]}
    assert new_edges == declared
    assert old_edges == {(source, target) for source, target in declared if source in active_old}
    assert new_edges - old_edges == {(edge["from"], edge["to"]) for edge in gold["added_edges"]}
    old = derive(inputs, rules, order)
    new = derive(inputs | changes, rules, order)
    for rule in rules.values():
        spans_valid(original, rule["old_source_spans"])
        assert any(span["text"] == rule["text"] for span in rule["old_source_spans"])
        for probe in rule["test_points"]:
            args = [probe["inputs"][arg] for arg in rule["inputs"]]
            assert truth(rule["operation"], args, rule["parameter"]) == probe["expected"]
    parents = defaultdict(list)
    for source, target in new_edges:
        parents[target].append(source)
    affected = defaultdict(set)
    for item in mapped:
        affected[item["target"]].add(item["id"])
        assert old[item["target"]] != new[item["target"]]
        assert (item["operation"] == "add") == (old[item["target"]] is None)
    for key in order:
        induced = set().union(*(affected[source] for source in parents[key]))
        claim = props[key]
        assert sorted(induced) == claim["affected_by_feedback"]
        affected[key].update(induced)
        assert old[key] == claim["before"] and new[key] == claim["after"]
        spans_valid(original, claim["old_mentions"])
        spans_valid(revised, claim["reference_mentions"])
        assert bool(claim["old_mentions"]) == (old[key] is not None)
        assert all(span["text"] == claim["before_text"] for span in claim["old_mentions"])
        assert all(span["text"] == claim["after_text"] for span in claim["reference_mentions"])
        if key in changes:
            expected = "add_fact" if old[key] is None else "correct_fact"
        elif old[key] != new[key]:
            expected = "update_derived"
        elif induced:
            expected = "recheck_and_retain"
        else:
            expected = "retain_unaffected"
        assert claim["expected_action"] == expected
    assert sum(claim["expected_action"] == "retain_unaffected" for claim in props.values()) >= 2

    category = gold["category"]
    if category == "shared_change":
        assert any(old[key] != new[key] and len(affected[key]) >= 2 for key in terminals)
        for key in terminals:
            individual = [derive(inputs | {target: value}, rules, order)[key] for target, value in changes.items()]
            assert all(value == old[key] for value in individual), (identity, key, individual)
    elif category == "shared_stable":
        assert all(old[key] == new[key] for key in terminals)
        assert any(len(affected[key]) >= 2 for key in terminals)
        assert any(old[key] != new[key] for key in rules if key not in terminals)
    elif category == "independent_branches":
        touched = {key for key in terminals if affected[key]}
        assert len(touched) >= 2
        assert all(len(affected[key]) == 1 and old[key] != new[key] for key in touched)
        assert not any(len(affected[key]) > 1 for key in rules)
    elif category == "new_fact":
        added = {item["target"] for item in mapped if item["operation"] == "add"}
        assert len(added) == 1
        assert all(added.isdisjoint(edge) for edge in old_edges)
        assert new_edges - old_edges and all(source in added for source, _ in new_edges - old_edges)
    else:
        raise ValueError(category)
    return len(HAN.findall(original)), len(mapped)


def audit_independent_conclusions(labels):
    by_family = Counter()
    strata = Counter()
    for row in labels:
        stable = [p for p in row["propositions"]
                  if p["role"] == "conclusion" and p["expected_action"] == "retain_unaffected"]
        if not stable:
            continue
        by_family[row["family"]] += 1
        strata[row["split"], row["domain"], row["category"]] += 1
        for prop in stable:
            assert prop["before"] == prop["after"] and not prop["affected_by_feedback"]
            rule = next(r for r in row["rules"] if r["result"] == prop["id"])
            assert rule["inputs"] and rule["old_source_spans"]
    assert len(by_family) == 20 and set(by_family.values()) == {1}
    for domain in DOMAINS:
        for kind in TYPES:
            assert strata["test", domain, kind] == 2
        assert sum(strata["dev", domain, kind] for kind in TYPES) == 2
    for kind in TYPES:
        assert sum(strata["dev", domain, kind] for domain in DOMAINS) == 1


def audit_all_records(labels):
    positions = Counter()
    test_families = defaultdict(list)
    for case in labels:
        case_id = case["case_id"]
        facts = {p["id"]: p for p in case["propositions"] if p["role"] == "fact"}
        edits = [f for f in case["feedback_map"] if f["target"].startswith(("first_", "second_"))]
        scopes = {f["target"].split("_", 1)[0] for f in edits}
        assert len(scopes) == 1, case_id
        active = scopes.pop()
        positions[case["split"], active] += 1
        if case["split"] == "test":
            test_families[case["family"]].append(active)
        for edit in edits:
            name = facts[edit["target"]]["label"].partition("的")[0]
            assert name in edit["text"], case_id
        outcomes = defaultdict(list)
        for claim in case["propositions"]:
            if claim["role"] == "fact":
                continue
            scope = claim["id"].split("_", 1)[0]
            assert scope in {"first", "second"}, case_id
            assert bool(claim["affected_by_feedback"]) == (scope == active), case_id
            if scope != active:
                assert claim["expected_action"] == "retain_unaffected", case_id
            outcomes[scope].append(claim["role"])
        assert "conclusion" in outcomes["first"] and "conclusion" in outcomes["second"], case_id
        for edge in case["graph_after"]:
            assert edge["from"].split("_", 1)[0] == edge["to"].split("_", 1)[0], case_id
    assert positions == {(split, side): n for split, n in (("dev", 4), ("test", 16))
                         for side in ("first", "second")}
    assert all(sorted(sides) == ["first", "second"] for sides in test_families.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    dataset = args.path
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["hashes"].items():
        assert sha256((dataset / name).read_bytes()).hexdigest() == expected, name
    cases = read_jsonl(dataset / "cases.jsonl")
    labels = read_jsonl(dataset / "gold/labels.jsonl")
    sources = json.loads((dataset / "gold/sources.json").read_text(encoding="utf-8"))
    assert len(cases) == len(labels) == 40
    assert len({item["case_id"] for item in cases}) == 40
    assert len({item["original_answer"] for item in cases}) == 40
    observed_sources = {row["source_id"] for row in sources}
    observed = Counter((row["split"], row["domain"], row["category"]) for row in labels)
    assert observed == {(split, domain, kind): (1 if split == "dev" else 4)
                        for split in ("dev", "test") for domain in DOMAINS for kind in TYPES}
    family_sets = {split: {row["family"] for row in labels if row["split"] == split} for split in ("dev", "test")}
    assert len(family_sets["dev"]) == 8 and len(family_sets["test"]) == 16
    assert not family_sets["dev"] & family_sets["test"]
    assert all(row["source_id"] in observed_sources for row in labels)
    stats = [audit_case(public, gold) for public, gold in zip(cases, labels, strict=True)]
    if manifest["version"] == "1.1.0":
        audit_independent_conclusions(labels)
    elif manifest["version"] == "1.2.0":
        audit_all_records(labels)
    fanin = Counter(section["expected_action"] for row in labels if row["split"] == "test"
                    for section in row["propositions"])
    print("Verified 40 inputs, 24 disjoint scenario families, all rule probes and evidence spans.")
    print("Han character range:", min(n for n, _ in stats), max(n for n, _ in stats))
    print("Feedback counts:", dict(sorted(Counter(n for _, n in stats).items())))
    print("Test-set annotation totals:", dict(sorted(fanin.items())))


if __name__ == "__main__":
    main()
