import json
from datetime import datetime, timezone

from sentinel.storage.database import get_connection


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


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
                run_id, event_type, event_time, description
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
                run_id, event_type, event_time, description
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
                    json.dumps(record, default=str),
                ),
            )


# --------------------------------------------------
# Residual analysis snapshots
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
                json.dumps(analysis, default=str),
            ),
        )

# --------------------------------------------------
# Simulation history retrieval
# --------------------------------------------------

def get_completed_runs(limit=100):
    """
    Retrieve completed simulation records from SQLite.

    Runs are ordered by completion time, newest first.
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