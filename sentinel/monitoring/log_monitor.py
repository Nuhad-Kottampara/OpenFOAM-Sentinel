
import re
from pathlib import Path

from sentinel.adapters.openfoam.log_parser import (
    parse_solver_line,
    parse_continuity_line,
)


class LogMonitor:
    """
    Incrementally read an OpenFOAM solver log.

    Only newly appended, complete lines are processed.
    """

    def __init__(self, log_path):
        self.log_path = Path(log_path)
        self.offset = 0
        self.pending_data = b""
        self.file_identity = None
        self.current_time_value = None

    def read_new_records(self):
        if not self.log_path.is_file():
            raise FileNotFoundError(
                f"Solver log not found: {self.log_path}"
            )

        file_stat = self.log_path.stat()
        current_identity = (
            file_stat.st_dev,
            file_stat.st_ino,
        )

        # Detect log replacement or truncation.
        if (
            self.file_identity != current_identity
            or file_stat.st_size < self.offset
        ):
            self.offset = 0
            self.pending_data = b""
            self.current_time_value = None
            self.file_identity = current_identity

        records = []

        with self.log_path.open("rb") as log_file:
            log_file.seek(self.offset)
            new_data = log_file.read()
            self.offset = log_file.tell()

        if not new_data:
            return records

        combined_data = self.pending_data + new_data
        lines = combined_data.splitlines(keepends=True)

        self.pending_data = b""

        # Retain an incomplete final line for the next scan.
        if lines and not lines[-1].endswith((b"\n", b"\r")):
            self.pending_data = lines.pop()

        for raw_line in lines:
            line = raw_line.decode(
                "utf-8",
                errors="replace",
            ).strip()

            if not line:
                continue

            time_match = re.search(
                r"^\s*Time\s*=\s*([-+0-9.eE]+)",
                line,
            )

            if time_match:
                self.current_time_value = float(
                    time_match.group(1)
                )
                continue

            solver_result = parse_solver_line(line)

            if solver_result is not None:
                records.append({
                    "record_type": "solver",
                    "time_value": self.current_time_value,
                    **solver_result,
                })
                continue

            continuity_result = parse_continuity_line(line)

            if continuity_result is not None:
                records.append({
                    "record_type": "continuity",
                    "time_value": self.current_time_value,
                    **continuity_result,
                })

        return records

