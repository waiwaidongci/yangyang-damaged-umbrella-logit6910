from uuid import uuid4

from psycopg.types.json import Jsonb


COLUMNS = """r.id, r.dataset_id, r.observation_ids, r.was_donor, r.note, r.created_at,
r.confirmed_at, uc.username AS created_by, uf.username AS confirmed_by"""
JOIN = "FROM reinspections r JOIN users uc ON uc.id=r.created_by LEFT JOIN users uf ON uf.id=r.confirmed_by"


def retrieve(conn, reinspection_id):
    return conn.execute(f"SELECT {COLUMNS} {JOIN} WHERE r.id=%s", (reinspection_id,)).fetchone()


def lock(conn, reinspection_id):
    return conn.execute(
        "SELECT id, dataset_id, confirmed_at FROM reinspections WHERE id=%s FOR UPDATE",
        (reinspection_id,),
    ).fetchone()


def insert(conn, dataset_id, ids, was_donor, note, actor_id):
    created = conn.execute(
        """INSERT INTO reinspections(id,dataset_id,observation_ids,was_donor,note,created_by)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
        (uuid4(), dataset_id, Jsonb(ids), was_donor, note, actor_id),
    ).fetchone()
    if created:
        return retrieve(conn, created["id"]), True
    existing = conn.execute(
        """SELECT id FROM reinspections WHERE dataset_id=%s AND observation_ids=%s
        AND was_donor IS NOT DISTINCT FROM %s AND note=%s""",
        (dataset_id, Jsonb(ids), was_donor, note),
    ).fetchone()
    return retrieve(conn, existing["id"]), False


def mark_confirmed(conn, reinspection_id, actor_id):
    conn.execute(
        "UPDATE reinspections SET confirmed_by=%s, confirmed_at=now() WHERE id=%s AND confirmed_at IS NULL",
        (actor_id, reinspection_id),
    )
    return retrieve(conn, reinspection_id)


def confirmed(conn, dataset_id):
    return conn.execute(
        f"SELECT {COLUMNS} {JOIN} WHERE r.dataset_id=%s AND r.confirmed_at IS NOT NULL "
        "ORDER BY r.confirmed_at, r.id",
        (dataset_id,),
    ).fetchall()


def for_dataset(conn, dataset_id, limit, offset):
    return conn.execute(
        f"SELECT {COLUMNS} {JOIN} WHERE r.dataset_id=%s ORDER BY r.created_at DESC, r.id DESC "
        "LIMIT %s OFFSET %s",
        (dataset_id, limit, offset),
    ).fetchall()
