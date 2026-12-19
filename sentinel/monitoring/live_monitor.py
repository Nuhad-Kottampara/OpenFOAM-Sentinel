from datetime import datetime, timezone
from uuid import uuid4
from threading import RLock

from sentinel.monitoring.process_monitor import get_process_snapshot
from sentinel.monitoring.log_monitor import LogMonitor
from sentinel.diagnostics.residual_analysis import ResidualAnalyzer
from sentinel.monitoring.solver_lifecycle import classify_solver_lifecycle
from sentinel.monitoring.resource_monitor import ResourceMonitor

from sentinel.storage import repository


class LiveMonitor:
    """
    Coordinate process detection, MPI-aware simulation grouping,
    incremental log monitoring, residual analysis, resource monitoring,
    solver lifecycle tracking, and SQLite persistence.
    """

    def __init__(self, residual_window_size=10):

        self.log_monitors = {}
        self.residual_analyzers = {}
        self.log_paths = {}

        self.resource_monitor = ResourceMonitor()

        self.active_runs = {}
        self.finished_runs = []

        self.residual_window_size = residual_window_size

        # Prevent concurrent monitoring scans.
        self._scan_lock = RLock()

    # --------------------------------------------------
    # Simulation identification
    # --------------------------------------------------

    @staticmethod
    def _get_simulation_key(process):
        """
        Generate a simulation identity independent of log discovery.

        The log path is excluded because it may not be available
        during the first monitoring scan.
        """

        case_path = process["case_path"]
        solver = process["solver"]

        return f"{case_path}::{solver}"

    # --------------------------------------------------
    # Log discovery across MPI processes
    # --------------------------------------------------

    @staticmethod
    def _get_simulation_log_path(processes):
        """
        Find a common discovered log path across the processes
        belonging to a simulation.

        Multiple processes may report the same log file.
        If different log paths are reported, do not guess.
        """

        discovered_paths = {
            process["log_discovery"]["log_path"]
            for process in processes
            if process.get("log_discovery")
            and process["log_discovery"].get("log_path")
        }

        if len(discovered_paths) == 1:
            return discovered_paths.pop()

        return None

    # --------------------------------------------------
    # Finalize simulation
    # --------------------------------------------------

    def _finalize_run(self, run_key):

        run_record = self.active_runs[run_key]

        # Read any remaining complete log records.
        monitor = self.log_monitors.get(run_key)

        if monitor is not None:

            final_records = monitor.read_new_records()

            analyzer = self.residual_analyzers.get(run_key)

            if analyzer is not None:

                analyzer.update(final_records)

                run_record["residual_analysis"] = (
                    analyzer.analyze()
                )

            run_record["new_records"] = final_records

            # Persist remaining solver records.
            repository.save_log_records(
                run_record["run_id"],
                final_records,
            )

            # Persist final residual analysis.
            if analyzer is not None:

                repository.save_analysis_snapshot(
                    run_record["run_id"],
                    run_record["residual_analysis"],
                )

        # Determine final lifecycle status.
        lifecycle = classify_solver_lifecycle(
            process_running=False,
            log_path=run_record["log_path"],
        )

        run_record["status"] = lifecycle["status"]
        run_record["evidence"] = lifecycle["evidence"]

        run_record["finished_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

        # Persist final simulation status.
        repository.finish_run(run_record)

        # Preserve a snapshot of the completed simulation.
        finished_record = dict(run_record)

        finished_record["pids"] = list(run_record["pids"])

        finished_record["process_start_ticks"] = dict(
            run_record["process_start_ticks"]
        )

        finished_record["resources_by_pid"] = dict(
            run_record["resources_by_pid"]
        )

        self.finished_runs.append(finished_record)

        # Remove from active monitoring.
        del self.active_runs[run_key]

        self.log_monitors.pop(run_key, None)
        self.residual_analyzers.pop(run_key, None)
        self.log_paths.pop(run_key, None)

        for pid in run_record["pids"]:
            self.resource_monitor.remove_process(pid)

    # --------------------------------------------------
    # Thread-safe monitoring entry point
    # --------------------------------------------------

    def scan(self):
        """
        Execute one monitoring scan.

        The lock ensures that two Streamlit executions cannot
        process or finalize the same simulation simultaneously.
        """

        with self._scan_lock:
            return self._scan()

    # --------------------------------------------------
    # Main monitoring loop
    # --------------------------------------------------

    def _scan(self):

        snapshot = get_process_snapshot()

        grouped_processes = {}

        # --------------------------------------------------
        # 1. Group MPI processes
        # --------------------------------------------------

        for process in snapshot["processes"]:

            if not process["case_detected"]:
                continue

            run_key = self._get_simulation_key(process)

            grouped_processes.setdefault(
                run_key, []
            ).append(process)

        active_run_keys = set(grouped_processes)

        monitored_processes = []
        simulation_results = []

        # --------------------------------------------------
        # 2. Monitor active simulations
        # --------------------------------------------------

        for run_key, processes in grouped_processes.items():

            primary_process = processes[0]

            pid_list = [
                process["pid"] for process in processes
            ]

            timestamp = datetime.now(timezone.utc).isoformat()

            # Discover the log across all detected MPI processes.
            log_path = self._get_simulation_log_path(processes)

            # --------------------------------------------------
            # 2A. Register newly detected simulation
            # --------------------------------------------------

            if run_key not in self.active_runs:

                self.active_runs[run_key] = {
                    "run_id": str(uuid4()),
                    "simulation_key": run_key,
                    "solver": primary_process["solver"],
                    "case_path": primary_process["case_path"],
                    "log_path": log_path,
                    "pids": [],
                    "process_start_ticks": {},
                    "started_at": timestamp,
                    "last_seen_at": timestamp,
                    "status": "RUNNING",
                    "evidence": (
                        "Simulation processes detected by Sentinel."
                    ),
                    "resources_by_pid": {},
                    "new_records": [],
                    "residual_analysis": None,
                }

                # Save new simulation to SQLite.
                repository.create_run(
                    self.active_runs[run_key]
                )

            run_record = self.active_runs[run_key]

            run_record["last_seen_at"] = timestamp
            run_record["pids"] = pid_list

            # Update log path if it becomes available later.
            if log_path is not None:

                if run_record["log_path"] is None:
                    run_record["log_path"] = log_path

            log_path = run_record["log_path"]

            # --------------------------------------------------
            # 3. Monitor process resources
            # --------------------------------------------------

            resources_by_pid = {}

            for process in processes:

                pid = process["pid"]

                process_start_ticks = (
                    process["process_start_ticks"]
                )

                run_record["process_start_ticks"][pid] = (
                    process_start_ticks
                )

                try:

                    resource_data = (
                        self.resource_monitor.sample(pid)
                    )

                    process["resources"] = resource_data

                    resources_by_pid[pid] = resource_data

                except (
                    FileNotFoundError,
                    PermissionError,
                    ProcessLookupError,
                    ValueError,
                ) as error:

                    unavailable = {
                        "status": "UNAVAILABLE",
                        "error": str(error),
                    }

                    process["resources"] = unavailable

                    resources_by_pid[pid] = unavailable

                process["new_records"] = []
                process["residual_analysis"] = None

            run_record["resources_by_pid"] = resources_by_pid

            # Persist process resource samples.
            repository.save_process_samples(
                run_record["run_id"],
                resources_by_pid,
            )

            # --------------------------------------------------
            # 4. Monitor simulation log
            # --------------------------------------------------

            new_records = []
            residual_analysis = None

            if log_path is not None:

                monitor = self.log_monitors.get(run_key)

                if monitor is None:

                    monitor = LogMonitor(log_path)

                    self.log_monitors[run_key] = monitor

                    self.residual_analyzers[run_key] = (
                        ResidualAnalyzer(
                            window_size=self.residual_window_size
                        )
                    )

                    self.log_paths[run_key] = log_path

                new_records = monitor.read_new_records()

                analyzer = self.residual_analyzers[run_key]

                analyzer.update(new_records)

                residual_analysis = analyzer.analyze()

                run_record["new_records"] = new_records

                run_record["residual_analysis"] = (
                    residual_analysis
                )

                # Persist newly captured solver records.
                repository.save_log_records(
                    run_record["run_id"],
                    new_records,
                )

                # Save analysis when new log records arrive.
                if new_records:

                    repository.save_analysis_snapshot(
                        run_record["run_id"],
                        residual_analysis,
                    )

            # --------------------------------------------------
            # 5. Update simulation record in SQLite
            # --------------------------------------------------

            repository.update_run(run_record)

            # --------------------------------------------------
            # 6. Prepare process information
            # --------------------------------------------------

            for process in processes:

                process["simulation_run_id"] = (
                    run_record["run_id"]
                )

                process["new_records"] = new_records

                process["residual_analysis"] = (
                    residual_analysis
                )

                monitored_processes.append(process)

            # --------------------------------------------------
            # 7. Prepare simulation result
            # --------------------------------------------------

            simulation_results.append({

                "run_id": run_record["run_id"],

                "simulation_key": run_key,

                "solver": run_record["solver"],

                "case_path": run_record["case_path"],

                "log_path": run_record["log_path"],

                "status": run_record["status"],

                "pids": pid_list,

                "mpi_process_count": len(pid_list),

                "resources_by_pid": resources_by_pid,

                "new_records": new_records,

                "residual_analysis": residual_analysis,

                "started_at": run_record["started_at"],

                "last_seen_at": run_record["last_seen_at"],

            })

        # --------------------------------------------------
        # 8. Finalize simulations that have disappeared
        # --------------------------------------------------

        stopped_runs = (
            set(self.active_runs.keys()) - active_run_keys
        )

        for run_key in list(stopped_runs):

            self._finalize_run(run_key)

        # --------------------------------------------------
        # 9. Return monitoring snapshot
        # --------------------------------------------------

        snapshot["processes"] = monitored_processes

        snapshot["simulations"] = simulation_results

        snapshot["total_simulations"] = len(
            simulation_results
        )

        snapshot["finished_runs"] = list(
            self.finished_runs
        )

        return snapshot