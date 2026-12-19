
import os
import stat
from pathlib import Path


def find_open_log_files(pid, case_path):
    """
    Find log files currently open by a Linux process.

    Uses /proc/<pid>/fd to inspect open file descriptors.
    """

    case_path = Path(case_path).resolve()
    fd_directory = Path("/proc") / str(pid) / "fd"

    open_logs = []

    if not fd_directory.is_dir():
        return open_logs

    for fd in fd_directory.iterdir():
        try:
            file_path = Path(os.readlink(fd))

            if not file_path.is_absolute():
                continue

            resolved_path = file_path.resolve(strict=True)

            if not resolved_path.is_relative_to(case_path):
                continue

            if not (
                resolved_path.name.startswith("log")
                or resolved_path.suffix == ".log"
            ):
                continue

            if not stat.S_ISREG(resolved_path.stat().st_mode):
                continue

            if resolved_path not in open_logs:
                open_logs.append(resolved_path)

        except (FileNotFoundError, PermissionError, OSError):
            continue

    return open_logs


def discover_solver_log(case_path, pid=None):
    """
    Discover a solver log using process file descriptors
    first, then inspect log files in the case root.
    """

    case_path = Path(case_path).resolve()

    if not case_path.is_dir():
        raise NotADirectoryError(
            f"Case directory not found: {case_path}"
        )

    if pid is not None:
        open_logs = find_open_log_files(pid, case_path)

        if len(open_logs) == 1:
            return {
                "status": "IDENTIFIED",
                "method": "OPEN_FILE_DESCRIPTOR",
                "log_path": str(open_logs[0]),
                "candidates": [str(open_logs[0])],
            }

        if len(open_logs) > 1:
            return {
                "status": "AMBIGUOUS",
                "method": "OPEN_FILE_DESCRIPTOR",
                "log_path": None,
                "candidates": sorted(
                    str(path) for path in open_logs
                ),
            }

    candidates = sorted(
        path.resolve()
        for path in case_path.iterdir()
        if path.is_file()
        and (
            path.name.startswith("log")
            or path.suffix == ".log"
        )
    )

    if len(candidates) == 1:
        return {
            "status": "CANDIDATE",
            "method": "CASE_DIRECTORY_SCAN",
            "log_path": str(candidates[0]),
            "candidates": [str(candidates[0])],
        }

    if len(candidates) > 1:
        return {
            "status": "AMBIGUOUS",
            "method": "CASE_DIRECTORY_SCAN",
            "log_path": None,
            "candidates": [
                str(path) for path in candidates
            ],
        }

    return {
        "status": "NOT_FOUND",
        "method": None,
        "log_path": None,
        "candidates": [],
    }
