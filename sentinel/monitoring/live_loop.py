
import time

from sentinel.monitoring.live_monitor import LiveMonitor


def run_live_monitoring(interval_seconds=5):
    """
    Continuously monitor OpenFOAM simulations.

    Features:
    - Automatic process detection
    - MPI-aware simulation grouping
    - CPU and memory monitoring
    - Incremental solver log monitoring
    - Residual analysis
    - Continuity monitoring
    - Solver lifecycle tracking
    """

    if interval_seconds <= 0:
        raise ValueError(
            "Monitoring interval must be positive."
        )

    monitor = LiveMonitor()

    previous_runs = set()
    previous_process_counts = {}
    previous_analysis = {}

    print("=" * 65)
    print("                 OPENFOAM SENTINEL")
    print("                  LIVE MONITORING")
    print("=" * 65)

    print(f"Scanning interval : {interval_seconds} seconds")
    print("Detection mode    : Automatic")
    print("Simulation mode   : MPI-aware")
    print("Monitoring status : RUNNING")
    print("\nPress Ctrl+C to stop Sentinel.\n")

    try:
        while True:

            snapshot = monitor.scan()

            current_runs = set()

            # ==================================================
            # 1. SIMULATION MONITORING
            # ==================================================

            for simulation in snapshot["simulations"]:

                run_id = simulation["run_id"]
                current_runs.add(run_id)

                solver = simulation["solver"]
                case_path = simulation["case_path"]
                process_count = simulation["mpi_process_count"]

                # ==================================================
                # 2. NEW SIMULATION DETECTION
                # ==================================================

                if run_id not in previous_runs:

                    print("\n" + "=" * 65)
                    print("[NEW SIMULATION DETECTED]")
                    print(f"Run ID    : {run_id}")
                    print(f"Solver    : {solver}")
                    print(f"Case      : {case_path}")
                    print(f"MPI ranks : {process_count}")
                    print("=" * 65)

                # ==================================================
                # 3. MPI PROCESS COUNT
                # ==================================================

                old_count = previous_process_counts.get(run_id)

                if (
                    old_count is not None
                    and old_count != process_count
                ):
                    print(
                        f"[MPI UPDATE] "
                        f"{old_count} -> {process_count} processes"
                    )

                previous_process_counts[run_id] = process_count

                print(
                    f"\n[RUNNING] {solver} | "
                    f"MPI processes: {process_count}"
                )

                # ==================================================
                # 4. CPU AND MEMORY MONITORING
                # ==================================================

                total_memory = 0.0
                available_cpu_values = []

                for pid, resources in (
                    simulation["resources_by_pid"].items()
                ):

                    if resources.get("status") == "UNAVAILABLE":
                        print(
                            f"[RESOURCE UNAVAILABLE] PID: {pid}"
                        )
                        continue

                    cpu = resources.get("cpu_percent")
                    memory = resources.get("memory_rss_mb")

                    if memory is not None:
                        total_memory += memory

                    if cpu is not None:
                        available_cpu_values.append(cpu)

                        print(
                            f"[RESOURCE] PID: {pid} | "
                            f"CPU: {cpu:.1f}% | "
                            f"RAM: {memory:.1f} MB"
                        )

                    elif memory is not None:
                        print(
                            f"[RESOURCE] PID: {pid} | "
                            f"CPU: Sampling... | "
                            f"RAM: {memory:.1f} MB"
                        )

                print(
                    f"[TOTAL MEMORY] "
                    f"{total_memory:.1f} MB"
                )

                # ==================================================
                # 5. SOLVER LOG RECORDS
                # ==================================================

                for record in simulation["new_records"]:

                    if record["record_type"] == "solver":

                        print(
                            f"[RESIDUAL] "
                            f"Time: {record['time_value']} | "
                            f"Field: {record['field']} | "
                            f"Initial: {record['initial_residual']:.6e} | "
                            f"Final: {record['final_residual']:.6e}"
                        )

                    elif record["record_type"] == "continuity":

                        print(
                            f"[CONTINUITY] "
                            f"Time: {record['time_value']} | "
                            f"Local: {record['local_error']:.6e} | "
                            f"Global: {record['global_error']:.6e} | "
                            f"Cumulative: {record['cumulative_error']:.6e}"
                        )

                # ==================================================
                # 6. COMPLETE RESIDUAL ANALYSIS
                # ==================================================

                analysis = simulation["residual_analysis"]

                if analysis:

                    classifications = analysis["classifications"]

                    reduction = analysis["reduction"]

                    statistics = analysis["recent_statistics"]

                    changes = analysis["changes"]

                    # Print diagnostics only when the analysis changes.
                    if previous_analysis.get(run_id) != analysis:

                        print("\n" + "=" * 65)
                        print("[RESIDUAL DIAGNOSTICS]")
                        print("=" * 65)

                        for field, trend in classifications.items():

                            reduction_data = reduction.get(
                                field, {}
                            )

                            statistics_data = statistics.get(
                                field, {}
                            )

                            changes_data = changes.get(
                                field, {}
                            )

                            print(f"\nField: {field}")
                            print("-" * 50)

                            reduction_factor = (
                                reduction_data.get(
                                    "reduction_factor"
                                )
                            )

                            if reduction_factor is not None:
                                print(
                                    f"Reduction factor : "
                                    f"{reduction_factor:.6e}"
                                )
                            else:
                                print(
                                    "Reduction factor : N/A"
                                )

                            if statistics_data:

                                print(
                                    f"Recent mean      : "
                                    f"{statistics_data['mean']:.6e}"
                                )

                                print(
                                    f"Recent minimum   : "
                                    f"{statistics_data['minimum']:.6e}"
                                )

                                print(
                                    f"Recent maximum   : "
                                    f"{statistics_data['maximum']:.6e}"
                                )

                                print(
                                    f"Samples          : "
                                    f"{statistics_data['sample_count']}"
                                )

                            if changes_data:

                                print(
                                    f"Increases        : "
                                    f"{changes_data['increases']}"
                                )

                                print(
                                    f"Decreases        : "
                                    f"{changes_data['decreases']}"
                                )

                                print(
                                    f"Unchanged        : "
                                    f"{changes_data['unchanged']}"
                                )

                            print(f"Trend            : {trend}")

                        print("\n" + "=" * 65)

                        previous_analysis[run_id] = analysis.copy()

                # ==================================================
                # 7. SIMULATION STATUS
                # ==================================================

                print(
                    f"[SIMULATION STATUS] "
                    f"{simulation['status']}"
                )

            # ==================================================
            # 8. DETECT FINISHED SIMULATIONS
            # ==================================================

            stopped_runs = previous_runs - current_runs

            for run_id in stopped_runs:

                finished_run = next(
                    (
                        run
                        for run in monitor.finished_runs
                        if run["run_id"] == run_id
                    ),
                    None,
                )

                if finished_run:

                    print("\n" + "=" * 65)
                    print("[SIMULATION FINISHED]")
                    print(
                        f"Solver   : {finished_run['solver']}"
                    )
                    print(
                        f"Case     : {finished_run['case_path']}"
                    )
                    print(
                        f"Status   : {finished_run['status']}"
                    )
                    print(
                        f"Evidence : {finished_run['evidence']}"
                    )
                    print("=" * 65)

                previous_process_counts.pop(run_id, None)
                previous_analysis.pop(run_id, None)

            previous_runs = current_runs

            # ==================================================
            # 9. IDLE STATE
            # ==================================================

            if not current_runs:

                print(
                    f"[{snapshot['timestamp']}] "
                    "Waiting for OpenFOAM simulations..."
                )

            time.sleep(interval_seconds)

    except KeyboardInterrupt:

        print("\nSentinel monitoring stopped by user.")
