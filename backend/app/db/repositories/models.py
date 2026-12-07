from .. import pool


def _clean(r):
    if r:
        r["metrics_json"] = pool.jload(r["metrics_json"])
        r["params_json"] = pool.jload(r["params_json"])
    return r


def register(task, algorithm, version, trained_at, dataset_hash, metrics, params, artifact_path) -> int:
    """Register a trained model and make it the single active one for its task."""
    with pool.connection() as conn:
        pool.execute("UPDATE model_metadata SET is_active = 0 WHERE task = %s", (task,), conn=conn)
        new_id, _ = pool.execute(
            "INSERT INTO model_metadata (task, algorithm, version, trained_at, dataset_hash, metrics_json, params_json, artifact_path, is_active) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1) "
            "ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id), algorithm=VALUES(algorithm), trained_at=VALUES(trained_at), dataset_hash=VALUES(dataset_hash), "
            "metrics_json=VALUES(metrics_json), params_json=VALUES(params_json), artifact_path=VALUES(artifact_path), is_active=1",
            (task, algorithm, version, trained_at, dataset_hash, pool.jdump(metrics), pool.jdump(params), artifact_path), conn=conn)
    return new_id


def get_active(task: str) -> dict | None:
    return _clean(pool.fetch_one("SELECT * FROM model_metadata WHERE task = %s AND is_active = 1 ORDER BY id DESC LIMIT 1", (task,)))


def get(model_id: int) -> dict | None:
    return _clean(pool.fetch_one("SELECT * FROM model_metadata WHERE id = %s", (model_id,)))
