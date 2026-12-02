from psycopg.types.json import Jsonb


def create(conn, run_id, reason, detail, reinspection_id):
    return conn.execute(
        """INSERT INTO release_halts(run_id,reason,detail,reinspection_id) VALUES (%s,%s,%s,%s)
        ON CONFLICT(run_id) DO NOTHING RETURNING run_id""",
        (run_id, reason, Jsonb(detail), reinspection_id),
    ).fetchone()


def retrieve(conn, run_id):
    return conn.execute(
        "SELECT run_id, reason, detail, reinspection_id, created_at FROM release_halts WHERE run_id=%s",
        (run_id,),
    ).fetchone()


def for_reinspection(conn, reinspection_id):
    return conn.execute(
        "SELECT run_id FROM release_halts WHERE reinspection_id=%s ORDER BY created_at, run_id",
        (reinspection_id,),
    ).fetchall()
