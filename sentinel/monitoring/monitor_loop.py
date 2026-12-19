
import time

from sentinel.monitoring.process_monitor import (
    get_process_snapshot,
)


def run_monitoring_loop(interval_seconds=5):
    """
    Continuously monitor supported OpenFOAM solver processes.

    Detect newly appearing and disappearing processes.
    """

    if interval_seconds <= 0:
        raise ValueError("Monitoring interval must be positive.")

    previous_processes = {}

    print("======================================")
    print("       OPENFOAM SENTINEL")
    print("       PROCESS MONITOR")
    print("======================================")
    print(f"Scanning interval: {interval_seconds} seconds")
    print("Monitoring started. Press Ctrl+C to stop.\n")

    try:
        while True:
            snapshot = get_process_snapshot()

            current_processes = {
                process["pid"]: process
                for process in snapshot["processes"]
            }

            # Identify newly detected processes.
            new_pids = (
                current_processes.keys()
                - previous_processes.keys()
            )

            for pid in new_pids:
                process = current_processes[pid]

                print("\n[NEW PROCESS DETECTED]")
                print(f"PID: {pid}")
                print(f"Solver: {process['solver']}")
                print(f"Case status: {process['status']}")
                print(
                    f"Working directory: "
                    f"{process['working_directory']}"
                )

            # Identify processes that have disappeared.
            stopped_pids = (
                previous_processes.keys()
                - current_processes.keys()
            )

            for pid in stopped_pids:
                process = previous_processes[pid]

                print("\n[PROCESS NO LONGER DETECTED]")
                print(f"PID: {pid}")
                print(f"Solver: {process['solver']}")
                print(
                    f"Previous case: "
                    f"{process['working_directory']}"
                )

            if not previous_processes and not current_processes:
                print(
                    f"[{snapshot['timestamp']}] "
                    "No supported solver processes detected."
                )

            previous_processes = current_processes

            time.sleep(interval_seconds)

    except KeyboardInterrupt:
        print("\nMonitoring stopped by user.")
