from src.database import pool
from src.domain.recheck import recheck
from src.errors import Problem
from src.models import audit, datasets, halts, reinspections, runs


def submit(dataset_id, data, actor_id):
    ids = sorted(set(data.observation_ids))
    with pool.connection() as conn:
        dataset = datasets.retrieve(conn, dataset_id)
        if dataset is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        known = {row["id"] for row in dataset["rows"]}
        unknown = [observation_id for observation_id in ids if observation_id not in known]
        if unknown:
            raise Problem(422, "unknown_observations",
                          f"Observations not in this batch: {', '.join(unknown[:5])}.")
        record, created = reinspections.insert(conn, dataset_id, ids, data.was_donor, data.note, actor_id)
        if created:
            audit.record(conn, actor_id, "reinspection.submitted", record["id"],
                         {"dataset_id": str(dataset_id), "observation_ids": ids,
                          "was_donor": data.was_donor})
    return record


def list_for_dataset(dataset_id, limit, offset):
    with pool.connection() as conn:
        if datasets.retrieve(conn, dataset_id) is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        return reinspections.for_dataset(conn, dataset_id, limit, offset)


def confirm(reinspection_id, actor_id):
    with pool.connection() as conn:
        current = reinspections.lock(conn, reinspection_id)
        if current is None:
            raise Problem(404, "reinspection_missing", "Re-inspection record was not found.")
        if current["confirmed_at"] is not None:
            halted = [row["run_id"] for row in halts.for_reinspection(conn, reinspection_id)]
            return reinspections.retrieve(conn, reinspection_id), halted
        datasets.lock(conn, current["dataset_id"])
        record = reinspections.mark_confirmed(conn, reinspection_id, actor_id)
        dataset = datasets.retrieve(conn, current["dataset_id"])
        confirmed = reinspections.confirmed(conn, current["dataset_id"])
        halted = []
        for run in runs.approved_for_dataset(conn, current["dataset_id"]):
            applied = run["report"]["diagnostics"].get("reinspections_applied", [])
            outcome = recheck(dataset["rows"], applied, confirmed)
            if outcome is None:
                continue
            reason, detail = outcome
            if halts.create(conn, run["id"], reason, detail, reinspection_id):
                halted.append(run["id"])
                audit.record(conn, None, "run.halted", run["id"],
                             {"reason": reason, "reinspection_id": str(reinspection_id), **detail})
        audit.record(conn, actor_id, "reinspection.confirmed", reinspection_id,
                     {"dataset_id": str(current["dataset_id"]),
                      "halted_runs": [str(run_id) for run_id in halted]})
        return record, halted
