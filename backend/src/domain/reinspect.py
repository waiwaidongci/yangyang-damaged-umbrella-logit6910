"""Confirmed re-inspections: umbrella identity links and corrected donor labels."""


def umbrella_groups(rows, reinspections):
    """Merge row positions (into `rows`) that re-inspections identify as one umbrella."""
    parent = {}

    def find(item):
        parent.setdefault(item, item)
        root = item
        while parent[root] != root:
            root = parent[root]
        while parent[item] != root:
            parent[item], item = root, parent[item]
        return root

    known = {row["id"] for row in rows}
    for record in reinspections:
        ids = [observation_id for observation_id in record["observation_ids"] if observation_id in known]
        for other in ids[1:]:
            first, second = find(ids[0]), find(other)
            if first != second:
                parent[second] = first
    groups = {}
    for position, row in enumerate(rows):
        groups.setdefault(find(row["id"]), []).append(position)
    return list(groups.values())


def label_overrides(rows, groups, reinspections):
    """Corrected `was_donor` per row position; the latest confirmed record wins."""
    group_of = {}
    for number, group in enumerate(groups):
        for position in group:
            group_of[position] = number
    index_of = {row["id"]: position for position, row in enumerate(rows)}
    overrides = {}
    for record in reinspections:
        if record["was_donor"] is None:
            continue
        touched = {group_of[index_of[i]] for i in record["observation_ids"] if i in index_of}
        for number in touched:
            for position in groups[number]:
                overrides[position] = record["was_donor"]
    return overrides
