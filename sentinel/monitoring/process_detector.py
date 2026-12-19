
import os
from pathlib import Path

from sentinel.core.case_detector import is_openfoam_case


SUPPORTED_SOLVERS = {
    "foamRun",
    "simpleFoam",
    "pimpleFoam",
    "rhoSimpleFoam",
}


def get_process_start_ticks(stat_file):
    """
    Extract the process start time from Linux /proc/<PID>/stat.

    The start time is expressed in clock ticks since system boot.
    """

    stat_content = stat_file.read_text()

    # The comm field is enclosed in parentheses and may contain
    # spaces or parentheses, so split after its final closing ')'.
    closing_parenthesis = stat_content.rfind(")")

    if closing_parenthesis == -1:
        raise ValueError("Invalid process stat format.")

    remaining_fields = stat_content[closing_parenthesis + 2:].split()

    # starttime is field 22 in /proc/<PID>/stat.
    # After removing fields 1 and 2, it is index 19.
    return int(remaining_fields[19])


def scan_solver_processes():
    """
    Scan Linux /proc for supported OpenFOAM solver processes.

    Associate each detected process with its working directory,
    OpenFOAM case, and process start identity.
    """

    detected_processes = []

    proc_directory = Path("/proc")

    for process_directory in proc_directory.iterdir():

        if not process_directory.name.isdigit():
            continue

        pid = int(process_directory.name)

        try:
            process_name = (
                process_directory / "comm"
            ).read_text().strip()

            command_bytes = (
                process_directory / "cmdline"
            ).read_bytes()

            command_arguments = [
                argument.decode(errors="replace")
                for argument in command_bytes.split(b"\0")
                if argument
            ]

            executable_name = (
                Path(command_arguments[0]).name
                if command_arguments
                else process_name
            )

            solver_name = (
                process_name
                if process_name in SUPPORTED_SOLVERS
                else executable_name
            )

            if solver_name not in SUPPORTED_SOLVERS:
                continue

            process_start_ticks = get_process_start_ticks(
                process_directory / "stat"
            )

            working_directory = os.readlink(
                process_directory / "cwd"
            )

            case_path = Path(working_directory)

            case_detected = is_openfoam_case(case_path)

            detected_processes.append({
                "pid": pid,
                "process_start_ticks": process_start_ticks,
                "solver": solver_name,
                "command": command_arguments,
                "working_directory": str(case_path),
                "case_detected": case_detected,
                "case_path": (
                    str(case_path)
                    if case_detected
                    else None
                ),
            })

        except (
            FileNotFoundError,
            PermissionError,
            ProcessLookupError,
            ValueError,
            IndexError,
        ):
            # A process may exit or become inaccessible
            # while Sentinel is scanning /proc.
            continue

    return detected_processes
