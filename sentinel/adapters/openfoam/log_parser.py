import re
from pathlib import Path


def parse_solver_line(line):
    """
    Extract numerical information from one OpenFOAM
    linear solver output line.
    """

    pattern = (
        r"^(?P<solver>\S+):\s+"
        r"Solving for (?P<field>[^,]+), "
        r"Initial residual = (?P<initial>[-+0-9.eE]+), "
        r"Final residual = (?P<final>[-+0-9.eE]+), "
        r"No Iterations (?P<iterations>\d+)"
    )

    match = re.search(pattern, line.strip())

    if not match:
        return None

    return {
        "solver": match.group("solver"),
        "field": match.group("field"),
        "initial_residual": float(match.group("initial")),
        "final_residual": float(match.group("final")),
        "linear_iterations": int(match.group("iterations")),
    }


def parse_continuity_line(line):
    """
    Extract continuity error information from one
    OpenFOAM continuity output line.
    """

    pattern = (
        r"time step continuity errors\s*:\s*"
        r"sum local = (?P<local>[-+0-9.eE]+),\s*"
        r"global = (?P<global>[-+0-9.eE]+),\s*"
        r"cumulative = (?P<cumulative>[-+0-9.eE]+)"
    )

    match = re.search(pattern, line.strip())

    if not match:
        return None

    return {
        "local_error": float(match.group("local")),
        "global_error": float(match.group("global")),
        "cumulative_error": float(match.group("cumulative")),
    }

def parse_log_file(log_path):
    """
    Parse an OpenFOAM log and group numerical records
    by their Time entries.
    """

    log_path = Path(log_path)

    iterations = []
    current_record = None

    time_pattern = (
        r"^\s*Time\s*=\s*([-+0-9.eE]+)"
    )

    execution_pattern = (
        r"ExecutionTime\s*=\s*([-+0-9.eE]+)\s*s"
        r"\s+ClockTime\s*=\s*([-+0-9.eE]+)\s*s"
    )

    with log_path.open("r") as log:

        for line in log:

            time_match = re.search(time_pattern, line)

            if time_match:

                if current_record is not None:
                    iterations.append(current_record)

                current_record = {
                    "iteration": len(iterations) + 1,
                    "time_value": float(time_match.group(1)),
                    "solver_records": [],
                    "continuity": None,
                    "execution_time_seconds": None,
                    "clock_time_seconds": None,
                }

                continue

            if current_record is None:
                continue

            solver_result = parse_solver_line(line)

            if solver_result is not None:
                current_record["solver_records"].append(
                    solver_result
                )
                continue

            continuity_result = parse_continuity_line(line)

            if continuity_result is not None:
                current_record["continuity"] = continuity_result
                continue

            execution_match = re.search(
                execution_pattern,
                line
            )

            if execution_match:
                current_record["execution_time_seconds"] = (
                    float(execution_match.group(1))
                )

                current_record["clock_time_seconds"] = (
                    float(execution_match.group(2))
                )

    if current_record is not None:
        iterations.append(current_record)

    return iterations