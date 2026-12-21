import os
import time
import logging
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
from threading import RLock
from concurrent.futures import ThreadPoolExecutor

from sentinel.monitoring.process_monitor import get_process_snapshot
from sentinel.monitoring.log_monitor import LogMonitor
from sentinel.diagnostics.residual_analysis import ResidualAnalyzer
from sentinel.monitoring.solver_lifecycle import classify_solver_lifecycle
from sentinel.monitoring.resource_monitor import ResourceMonitor

from sentinel.storage import repository

from sentinel.core.config_loader import load_validated_config
from sentinel.engineering.case_inspection_engine import CaseInspectionEngine
from sentinel.engineering.analysis_engine import AnalysisEngine


logger = logging.getLogger(__name__)


class LiveMonitor:
    """
    Coordinate OpenFOAM process detection, MPI-aware monitoring,
    case inspection, engineering analysis and SQLite persistence.

    OpenFOAM continues to run independently.

    Sentinel observes the simulation and performs engineering
    analysis in background workers.
    """

    def __init__(
        self,
        residual_window_size=10,
        config_path="config/sentinel.yaml",
        max_workers=2,
        readiness_checks=5,
        readiness_interval=1.0,
    ):

        self.log_monitors = {}
        self.residual_analyzers = {}
        self.log_paths = {}

        self.resource_monitor = ResourceMonitor()

        self.active_runs = {}
        self.finished_runs = []

        self.residual_window_size = residual_window_size

        self.readiness_checks = readiness_checks
        self.readiness_interval = readiness_interval

        self._scan_lock = RLock()

        # Background engineering workers.
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="sentinel-worker",
        )

        self._worker_lock = RLock()

        self._inspection_futures = {}
        self._runtime_inspection_futures = {}
        self._analysis_futures = {}

        # Load configuration once.
        self.config = load_validated_config(config_path)

        self.inspection_engine = CaseInspectionEngine(
            self.config
        )

        # --------------------------------------------------
        # Simulation identification
        # --------------------------------------------------

    @staticmethod
    def _get_simulation_key(process):

        case_path = process["case_path"]
        solver = process["solver"]

        return f"{case_path}::{solver}"

    # --------------------------------------------------
    # Log discovery across MPI processes
    # --------------------------------------------------

    @staticmethod
    def _get_simulation_log_path(processes):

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
    # Initial case inspection
    # --------------------------------------------------

    def _submit_initial_inspection(self, run_id, case_path):

        with self._worker_lock:

            existing = self._inspection_futures.get(run_id)

            if existing is not None and not existing.done():
                return

            future = self._executor.submit(
                self._inspect_case,
                run_id,
                case_path,
                "INITIAL",
            )

            self._inspection_futures[run_id] = future

    def _inspect_case(self, run_id, case_path, snapshot_type):

        try:

            inspection = self.inspection_engine.inspect_case(
                case_path
            )

            if not isinstance(inspection, dict):

                raise TypeError(
                    "CaseInspectionEngine returned an invalid response."
                )

            # The repository's denormalized columns currently read these
            # metadata values from the top level. Keep the full capability
            # tree while also exposing the values at that level.
            capabilities = inspection.get("capabilities", {})
            if not isinstance(capabilities, dict):
                capabilities = {}

            snapshot = dict(inspection)
            snapshot["latest_time"] = capabilities.get("latest_time")
            snapshot["available_fields"] = list(
                capabilities.get("available_fields", [])
            )

            repository.save_case_inspection_snapshot(
                run_id,
                snapshot,
                snapshot_type=snapshot_type,
            )

            return snapshot

        except Exception as error:

            failure = {
                "status": "FAILED",
                "inspection_status": "FAILED",
                "snapshot_type": snapshot_type,
                "case_path": case_path,
                "error": str(error),
                "captured_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            try:

                repository.save_case_inspection_snapshot(
                    run_id,
                    failure,
                    snapshot_type=snapshot_type,
                )

            except Exception:
                pass

            return failure

    # --------------------------------------------------
    # Runtime field discovery
    # --------------------------------------------------

    def _submit_runtime_inspection(self, run_record):
        """Schedule a lightweight field refresh without blocking scan()."""

        run_id = run_record["run_id"]

        with self._worker_lock:
            initial_future = self._inspection_futures.get(run_id)
            if initial_future is not None and not initial_future.done():
                return

            existing = self._runtime_inspection_futures.get(run_id)
            if existing is not None and not existing.done():
                return

            future = self._executor.submit(
                self._refresh_runtime_inspection,
                dict(run_record),
            )
            self._runtime_inspection_futures[run_id] = future

    def _refresh_runtime_inspection(self, run_record):
        """Refresh field inventory and persist it as a complete snapshot.

        This method runs in a worker thread. The repository returns a wrapper
        containing the original inspection under ``inspection``; the
        capability data itself is nested under ``inspection.capabilities``.
        """

        run_id = run_record["run_id"]
        latest = repository.get_latest_case_inspection_snapshot(run_id)
        if not isinstance(latest, dict):
            return None

        previous_inspection = latest.get("inspection")
        if not isinstance(previous_inspection, dict):
            return None

        previous_capabilities = previous_inspection.get("capabilities", {})
        if not isinstance(previous_capabilities, dict):
            previous_capabilities = {}

        try:
            refreshed = self.inspection_engine.inspect_solution_fields(
                run_record["case_path"]
            )
        except Exception:
            return None

        if not isinstance(refreshed, dict):
            return None

        new_time = refreshed.get("latest_time")
        new_fields = refreshed.get("available_fields", [])
        old_time = previous_capabilities.get("latest_time")
        old_fields = previous_capabilities.get("available_fields", [])

        if (
            str(old_time) == str(new_time)
            and set(old_fields) == set(new_fields)
        ):
            return None

        # Preserve the full inspection and update only the runtime field data.
        updated_inspection = dict(previous_inspection)
        updated_capabilities = dict(previous_capabilities)
        updated_capabilities.update({
            "available_fields": list(new_fields),
            "fields": refreshed.get("fields", {}),
            "latest_time": new_time,
            "processors": refreshed.get("processors"),
        })
        updated_inspection["capabilities"] = updated_capabilities
        # Keep repository denormalized metadata columns populated as well.
        updated_inspection["latest_time"] = new_time
        updated_inspection["available_fields"] = list(new_fields)
        updated_inspection["status"] = refreshed.get(
            "status", updated_inspection.get("status", "SUCCESS")
        )
        updated_inspection["inspected_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        sections = dict(updated_inspection.get("inspection_sections", {}))
        sections["solution_fields"] = refreshed
        updated_inspection["inspection_sections"] = sections

        repository.save_case_inspection_snapshot(
            run_id,
            updated_inspection,
            snapshot_type="RUNTIME",
        )
        return updated_inspection

    # --------------------------------------------------
    # Output readiness
    # --------------------------------------------------

    @staticmethod
    def _get_output_fingerprint(case_path):

        """
        Return a fingerprint of the latest solution output.

        The fingerprint changes when output files are written
        or modified.
        """

        case_path = Path(case_path)

        processor_directories = sorted(
            case_path.glob("processor[0-9]*")
        )

        if processor_directories:

            time_directories = []

            for processor in processor_directories:

                candidates = [
                    path
                    for path in processor.iterdir()
                    if path.is_dir()
                    and path.name.replace(".", "", 1).isdigit()
                ]

                if not candidates:
                    return None

                latest = max(
                    candidates,
                    key=lambda path: float(path.name),
                )

                time_directories.append(latest)

        else:

            candidates = [
                path
                for path in case_path.iterdir()
                if path.is_dir()
                and path.name.replace(".", "", 1).isdigit()
            ]

            if not candidates:
                return None

            latest = max(
                candidates,
                key=lambda path: float(path.name),
            )

            time_directories = [latest]

        fingerprint = []

        for directory in time_directories:

            field_files = [
                path
                for path in directory.iterdir()
                if path.is_file()
                and not path.name.startswith(".")
            ]

            if not field_files:
                return None

            for field_file in sorted(field_files):

                stat = field_file.stat()

                fingerprint.append(
                    (
                        str(field_file),
                        stat.st_size,
                        stat.st_mtime_ns,
                    )
                )

        return tuple(fingerprint)

    def _wait_for_output_readiness(self, case_path):

        """
        Bounded readiness check.

        Runs in a background worker, never inside scan().
        """

        previous_fingerprint = None
        stable_observations = 0

        for _ in range(self.readiness_checks):

            try:

                fingerprint = self._get_output_fingerprint(
                    case_path
                )

            except (OSError, ValueError):
                fingerprint = None

            if fingerprint is not None:

                if fingerprint == previous_fingerprint:
                    stable_observations += 1
                else:
                    stable_observations = 0

                if stable_observations >= 1:
                    return True

                previous_fingerprint = fingerprint

            time.sleep(self.readiness_interval)

        return False

    # --------------------------------------------------
    # Engineering analysis
    # --------------------------------------------------

    def _submit_engineering_analysis(self, run_record):
        """Create, claim and submit one engineering analysis for a run.

        Diagnostic logging is deliberately explicit here: a completed
        simulation must not silently lose its engineering-analysis task.
        """

        run_id = run_record.get("run_id")
        status = run_record.get("status")

        logger.info(
            "Engineering analysis scheduling entered: run_id=%s status=%s",
            run_id,
            status,
        )

        if not run_id:
            logger.error(
                "Cannot schedule engineering analysis: run record has no run_id."
            )
            return

        if status != "COMPLETED":
            logger.info(
                "Engineering analysis skipped: run_id=%s status=%s",
                run_id,
                status,
            )
            return

        with self._worker_lock:
            existing = self._analysis_futures.get(run_id)

            if existing is not None and not existing.done():
                logger.info(
                    "Engineering analysis already has an active future: run_id=%s",
                    run_id,
                )
                return

            try:
                created = repository.create_engineering_result(run_id)
                logger.info(
                    "Engineering result record creation attempted: "
                    "run_id=%s inserted=%s",
                    run_id,
                    created,
                )

                result_record = repository.get_engineering_result(run_id)
                if result_record is None:
                    raise RuntimeError(
                        "Engineering result row is missing immediately after "
                        "create_engineering_result()."
                    )

                logger.info(
                    "Engineering result record verified: run_id=%s record=%s",
                    run_id,
                    result_record,
                )

                claimed = repository.claim_engineering_analysis(run_id)
                logger.info(
                    "Engineering analysis claim attempted: run_id=%s claimed=%s",
                    run_id,
                    claimed,
                )

                if not claimed:
                    current_record = repository.get_engineering_result(run_id)
                    logger.warning(
                        "Engineering analysis was not claimed: run_id=%s record=%s",
                        run_id,
                        current_record,
                    )
                    return

                future = self._executor.submit(
                    self._run_engineering_analysis,
                    dict(run_record),
                )
                self._analysis_futures[run_id] = future

                logger.info(
                    "Engineering analysis worker submitted: run_id=%s",
                    run_id,
                )

            except Exception:
                logger.exception(
                    "Failed to schedule engineering analysis: run_id=%s",
                    run_id,
                )
                raise

    def _run_engineering_analysis(self, run_record):

        run_id = run_record["run_id"]
        case_path = run_record["case_path"]

        try:

            # --------------------------------------------------
            # 1. Wait for output files to become stable
            # --------------------------------------------------

            ready = self._wait_for_output_readiness(
                case_path
            )

            if not ready:

                raise RuntimeError(
                    "Simulation output files did not become stable "
                    "within the configured readiness window."
                )

            # --------------------------------------------------
            # 2. Final case inspection
            # --------------------------------------------------

            final_inspection = self._inspect_case(
                run_id,
                case_path,
                "FINAL",
            )

            if final_inspection.get("status") not in (
                "SUCCESS",
                "PARTIAL_SUCCESS",
            ):

                raise RuntimeError(
                    "Final case inspection failed: "
                    f"{final_inspection.get('error', 'Unknown error')}"
                )

            # --------------------------------------------------
            # 3. Run engineering calculations
            # --------------------------------------------------

            analysis_engine = AnalysisEngine(
                self.config,
                case_capabilities=final_inspection,
            )

            analysis = analysis_engine.run(
                case_path,
                case_capabilities=final_inspection,
            )

            if not isinstance(analysis, dict):

                raise TypeError(
                    "AnalysisEngine returned an invalid response."
                )

            analysis_status = analysis.get(
                "status",
                "FAILED",
            )

            if analysis_status not in (
                "SUCCESS",
                "PARTIAL_SUCCESS",
            ):

                raise RuntimeError(
                    analysis.get(
                        "error",
                        "Engineering analysis failed.",
                    )
                )

            # --------------------------------------------------
            # 4. Aggregate and persist engineering validation
            # --------------------------------------------------

            calculation_results = analysis.get("results", [])

            if not isinstance(calculation_results, list):
                raise TypeError(
                    "AnalysisEngine returned results in an invalid format."
                )

            validation_records = []
            validation_status_counts = {}

            for item in calculation_results:

                if not isinstance(item, dict):
                    continue

                validation = item.get("validation")

                if not isinstance(validation, dict):
                    continue

                validation_status = validation.get(
                    "status",
                    "UNKNOWN",
                )

                validation_status_counts[validation_status] = (
                    validation_status_counts.get(validation_status, 0) + 1
                )

                validation_records.append({
                    "calculation_id": item.get("calculation_id"),
                    "study": item.get("study"),
                    "result_key": item.get("result_key"),
                    "calculation_status": item.get("status"),
                    "validation": validation,
                })

            validation_summary = {
                "total": len(validation_records),
                "requirements_met": validation_status_counts.get(
                    "REQUIREMENTS_MET", 0
                ),
                "unavailable_properties": validation_status_counts.get(
                    "UNAVAILABLE_PROPERTIES", 0
                ),
                "missing_fields": validation_status_counts.get(
                    "MISSING_FIELDS", 0
                ),
                "other": sum(
                    count
                    for status, count in validation_status_counts.items()
                    if status not in {
                        "REQUIREMENTS_MET",
                        "UNAVAILABLE_PROPERTIES",
                        "MISSING_FIELDS",
                    }
                ),
                "status_counts": validation_status_counts,
            }

            validation_data = {
                "summary": validation_summary,
                "calculations": validation_records,
            }

            repository.update_engineering_result(
                run_id=run_id,
                analysis_status=analysis_status,
                results=calculation_results,
                validation=validation_data,
                error_message=None,
                finished=True,
            )

            return analysis

        except Exception as error:

            repository.update_engineering_result(
                run_id=run_id,
                analysis_status="FAILED",
                error_message=str(error),
                finished=True,
            )

            return {
                "status": "FAILED",
                "error": str(error),
            }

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

            repository.save_log_records(
                run_record["run_id"],
                final_records,
            )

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

        finished_record["pids"] = list(
            run_record["pids"]
        )

        finished_record["process_start_ticks"] = dict(
            run_record["process_start_ticks"]
        )

        finished_record["resources_by_pid"] = dict(
            run_record["resources_by_pid"]
        )

        self.finished_runs.append(finished_record)

        # Submit analysis independently of the monitoring scan.
        if run_record["status"] == "COMPLETED":
            logger.info(
                "Simulation completed; submitting engineering analysis: "
                "run_id=%s case_path=%s",
                run_record.get("run_id"),
                run_record.get("case_path"),
            )

            try:
                self._submit_engineering_analysis(finished_record)
            except Exception:
                # Preserve lifecycle finalization even if analysis scheduling fails.
                logger.exception(
                    "Engineering analysis submission failed during finalization: "
                    "run_id=%s",
                    run_record.get("run_id"),
                )
        else:
            logger.info(
                "Engineering analysis not submitted because simulation status "
                "is not COMPLETED: run_id=%s status=%s",
                run_record.get("run_id"),
                run_record.get("status"),
            )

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

        Background inspection and engineering calculations
        never block this method.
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
                run_key,
                [],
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
                process["pid"]
                for process in processes
            ]

            timestamp = datetime.now(
                timezone.utc
            ).isoformat()

            log_path = self._get_simulation_log_path(
                processes
            )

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

                repository.create_run(
                    self.active_runs[run_key]
                )

                # Initial inspection runs in the background.
                self._submit_initial_inspection(
                    self.active_runs[run_key]["run_id"],
                    self.active_runs[run_key]["case_path"],
                )

            run_record = self.active_runs[run_key]

            run_record["last_seen_at"] = timestamp
            run_record["pids"] = pid_list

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

                repository.save_log_records(
                    run_record["run_id"],
                    new_records,
                )

                if new_records:

                    repository.save_analysis_snapshot(
                        run_record["run_id"],
                        residual_analysis,
                    )

            # --------------------------------------------------
            # 5. Runtime field discovery
            # --------------------------------------------------

            self._submit_runtime_inspection(
                run_record
            )

            # --------------------------------------------------
            # 6. Update simulation record
            # --------------------------------------------------

            repository.update_run(run_record)

            # --------------------------------------------------
            # 7. Prepare process information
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
            # 8. Prepare simulation result
            # --------------------------------------------------

            engineering_result = (
                repository.get_engineering_result(
                    run_record["run_id"]
                )
            )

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

                "engineering_analysis": engineering_result,

                "started_at": run_record["started_at"],

                "last_seen_at": run_record["last_seen_at"],

            })

        # --------------------------------------------------
        # 9. Finalize simulations that have disappeared
        # --------------------------------------------------

        stopped_runs = (
            set(self.active_runs.keys()) - active_run_keys
        )

        for run_key in list(stopped_runs):

            self._finalize_run(run_key)

        # --------------------------------------------------
        # 10. Return monitoring snapshot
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

    # --------------------------------------------------
    # Worker status
    # --------------------------------------------------

    def get_worker_status(self):

        """
        Return current background worker states.
        """

        status = {
            "inspection": {},
            "engineering_analysis": {},
        }

        for run_id, future in self._inspection_futures.items():

            status["inspection"][run_id] = (
                "RUNNING" if not future.done() else "FINISHED"
            )

        for run_id, future in self._runtime_inspection_futures.items():

            if not future.done():
                status["inspection"][run_id] = "RUNTIME_REFRESH_RUNNING"

        for run_id, future in self._analysis_futures.items():

            status["engineering_analysis"][run_id] = (
                "RUNNING" if not future.done() else "FINISHED"
            )

        return status

    # --------------------------------------------------
    # Shutdown
    # --------------------------------------------------

    def shutdown(self, wait=True):

        """
        Gracefully shut down background workers.
        """

        self._executor.shutdown(
            wait=wait,
            cancel_futures=False,
        )
