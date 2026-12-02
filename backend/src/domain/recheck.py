"""Re-validate approved runs against newly confirmed re-inspections."""

from sklearn.metrics import roc_auc_score

from src.domain.algorithm import arrange, estimate, label_of, last_measured, split
from src.domain.decision import RULE
from src.domain.numeric import number


def recheck(rows, applied_ids, reinspections):
    """None while a run stays qualified, else a (reason, detail) halt cause."""
    applied_ids = {str(value) for value in applied_ids}
    applied = [record for record in reinspections if str(record["id"]) in applied_ids]
    ordered, origin, groups, overrides = arrange(rows, applied)
    train, test_groups = split(ordered, origin, groups, overrides)
    side = {ordered[i]["id"]: "train" for i in train}
    for group in test_groups:
        for i in group:
            side[ordered[i]["id"]] = "test"
    ordered, origin, groups, overrides = arrange(rows, reinspections)
    leaked = []
    for group in groups:
        sides = {side[ordered[i]["id"]] for i in group if ordered[i]["observed"]}
        if len(sides) > 1:
            leaked.append(sorted(ordered[i]["id"] for i in group))
    if leaked:
        return "group_leak", {"umbrellas": leaked[:20]}
    train_labels = [label_of(ordered, overrides, i) for i in train]
    if len(set(train_labels)) < 2:
        return "recheck_uncomputable", {"cause": "train_single_class"}
    test_last = set()
    for group in groups:
        members = [i for i in group if ordered[i]["observed"] and side[ordered[i]["id"]] == "test"]
        if members:
            test_last.add(last_measured(members, origin))
    test_last = sorted(test_last)
    actual = [label_of(ordered, overrides, i) for i in test_last]
    if len(set(actual)) < 2:
        return "recheck_uncomputable", {"cause": "holdout_single_class"}
    probabilities = estimate([ordered[i] for i in train], [ordered[i] for i in test_last], train_labels)
    score = number(roc_auc_score(actual, probabilities))
    if score < RULE["threshold"]:
        return "score_below_threshold", {"holdout_donor_auc": score}
    return None
