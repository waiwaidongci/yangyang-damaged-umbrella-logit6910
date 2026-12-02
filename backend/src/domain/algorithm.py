"""Estimate the donor designation for umbrellas eligible for repair intake."""

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from src.domain.numeric import number
from src.domain.reinspect import label_overrides, umbrella_groups


SEED = 1552


def design(rows):
    return np.asarray([
        (r["broken_ribs"], r["matching_spares"], r["latch_fit_pct"], r["hinge_slack_mm"],
         max(0, r["broken_ribs"] - r["matching_spares"]) * (1 - r["latch_fit_pct"] / 100))
        for r in rows
    ])


def estimate(history, candidates, labels=None):
    features = design(history)
    scale = StandardScaler().fit(features)
    target = [r["was_donor"] for r in history] if labels is None else labels
    model = LogisticRegression(C=3.0, max_iter=500).fit(scale.transform(features), target)
    return model.predict_proba(scale.transform(design(candidates)))[:, 1]


def arrange(rows, reinspections):
    """Order rows by id while keeping batch order as the measurement sequence."""
    origin = [position for position, _ in sorted(enumerate(rows), key=lambda pair: pair[1]["id"])]
    ordered = [rows[position] for position in origin]
    groups = umbrella_groups(ordered, reinspections)
    overrides = label_overrides(ordered, groups, reinspections)
    return ordered, origin, groups, overrides


def label_of(ordered, overrides, position):
    return overrides.get(position, ordered[position]["was_donor"])


def last_measured(group, origin):
    """The final actual measurement of one umbrella within its batch."""
    return max(group, key=lambda position: origin[position])


def split(ordered, origin, groups, overrides):
    """Stratified holdout where one umbrella stays on a single side."""
    history = [linked for linked in ([i for i in group if ordered[i]["observed"]] for group in groups) if linked]
    stratify = [label_of(ordered, overrides, last_measured(group, origin)) for group in history]
    counts = np.bincount(stratify, minlength=2)
    train_pos, test_pos = train_test_split(
        np.arange(len(history)), test_size=.25, random_state=SEED,
        stratify=stratify if counts.min() >= 2 else None,
    )
    train = [i for pos in train_pos for i in history[pos]]
    test = [history[pos] for pos in test_pos]
    return train, test


def evaluate(rows, params, reinspections=()):
    ordered, origin, groups, overrides = arrange(rows, reinspections)
    history = [r for r in ordered if r["observed"]]
    pending = [r for r in ordered if not r["observed"]]
    labels = [label_of(ordered, overrides, i) for i, r in enumerate(ordered) if r["observed"]]
    if min(np.bincount(labels, minlength=2)) < 10:
        raise ValueError("Provide at least ten completed umbrellas for each repair outcome.")
    if any(r["was_donor"] for r in pending):
        raise ValueError("Pending umbrellas must use zero for was_donor.")
    train, test_groups = split(ordered, origin, groups, overrides)
    train_labels = [label_of(ordered, overrides, i) for i in train]
    test_last = [last_measured(group, origin) for group in test_groups]
    actual = [label_of(ordered, overrides, i) for i in test_last]
    holdout = estimate([ordered[i] for i in train], [ordered[i] for i in test_last], train_labels)
    candidates = pending or [ordered[i] for i in test_last]
    estimates = estimate(history, pending, labels) if pending else holdout
    records = []
    for row, probability in zip(candidates, estimates):
        near = abs(probability - params.donor_threshold) < 0.12
        if near:
            recommendation = "measure-fitting-again"
        elif probability >= params.donor_threshold and row["salvage_parts"] > 0:
            recommendation = "parts-donor"
        else:
            recommendation = "keep-for-repair"
        records.append({
            "id": row["id"], "frame_family": row["frame_family"],
            "donor_probability": number(probability), "recommendation": recommendation,
            "matched_requests": row["matched_requests"], "salvage_parts": row["salvage_parts"],
            "review": bool(near),
        })
    return {
        "metrics": {"holdout_donor_auc": number(roc_auc_score(actual, holdout)),
                    "holdout_donor_brier": number(brier_score_loss(actual, holdout))},
        "diagnostics": {"holdout_umbrellas": len(test_last), "threshold": params.donor_threshold,
                        "release_source": "pending" if pending else "held-out-replay",
                        "linked_umbrellas": sum(1 for group in groups if len(group) > 1),
                        "reinspections_applied": [str(r["id"]) for r in reinspections]},
        "records": records,
    }
