from pathlib import Path


def classify_solver_lifecycle(process_running, log_path=None):
    """
    Classify the lifecycle state of an OpenFOAM solver.

    Classification is based on process availability and
    explicit evidence found in the solver log.
    """

    if process_running:
        return {
            "status": "RUNNING",
            "evidence": "Solver process is currently detected.",
        }

    if log_path is None:
        return {
            "status": "UNKNOWN",
            "evidence": "No solver log path is available.",
        }

    log_path = Path(log_path)

    if not log_path.is_file():
        return {
            "status": "UNKNOWN",
            "evidence": "Solver log is unavailable.",
        }

    try:
        content = log_path.read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return {
            "status": "UNKNOWN",
            "evidence": "Solver log could not be read.",
        }

    fatal_markers = [
        "FOAM FATAL ERROR",
        "FOAM FATAL IO ERROR",
        "Segmentation fault",
        "Aborted",
    ]

    for marker in fatal_markers:
        if marker in content:
            return {
                "status": "CRASHED",
                "evidence": f"Fatal marker detected: {marker}",
            }

    if any(line.strip() == "End" for line in content.splitlines()):
        return {
            "status": "COMPLETED",
            "evidence": "OpenFOAM End marker detected.",
        }

    return {
        "status": "STOPPED_UNEXPECTEDLY",
        "evidence": (
            "Process is no longer detected, and no completion "
            "or explicit fatal marker was found."
        ),
    }
