import json

import pandas as pd
import plotly.express as px
import streamlit as st

from sentinel.monitoring.live_monitor import LiveMonitor
from sentinel.storage import repository


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="OpenFOAM Sentinel",
    page_icon="◈",
    layout="wide",
)

st.title("OPENFOAM SENTINEL")
st.caption("CFD Monitoring · Diagnostics · Engineering Intelligence")


# --------------------------------------------------
# MONITOR INITIALIZATION
# --------------------------------------------------

@st.cache_resource
def initialize_monitor():
    return LiveMonitor()


monitor = initialize_monitor()


# --------------------------------------------------
# DATA HELPERS
# --------------------------------------------------

def parse_json_value(value):
    """Return decoded JSON, leaving already-decoded values unchanged."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return value
    return value


def engineering_payload(record):
    """Normalize repository and in-memory engineering result records."""
    if not isinstance(record, dict):
        return None, None

    results = record.get("results")
    if results is None:
        results = record.get("results_json")

    validation = record.get("validation")
    if validation is None:
        validation = record.get("validation_json")

    return parse_json_value(results), parse_json_value(validation)


def normalize_residual_history(residual_history):
    records = []

    if not isinstance(residual_history, dict):
        return records

    for field, values in residual_history.items():
        if not isinstance(values, (list, tuple)):
            continue

        for index, value in enumerate(values):
            if isinstance(value, dict):
                iteration = value.get("time_value", index)
                residual = value.get("final_residual")
            elif isinstance(value, (int, float)):
                iteration = index
                residual = value
            else:
                continue

            try:
                iteration = float(iteration)
                residual = float(residual)
            except (TypeError, ValueError):
                continue

            if residual is not None and residual > 0:
                records.append({
                    "Field": str(field),
                    "Iteration": iteration,
                    "Residual": residual,
                })

    return records


def safe_resource_value(resources, key):
    if not isinstance(resources, dict):
        return None

    value = resources.get(key)
    return value if isinstance(value, (int, float)) else None


def result_value(item):
    """Extract the calculation payload without losing failure metadata."""
    value = item.get("result")
    return value if isinstance(value, dict) else {}


def format_number(value, digits=4):
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}"
    return "—"


def calculation_label(item):
    return (
        item.get("result_key")
        or item.get("calculation_id")
        or "Unnamed calculation"
    ).replace("_", " ").replace(".", " · ").title()


def validation_summary(validation):
    if not isinstance(validation, dict):
        return {}
    return validation.get("summary", {}) if isinstance(validation.get("summary"), dict) else {}


# --------------------------------------------------
# ENGINEERING RESULTS PRESENTATION
# --------------------------------------------------

def render_calculation_table(items):
    rows = []

    for item in items:
        if not isinstance(item, dict):
            continue
        payload = result_value(item)
        status = item.get("status") or payload.get("status") or "UNKNOWN"
        unit = item.get("unit") or payload.get("unit") or ""
        value = "—"

        if status == "SUCCESS":
            candidates = (
                "volume_weighted_mean", "total_pressure_drop", "pressure_drop",
                "flow_rate", "inlet_flow_rate", "imbalance_percent", "cell_count",
                "maximum", "maximum_skewness", "maximum_non_orthogonality",
                "maximum_aspect_ratio", "assessment",
            )
            for key in candidates:
                candidate = payload.get(key)
                if isinstance(candidate, (int, float)):
                    value = format_number(candidate, 6)
                    break
                if isinstance(candidate, str) and candidate:
                    value = candidate
                    break
        else:
            validation_info = item.get("validation")
            if isinstance(validation_info, dict):
                value = validation_info.get("reason") or validation_info.get("status") or "—"
            value = item.get("reason") or payload.get("reason") or value

        rows.append({
            "Calculation": calculation_label(item),
            "Status": status.replace("_", " ").title(),
            "Result / Explanation": value,
            "Unit": unit,
        })

    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def render_flow_details(items):
    # Present the available flow-field statistics, not internal payload keys.
    for item in items:
        if not isinstance(item, dict) or item.get("status") != "SUCCESS":
            continue
        key = item.get("result_key")
        payload = result_value(item)
        if key in {"velocity", "volume_weighted_velocity"}:
            stats = payload.get("statistics", payload)
            st.markdown("#### Velocity statistics")
            cols = st.columns(4)
            cols[0].metric("Volume-weighted mean", format_number(stats.get("volume_weighted_mean"), 4), "m/s")
            cols[1].metric("Minimum", format_number(stats.get("minimum"), 4), "m/s")
            cols[2].metric("Maximum", format_number(stats.get("maximum"), 4), "m/s")
            cols[3].metric("Standard deviation", format_number(stats.get("volume_weighted_standard_deviation"), 4), "m/s")
            meta = st.columns(3)
            meta[0].caption(f"Cells: {stats.get('count', '—'):,}" if isinstance(stats.get("count"), int) else "Cells: —")
            meta[1].caption(f"Solution time: {payload.get('time', '—')}")
            meta[2].caption(f"Processors: {payload.get('processor_count', '—')}")
        elif key == "total_pressure_drop":
            st.markdown("#### Total pressure")
            c1, c2, c3 = st.columns(3)
            c1.metric("Inlet total pressure", format_number(payload.get("inlet_total_pressure"), 4), "m²/s²")
            c2.metric("Outlet total pressure", format_number(payload.get("outlet_total_pressure"), 4), "m²/s²")
            c3.metric("Total pressure drop", format_number(payload.get("total_pressure_drop"), 4), "m²/s²")
        elif key == "volumetric_flow_rate":
            st.markdown("#### Volumetric flow rate")
            c1, c2 = st.columns(2)
            c1.metric("Inlet", format_number(payload.get("inlet_flow_rate"), 6), "m³/s")
            c2.metric("Outlet", format_number(payload.get("outlet_flow_rate"), 6), "m³/s")
        elif key == "flow_balance":
            st.markdown("#### Conservation check")
            c1, c2, c3 = st.columns(3)
            c1.metric("Flow imbalance", format_number(payload.get("imbalance_percent"), 6), "%")
            c2.metric("Tolerance", format_number(payload.get("tolerance_percent"), 4), "%")
            c3.metric("Conservation", "Satisfied" if payload.get("conservation_satisfied") else "Not satisfied")
        elif key == "pressure_drop":
            st.markdown("#### Kinematic pressure drop")
            c1, c2 = st.columns(2)
            c1.metric("Pressure drop", format_number(payload.get("pressure_drop"), 4), "m²/s²")
            c2.metric("Pressure type", str(payload.get("pressure_type", "—")).replace("_", " ").title())


def render_turbulence_details(items):
    selected = {
        item.get("result_key"): result_value(item)
        for item in items
        if isinstance(item, dict) and item.get("status") == "SUCCESS"
    }
    metric_specs = [
        ("turbulent_kinetic_energy", "Mean turbulent kinetic energy", "m²/s²"),
        ("specific_dissipation_rate", "Mean specific dissipation rate", "1/s"),
        ("turbulent_viscosity", "Mean turbulent viscosity", "m²/s"),
        ("turbulence_intensity", "Mean turbulence intensity", "%"),
    ]
    columns = st.columns(4)
    for column, (key, label, unit) in zip(columns, metric_specs):
        payload = selected.get(key, {})
        statistics = payload.get("statistics", {})
        column.metric(label, format_number(statistics.get("volume_weighted_mean"), 4), unit)


def render_mesh_details(items):
    cell_count = None
    mesh_payload = {}
    for item in items:
        if not isinstance(item, dict) or item.get("status") != "SUCCESS":
            continue
        payload = result_value(item)
        key = item.get("result_key")
        if key == "cell_count":
            cell_count = payload.get("cell_count")
        elif key == "mesh_quality":
            mesh_payload = payload
            cell_count = cell_count if cell_count is not None else payload.get("cell_count")

    if mesh_payload or cell_count is not None:
        st.markdown("#### Mesh quality assessment")
        st.metric("Overall assessment", mesh_payload.get("assessment", "—"))
        columns = st.columns(4)
        columns[0].metric("Cells", f"{cell_count:,}" if isinstance(cell_count, (int, float)) else "—")
        columns[1].metric("Max non-orthogonality", format_number(mesh_payload.get("maximum_non_orthogonality"), 2), "°")
        columns[2].metric("Max skewness", format_number(mesh_payload.get("maximum_skewness"), 3))
        columns[3].metric("Max aspect ratio", format_number(mesh_payload.get("maximum_aspect_ratio"), 2))


def validation_records(validation):
    if not isinstance(validation, dict):
        return []
    calculations = validation.get("calculations")
    return calculations if isinstance(calculations, list) else []


def render_validation_report(validation):
    summary = validation_summary(validation)
    if not summary and not validation_records(validation):
        st.info("No separate validation payload was stored.")
        return

    total = summary.get("total", len(validation_records(validation)))
    met = summary.get("requirements_met", 0)
    unavailable = summary.get("unavailable_properties", 0)
    missing = summary.get("missing_fields", 0)
    status_counts = summary.get("status_counts", {})
    if not isinstance(status_counts, dict):
        status_counts = {}
    overall = "Requirements met" if unavailable == 0 and missing == 0 else "Partially met"

    cols = st.columns(4)
    cols[0].metric("Validated calculations", total)
    cols[1].metric("Requirements met", met)
    cols[2].metric("Unavailable properties", unavailable)
    cols[3].metric("Missing fields", missing)
    st.caption(f"Overall validation: **{overall}** · Status counts: " + ", ".join(f"{k.replace('_', ' ').title()}: {v}" for k, v in status_counts.items()))

    rows = []
    for record in validation_records(validation):
        if not isinstance(record, dict):
            continue
        details = record.get("validation") if isinstance(record.get("validation"), dict) else {}
        status = details.get("status") or record.get("calculation_status") or "UNKNOWN"
        fields = details.get("validated_fields") or []
        properties = details.get("validated_properties") or []
        compatibility = details.get("compatibility") if isinstance(details.get("compatibility"), dict) else {}
        reason = details.get("reason") or compatibility.get("reason") or record.get("reason") or "—"
        rows.append({
            "Calculation": (record.get("result_key") or record.get("calculation_id") or "Unknown").replace("_", " ").title(),
            "Study": str(record.get("study", "—")).title(),
            "Validation": str(status).replace("_", " ").title(),
            "Validated fields": ", ".join(map(str, fields)) or "—",
            "Validated properties": ", ".join(map(str, properties)) or "—",
            "Finding": reason,
        })
    if rows:
        st.markdown("#### Validation findings")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def render_technical_details(results):
    rows = []
    for item in results:
        if not isinstance(item, dict):
            continue
        payload = result_value(item)
        rows.append({
            "Calculation": calculation_label(item),
            "Study": str(item.get("study", "—")).title(),
            "Status": str(item.get("status", "UNKNOWN")).replace("_", " ").title(),
            "Solution time": payload.get("time", "—"),
            "Field": payload.get("field", "—"),
            "Processors": payload.get("processor_count", "—"),
            "Unit": item.get("unit") or payload.get("unit") or "—",
        })
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def render_engineering_result(record):
    if not isinstance(record, dict):
        st.info("No engineering-analysis record exists for this run.")
        return

    status = record.get("analysis_status", "UNKNOWN")
    results, validation = engineering_payload(record)
    status_col, started_col, finished_col = st.columns([1, 2, 2])
    status_col.metric("Analysis status", str(status).replace("_", " ").title())
    started_col.caption(f"Started: {record.get('started_at') or '—'}")
    finished_col.caption(f"Finished: {record.get('finished_at') or '—'}")
    if record.get("error_message"):
        st.error(record["error_message"])
    if not isinstance(results, list):
        st.info("Engineering analysis has not produced a calculation list.")
        if results:
            with st.expander("Developer / Debug Information · Raw results"):
                st.json(results)
        return

    successful = sum(1 for item in results if isinstance(item, dict) and item.get("status") == "SUCCESS")
    unsupported = sum(1 for item in results if isinstance(item, dict) and item.get("status") == "UNSUPPORTED")
    failed = sum(1 for item in results if isinstance(item, dict) and item.get("status") in {"FAILED", "ERROR"})
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Calculations", len(results))
    c2.metric("Successful", successful)
    c3.metric("Unsupported", unsupported)
    c4.metric("Failed", failed)

    grouped = {}
    for item in results:
        if isinstance(item, dict):
            grouped.setdefault(item.get("study", "other"), []).append(item)
    tab_names = [("flow", "Flow"), ("turbulence", "Turbulence"), ("mesh", "Mesh"), ("other", "Other")]
    available_tabs = [(key, label) for key, label in tab_names if grouped.get(key)]
    if available_tabs:
        tabs = st.tabs([label for _, label in available_tabs])
        for tab, (key, _) in zip(tabs, available_tabs):
            with tab:
                items = grouped[key]
                if key == "flow":
                    render_flow_details(items)
                elif key == "turbulence":
                    render_turbulence_details(items)
                elif key == "mesh":
                    render_mesh_details(items)
                st.markdown("#### Calculation details")
                render_calculation_table(items)

    st.markdown("### Validation Report")
    render_validation_report(validation)

    with st.expander("Technical Details"):
        render_technical_details(results)

    with st.expander("Developer / Debug Information · Raw validation JSON"):
        if validation:
            st.json(validation)
        else:
            st.info("No validation payload was stored.")
    with st.expander("Developer / Debug Information · Raw engineering data"):
        st.json(results)


# --------------------------------------------------
# LIVE DASHBOARD
# Automatically refreshes every 2 seconds
# --------------------------------------------------

@st.fragment(run_every=2)
def live_dashboard():
    st.subheader("Live Monitoring")

    try:
        snapshot = monitor.scan()
    except Exception as error:
        st.exception(error)
        return

    simulations = snapshot.get("simulations") or []
    total_processes = snapshot.get("total_processes", 0)

    total_cpu = 0.0
    total_memory = 0.0

    for simulation in simulations:
        if not isinstance(simulation, dict):
            continue

        resources_by_pid = simulation.get("resources_by_pid") or {}
        if not isinstance(resources_by_pid, dict):
            continue

        for resources in resources_by_pid.values():
            cpu = safe_resource_value(resources, "cpu_percent")
            memory = safe_resource_value(resources, "memory_rss_mb")
            if cpu is not None:
                total_cpu += cpu
            if memory is not None:
                total_memory += memory

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Active simulations", len(simulations))
    col2.metric("Detected processes", total_processes)
    col3.metric("CPU utilisation", f"{total_cpu:.1f}%")
    col4.metric("Memory usage", f"{total_memory:.1f} MB")

    st.divider()
    left, right = st.columns([2, 1])

    with left:
        st.subheader("Simulation Monitor")
        if not simulations:
            st.info("Waiting for OpenFOAM simulations...")

        for index, simulation in enumerate(simulations):
            if not isinstance(simulation, dict):
                continue

            with st.container(border=True):
                st.markdown(f"### {simulation.get('solver', 'Unknown solver')}")
                st.write(f"**Case:** {simulation.get('case_path', 'Unknown')}")
                st.write(f"**Status:** `{simulation.get('status', 'UNKNOWN')}`")
                st.write(f"**Run ID:** `{simulation.get('run_id', '—')}`")
                st.write(f"**MPI processes:** {simulation.get('mpi_process_count', 0)}")

                residual_analysis = simulation.get("residual_analysis") or {}
                if not isinstance(residual_analysis, dict):
                    residual_analysis = {}

                records = normalize_residual_history(
                    residual_analysis.get("residual_history") or {}
                )

                if records:
                    df = pd.DataFrame(records).dropna(
                        subset=["Iteration", "Residual"]
                    )
                    df = df[df["Residual"] > 0]
                    if not df.empty:
                        fig = px.line(
                            df,
                            x="Iteration",
                            y="Residual",
                            color="Field",
                            log_y=True,
                            title="Solver Residuals",
                        )
                        fig.update_layout(
                            xaxis_title="Iteration / Time Index",
                            yaxis_title="Final Residual",
                            legend_title="Field",
                            hovermode="x unified",
                        )
                        st.plotly_chart(
                            fig,
                            width="stretch",
                            key=f"residual_chart_{index}",
                        )
                else:
                    st.info("Waiting for residual data from the OpenFOAM log.")

    with right:
        st.subheader("Simulation Details")
        if simulations and isinstance(simulations[0], dict):
            selected = simulations[0]
            st.write(f"**Solver:** {selected.get('solver', '—')}")
            st.write(f"**Case:** {selected.get('case_path', '—')}")
            st.write(f"**Run ID:** `{selected.get('run_id', '—')}`")
            st.write(f"**MPI processes:** {selected.get('mpi_process_count', 0)}")
            st.write(f"**Status:** `{selected.get('status', 'UNKNOWN')}`")
            st.divider()
            st.markdown("### Process Resources")

            resources_by_pid = selected.get("resources_by_pid") or {}
            if isinstance(resources_by_pid, dict):
                for pid, resources in resources_by_pid.items():
                    st.write(f"**PID:** {pid}")
                    cpu = safe_resource_value(resources, "cpu_percent")
                    memory = safe_resource_value(resources, "memory_rss_mb")
                    st.write(f"CPU: {cpu:.1f}%" if cpu is not None else "CPU: Sampling...")
                    st.write(f"RAM: {memory:.1f} MB" if memory is not None else "RAM: —")
        else:
            st.info("No active simulation detected.")

    st.divider()
    st.subheader("Engineering Diagnostics")

    if simulations:
        for simulation in simulations:
            if not isinstance(simulation, dict):
                continue
            residual_analysis = simulation.get("residual_analysis") or {}
            if not isinstance(residual_analysis, dict):
                residual_analysis = {}
            classifications = residual_analysis.get("classifications") or {}
            if isinstance(classifications, dict) and classifications:
                for field, trend in classifications.items():
                    st.write(f"**{field}:** {trend}")
            else:
                st.info("Collecting sufficient residual data.")
    else:
        st.info("Diagnostics will appear when simulation data becomes available.")

    st.caption("OpenFOAM Sentinel · Automatic refresh: 2 seconds")


# --------------------------------------------------
# SIMULATION HISTORY
# Loads persistent records from SQLite
# --------------------------------------------------

@st.fragment(run_every=5)
def display_completed_runs():
    st.subheader("Simulation History")

    try:
        historical_runs = repository.get_completed_runs()
    except Exception as error:
        st.error(f"Could not load simulation history: {error}")
        return

    runs_by_id = {
        run["run_id"]: run
        for run in historical_runs
        if isinstance(run, dict) and run.get("run_id")
    }

    for run in monitor.finished_runs:
        if isinstance(run, dict) and run.get("run_id"):
            runs_by_id[run["run_id"]] = run

    finished_runs = sorted(
        runs_by_id.values(),
        key=lambda run: run.get("finished_at") or run.get("last_seen_at") or "",
        reverse=True,
    )

    if not finished_runs:
        st.info("No simulation history available yet.")
        return

    st.caption(f"Total recorded simulations: {len(finished_runs)}")

    for run in finished_runs:
        run_id = run.get("run_id")
        with st.expander(
            f"{run.get('solver', 'Unknown solver')} · "
            f"{run.get('status', 'UNKNOWN')} · "
            f"{run.get('case_path', 'Unknown case').split('/')[-1]}"
        ):
            details_left, details_right = st.columns(2)
            with details_left:
                st.write(f"**Run ID:** `{run_id or '—'}`")
                st.write(f"**Case:** {run.get('case_path', '—')}")
                st.write(f"**Log:** {run.get('log_path', '—')}")
            with details_right:
                st.write(f"**Evidence:** {run.get('evidence', '—')}")
                st.write(f"**Started:** {run.get('started_at', '—')}")
                st.write(f"**Finished:** {run.get('finished_at', '—')}")

            st.divider()
            st.markdown("### Engineering Analysis")

            try:
                engineering_result = repository.get_engineering_result(run_id)
            except Exception as error:
                st.error(f"Could not retrieve engineering analysis: {error}")
                engineering_result = None

            render_engineering_result(engineering_result)

    st.divider()
    with st.expander("Developer / Debug Information · Background Worker Status"):
        try:
            st.json(monitor.get_worker_status())
        except Exception as error:
            st.error(f"Could not retrieve worker status: {error}")


# --------------------------------------------------
# APPLICATION
# --------------------------------------------------

live_dashboard()
st.divider()
display_completed_runs()
