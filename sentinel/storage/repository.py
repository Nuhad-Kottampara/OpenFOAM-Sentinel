import json
from datetime import datetime, timezone

from sentinel.storage.database import get_connection


# --------------------------------------------------
# Utilities
# --------------------------------------------------

def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _json(data):
    return json.dumps(data, default=str)


def _decode_json(value, default=None):

    if value is None:
        return default

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------
# Simulation records
# --------------------------------------------------

def create_run(run_record):

    with get_connection() as connection:

        connection.execute(
            """
            INSERT INTO simulations (
                run_id,
                simulation_key,
                solver,
                case_path,
                log_path,
                status,
                evidence,
                started_at,
                last_seen_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_record["run_id"],
                run_record["simulation_key"],
                run_record["solver"],
                run_record["case_path"],
                run_record["log_path"],
                run_record["status"],
                run_record["evidence"],
                run_record["started_at"],
                run_record["last_seen_at"],
            ),
        )

        connection.execute(
            """
            INSERT INTO run_events (
                run_id,
                event_type,
                event_time,
                description
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                run_record["run_id"],
                "DETECTED",
                run_record["started_at"],
                "Simulation detected by Sentinel.",
            ),
        )


def update_run(run_record):

    with get_connection() as connection:

        connection.execute(
            """
            UPDATE simulations
            SET
                status = ?,
                evidence = ?,
                last_seen_at = ?,
                log_path = ?
            WHERE run_id = ?
            """,
            (
                run_record["status"],
                run_record["evidence"],
                run_record["last_seen_at"],
                run_record["log_path"],
                run_record["run_id"],
            ),
        )


def finish_run(run_record):

    with get_connection() as connection:

        connection.execute(
            """
            UPDATE simulations
            SET
                status = ?,
                evidence = ?,
                last_seen_at = ?,
                finished_at = ?
            WHERE run_id = ?
            """,
            (
                run_record["status"],
                run_record["evidence"],
                run_record["last_seen_at"],
                run_record["finished_at"],
                run_record["run_id"],
            ),
        )

        connection.execute(
            """
            INSERT INTO run_events (
                run_id,
                event_type,
                event_time,
                description
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                run_record["run_id"],
                run_record["status"],
                run_record["finished_at"],
                run_record["evidence"],
            ),
        )


# --------------------------------------------------
# Process resource samples
# --------------------------------------------------

def save_process_samples(run_id, resources_by_pid):

    timestamp = _timestamp()

    with get_connection() as connection:

        for pid, resource in resources_by_pid.items():

            if resource.get("status") == "UNAVAILABLE":
                continue

            connection.execute(
                """
                INSERT INTO process_samples (
                    run_id,
                    pid,
                    sampled_at,
                    cpu_percent,
                    memory_rss_mb,
                    memory_vms_mb,
                    process_uptime_seconds,
                    thread_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    pid,
                    timestamp,
                    resource.get("cpu_percent"),
                    resource.get("memory_rss_mb"),
                    resource.get("memory_vms_mb"),
                    resource.get("process_uptime_seconds"),
                    resource.get("thread_count"),
                ),
            )


# --------------------------------------------------
# Solver log records
# --------------------------------------------------

def save_log_records(run_id, records):

    if not records:
        return

    timestamp = _timestamp()

    with get_connection() as connection:

        for record in records:

            connection.execute(
                """
                INSERT INTO log_records (
                    run_id,
                    captured_at,
                    record_type,
                    time_label,
                    record_json
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    timestamp,
                    record.get("type") or record.get("record_type"),
                    str(
                        record.get("time")
                        or record.get("time_label")
                        or ""
                    ),
                    _json(record),
                ),
            )


# --------------------------------------------------
# Live residual analysis snapshots
# --------------------------------------------------

def save_analysis_snapshot(run_id, analysis):

    if analysis is None:
        return

    with get_connection() as connection:

        connection.execute(
            """
            INSERT INTO analysis_snapshots (
                run_id,
                captured_at,
                analysis_json
            )
            VALUES (?, ?, ?)
            """,
            (
                run_id,
                _timestamp(),
                _json(analysis),
            ),
        )


# --------------------------------------------------
# Case inspection snapshots
# --------------------------------------------------

def save_case_inspection_snapshot(
    run_id,
    inspection,
    snapshot_type="INITIAL",
):
    """
    Persist a case inspection snapshot.

    snapshot_type examples:
        INITIAL
        RUNTIME
        FINAL
    """

    if not isinstance(inspection, dict):
        raise TypeError("Inspection must be a dictionary.")

    captured_at = _timestamp()

    available_fields = inspection.get(
        "available_fields",
        [],
    )

    if not isinstance(available_fields, (list, tuple)):
        available_fields = []

    inspection_status = (
        inspection.get("inspection_status")
        or inspection.get("status")
        or "UNKNOWN"
    )

    latest_time = inspection.get("latest_time")

    with get_connection() as connection:

        cursor = connection.execute(
            """
            INSERT INTO case_inspection_snapshots (
                run_id,
                snapshot_type,
                captured_at,
                inspection_status,
                latest_time,
                available_fields_json,
                snapshot_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                snapshot_type,
                captured_at,
                inspection_status,
                str(latest_time) if latest_time is not None else None,
                _json(list(available_fields)),
                _json(inspection),
            ),
        )

        return cursor.lastrowid


def get_case_inspection_snapshots(run_id):

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                id,
                run_id,
                snapshot_type,
                captured_at,
                inspection_status,
                latest_time,
                available_fields_json,
                snapshot_json
            FROM case_inspection_snapshots
            WHERE run_id = ?
            ORDER BY captured_at ASC, id ASC
            """,
            (run_id,),
        ).fetchall()

    results = []

    for row in rows:

        record = dict(row)

        record["available_fields"] = _decode_json(
            record.pop("available_fields_json"),
            [],
        )

        record["inspection"] = _decode_json(
            record.pop("snapshot_json"),
            {},
        )

        results.append(record)

    return results


def get_latest_case_inspection_snapshot(run_id):

    with get_connection() as connection:

        row = connection.execute(
            """
            SELECT
                id,
                run_id,
                snapshot_type,
                captured_at,
                inspection_status,
                latest_time,
                available_fields_json,
                snapshot_json
            FROM case_inspection_snapshots
            WHERE run_id = ?
            ORDER BY captured_at DESC, id DESC
            LIMIT 1
            """,
            (run_id,),
        ).fetchone()

    if row is None:
        return None

    record = dict(row)

    record["available_fields"] = _decode_json(
        record.pop("available_fields_json"),
        [],
    )

    record["inspection"] = _decode_json(
        record.pop("snapshot_json"),
        {},
    )

    return record


# --------------------------------------------------
# Engineering analysis lifecycle
# --------------------------------------------------

def create_engineering_result(
    run_id,
    configuration_hash=None,
):
    """
    Create a PENDING engineering-analysis record.

    Returns:
        True  - record created
        False - record already exists
    """

    with get_connection() as connection:

        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO engineering_results (
                run_id,
                analysis_status,
                configuration_hash,
                created_at,
                updated_at
            )
            VALUES (?, 'PENDING', ?, ?, ?)
            """,
            (
                run_id,
                configuration_hash,
                _timestamp(),
                _timestamp(),
            ),
        )

        return cursor.rowcount == 1


def claim_engineering_analysis(run_id):
    """
    Atomically claim a PENDING analysis.

    Only one worker can change PENDING to RUNNING.

    Returns:
        True  - this worker claimed the analysis
        False - analysis already claimed or completed
    """

    timestamp = _timestamp()

    with get_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE engineering_results
            SET
                analysis_status = 'RUNNING',
                started_at = ?,
                updated_at = ?,
                error_message = NULL
            WHERE
                run_id = ?
                AND analysis_status = 'PENDING'
            """,
            (
                timestamp,
                timestamp,
                run_id,
            ),
        )

        return cursor.rowcount == 1


def update_engineering_result(
    run_id,
    analysis_status,
    results=None,
    validation=None,
    error_message=None,
    finished=False,
):
    """
    Update engineering analysis results and status.
    """

    allowed_statuses = {
        "PENDING",
        "RUNNING",
        "SUCCESS",
        "PARTIAL_SUCCESS",
        "FAILED",
    }

    if analysis_status not in allowed_statuses:
        raise ValueError(
            f"Invalid engineering analysis status: {analysis_status}"
        )

    timestamp = _timestamp()

    finished_at = timestamp if finished else None

    with get_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE engineering_results
            SET
                analysis_status = ?,
                results_json = COALESCE(?, results_json),
                validation_json = COALESCE(?, validation_json),
                error_message = ?,
                finished_at = COALESCE(?, finished_at),
                updated_at = ?
            WHERE run_id = ?
            """,
            (
                analysis_status,
                _json(results) if results is not None else None,
                _json(validation) if validation is not None else None,
                error_message,
                finished_at,
                timestamp,
                run_id,
            ),
        )

        return cursor.rowcount == 1


def get_engineering_result(run_id):

    with get_connection() as connection:

        row = connection.execute(
            """
            SELECT
                run_id,
                analysis_status,
                configuration_hash,
                results_json,
                validation_json,
                started_at,
                finished_at,
                error_message,
                created_at,
                updated_at
            FROM engineering_results
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()

    if row is None:
        return None

    result = dict(row)

    result["results"] = _decode_json(
        result.pop("results_json"),
        {},
    )

    result["validation"] = _decode_json(
        result.pop("validation_json"),
        {},
    )

    return result


# --------------------------------------------------
# Simulation history retrieval
# --------------------------------------------------

def get_completed_runs(limit=100):
    """
    Retrieve completed simulation records from SQLite.
    """

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                run_id,
                simulation_key,
                solver,
                case_path,
                log_path,
                status,
                evidence,
                started_at,
                last_seen_at,
                finished_at
            FROM simulations
            WHERE finished_at IS NOT NULL
            ORDER BY finished_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        return [dict(row) for row in rows]