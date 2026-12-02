import csv
import io

from src.database import pool
from src.domain import handoff
from src.domain.contract import RESOURCE
from src.domain.recheck import recheck
from src.enums import Verdict
from src.errors import Problem
from src.models import audit, datasets, halts, reinspections, reviews, runs


def qualify(conn, run):
    """Halt a run disqualified by re-inspections confirmed as of right now."""
    halt = halts.retrieve(conn, run["id"])
    if halt is not None:
        return halt
    confirmed = reinspections.confirmed(conn, run["dataset_id"])
    if confirmed:
        dataset = datasets.retrieve(conn, run["dataset_id"])
        applied = run["report"]["diagnostics"].get("reinspections_applied", [])
        outcome = recheck(dataset["rows"], applied, confirmed)
        if outcome is not None:
            reason, detail = outcome
            halts.create(conn, run["id"], reason, detail, None)
            audit.record(conn, None, "run.halted", run["id"], {"reason": reason, **detail})
            halt = {"reason": reason}
    return halt


def publication(run_id):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        review = reviews.retrieve(conn, run_id)
        if review is None or review["verdict"] != Verdict.APPROVE:
            raise Problem(409, "release_not_approved", "Publication requires reviewer approval.")
        datasets.lock(conn, run["dataset_id"])
        halt = qualify(conn, run)
        release = None if halt is not None else {
            "release_id": run_id,
            "resource": RESOURCE,
            "dataset_id": run["dataset_id"],
            "dataset_sha256": run["report"]["dataset_sha256"],
            "handoff": run["report"]["handoff"],
            "artifact": run["report"]["artifact"],
            "review": review,
        }
    if halt is not None:
        raise Problem(409, "release_halted",
                      f"Release was halted after re-inspection ({halt['reason']}). "
                      "The original scores and sign-off remain available on the run.")
    return release


def render_csv(release):
    artifact = release["artifact"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=artifact["columns"])
    writer.writeheader()
    for row in artifact["records"]:
        # Untrusted sample IDs and categories must not become spreadsheet formulas.
        safe = {
            key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
            for key, value in row.items()
        }
        writer.writerow(safe)
    return buffer.getvalue()


def allocation(run_id, capacity):
    released = publication(run_id)
    plan = handoff.plan(released["artifact"]["records"], capacity)
    return {
        **plan,
        "capacity": capacity,
        "release_id": released["release_id"],
        "dataset_sha256": released["dataset_sha256"],
        "action": released["handoff"]["action"],
    }


def batch_handoff(dataset_id, capacity):
    """Score the batch handoff with the latest approved version that still qualifies."""
    with pool.connection() as conn:
        dataset = datasets.retrieve(conn, dataset_id)
        if dataset is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        datasets.lock(conn, dataset_id)
        confirmed = reinspections.confirmed(conn, dataset_id)
        chosen = None
        for run in runs.approved_for_dataset(conn, dataset_id):
            if confirmed:
                applied = run["report"]["diagnostics"].get("reinspections_applied", [])
                outcome = recheck(dataset["rows"], applied, confirmed)
                if outcome is not None:
                    reason, detail = outcome
                    halts.create(conn, run["id"], reason, detail, None)
                    audit.record(conn, None, "run.halted", run["id"], {"reason": reason, **detail})
                    continue
            chosen = run
            break
        plan = None if chosen is None else handoff.plan(chosen["report"]["artifact"]["records"], capacity)
    if chosen is None:
        raise Problem(409, "handoff_paused",
                      "No approved version remains qualified for this batch; handoff is paused.")
    return {
        **plan,
        "capacity": capacity,
        "release_id": chosen["id"],
        "dataset_id": dataset["id"],
        "dataset_sha256": chosen["report"]["dataset_sha256"],
        "action": chosen["report"]["handoff"]["action"],
    }
