import streamlit as st
import pandas as pd
import plotly.express as px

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
# DATA NORMALIZATION
# --------------------------------------------------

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

            if residual > 0:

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

    if isinstance(value, (int, float)):
        return value

    return None


# --------------------------------------------------
# LIVE DASHBOARD
# Automatically refreshes every 2 seconds
# --------------------------------------------------

@st.fragment(run_every=2)
def live_dashboard():

    snapshot = monitor.scan()

    simulations = snapshot.get("simulations") or []
    total_processes = snapshot.get("total_processes", 0)

    # --------------------------------------------------
    # RESOURCE METRICS
    # --------------------------------------------------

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

    # --------------------------------------------------
    # SIMULATION MONITOR
    # --------------------------------------------------

    left, right = st.columns([2, 1])

    with left:

        st.subheader("Simulation Monitor")

        if not simulations:
            st.info("Waiting for OpenFOAM simulations...")

        for index, simulation in enumerate(simulations):

            if not isinstance(simulation, dict):
                continue

            with st.container(border=True):

                st.markdown(
                    f"### {simulation.get('solver', 'Unknown solver')}"
                )

                st.write(
                    f"**Case:** {simulation.get('case_path', 'Unknown')}"
                )

                st.write(
                    f"**Status:** {simulation.get('status', 'UNKNOWN')}"
                )

                st.write(
                    f"**MPI processes:** "
                    f"{simulation.get('mpi_process_count', 0)}"
                )

                # --------------------------------------------------
                # RESIDUAL ANALYSIS
                # --------------------------------------------------

                analysis = simulation.get("residual_analysis") or {}

                if not isinstance(analysis, dict):
                    analysis = {}

                residual_history = analysis.get("residual_history") or {}

                records = normalize_residual_history(residual_history)

                if records:

                    df = pd.DataFrame(records)

                    df = df.dropna(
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
                            use_container_width=True,
                            key=f"residual_chart_{index}",
                        )

                    else:

                        st.info(
                            "Residual records are available, "
                            "but no valid positive residual values "
                            "are available for plotting."
                        )

                else:

                    st.info(
                        "Waiting for residual data from the OpenFOAM log."
                    )

    # --------------------------------------------------
    # SIMULATION DETAILS
    # --------------------------------------------------

    with right:

        st.subheader("Simulation Details")

        if simulations:

            selected = simulations[0]

            if not isinstance(selected, dict):

                st.warning("Simulation details are unavailable.")

            else:

                st.write(
                    f"**Solver:** {selected.get('solver', '—')}"
                )

                st.write(
                    f"**Case:** {selected.get('case_path', '—')}"
                )

                st.write(
                    f"**MPI processes:** "
                    f"{selected.get('mpi_process_count', 0)}"
                )

                st.write(
                    f"**Status:** {selected.get('status', 'UNKNOWN')}"
                )

                st.divider()

                st.markdown("### Process Resources")

                resources_by_pid = selected.get("resources_by_pid") or {}

                if isinstance(resources_by_pid, dict):

                    for pid, resources in resources_by_pid.items():

                        st.write(f"**PID:** {pid}")

                        cpu = safe_resource_value(
                            resources, "cpu_percent"
                        )

                        memory = safe_resource_value(
                            resources, "memory_rss_mb"
                        )

                        st.write(
                            f"CPU: {cpu:.1f}%"
                            if cpu is not None
                            else "CPU: Sampling..."
                        )

                        st.write(
                            f"RAM: {memory:.1f} MB"
                            if memory is not None
                            else "RAM: —"
                        )

        else:

            st.info("No active simulation detected.")

    # --------------------------------------------------
    # ENGINEERING DIAGNOSTICS
    # --------------------------------------------------

    st.divider()

    st.subheader("Engineering Diagnostics")

    if simulations:

        for simulation in simulations:

            if not isinstance(simulation, dict):
                continue

            analysis = simulation.get("residual_analysis") or {}

            if not isinstance(analysis, dict):
                analysis = {}

            classifications = analysis.get("classifications") or {}

            if isinstance(classifications, dict) and classifications:

                for field, trend in classifications.items():

                    st.write(f"**{field}:** {trend}")

            else:

                st.info(
                    "Collecting sufficient residual data."
                )

    else:

        st.info(
            "Diagnostics will appear when simulation data becomes available."
        )

    st.caption(
        "OpenFOAM Sentinel · Automatic refresh: 2 seconds"
    )


# --------------------------------------------------
# SIMULATION HISTORY
# Loads persistent records from SQLite
# --------------------------------------------------

@st.fragment(run_every=5)
def display_completed_runs():

    st.subheader("Simulation History")

    # Load historical records from SQLite
    historical_runs = repository.get_completed_runs()

    # Build a dictionary indexed by Run ID
    runs_by_id = {
        run["run_id"]: run
        for run in historical_runs
        if run.get("run_id")
    }

    # Merge current in-memory records
    # In-memory records take precedence over database copies
    for run in monitor.finished_runs:

        if isinstance(run, dict) and run.get("run_id"):

            runs_by_id[run["run_id"]] = run

    # Sort records by completion time, newest first
    finished_runs = sorted(
        runs_by_id.values(),
        key=lambda run: (
            run.get("finished_at")
            or run.get("last_seen_at")
            or ""
        ),
        reverse=True,
    )

    if not finished_runs:

        st.info("No simulation history available yet.")
        return

    st.caption(f"Total recorded simulations: {len(finished_runs)}")

    for run in finished_runs:

        if not isinstance(run, dict):
            continue

        with st.expander(
            f"{run.get('solver', 'Unknown solver')} — "
            f"{run.get('status', 'UNKNOWN')}"
        ):

            st.write(f"**Run ID:** {run.get('run_id', '—')}")
            st.write(f"**Case:** {run.get('case_path', '—')}")
            st.write(f"**Status:** {run.get('status', 'UNKNOWN')}")
            st.write(f"**Evidence:** {run.get('evidence', '—')}")
            st.write(f"**Started:** {run.get('started_at', '—')}")
            st.write(f"**Finished:** {run.get('finished_at', '—')}")
            st.write(f"**Log:** {run.get('log_path', '—')}")


# --------------------------------------------------
# APPLICATION
# --------------------------------------------------

live_dashboard()

st.divider()

display_completed_runs()