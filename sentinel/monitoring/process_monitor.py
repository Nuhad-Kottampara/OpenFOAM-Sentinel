from datetime import datetime, timezone

from sentinel.monitoring.process_detector import (
    scan_solver_processes,
)

from sentinel.monitoring.log_discovery import (
    discover_solver_log,
)


def get_process_snapshot():
    """
    Collect a timestamped snapshot of detected
    OpenFOAM solver processes, their cases and log files.

    Preserve process identity using PID and start time
    to protect against Linux PID reuse.
    """

    processes = scan_solver_processes()

    snapshot = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_processes": len(processes),
        "processes": [],
    }

    for process in processes:

        log_information = {
            "status": "NOT_CHECKED",
            "method": None,
            "log_path": None,
            "candidates": [],
        }

        if process["case_detected"]:
            log_information = discover_solver_log(
                case_path=process["case_path"],
                pid=process["pid"],
            )

        process_record = {
            "pid": process["pid"],
            "process_start_ticks": process["process_start_ticks"],
            "solver": process["solver"],
            "command": process["command"],
            "working_directory": process["working_directory"],
            "case_detected": process["case_detected"],
            "case_path": process["case_path"],
            "status": (
                "CASE_IDENTIFIED"
                if process["case_detected"]
                else "CASE_NOT_IDENTIFIED"
            ),
            "log_discovery": log_information,
        }

        snapshot["processes"].append(process_record)

    return snapshot