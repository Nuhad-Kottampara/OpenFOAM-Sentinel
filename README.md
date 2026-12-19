# OpenFOAM Sentinel

**CFD Monitoring, Diagnostics & Engineering Intelligence Platform**

Run your simulation. Understand what's happening. Get the engineering results.

## Overview

OpenFOAM Sentinel is an independent monitoring and diagnostics platform for OpenFOAM simulations.

It detects running solver processes, identifies simulation cases, monitors solver logs, analyses residual behaviour, tracks computational resources and stores simulation history.

Sentinel operates independently of the OpenFOAM solver. Engineers can continue launching simulations through their normal terminal workflow.

## Core Capabilities

- Automatic OpenFOAM solver process detection.
- Simulation case identification.
- Solver log discovery and monitoring.
- Residual and continuity analysis.
- Simulation lifecycle tracking.
- CPU and memory monitoring.
- SQLite-based simulation history.
- Live Streamlit dashboard.
- Historical simulation records.

## Architecture

```text
OpenFOAM Solver
      |
      v
Process Detection
      |
      v
Case & Log Discovery
      |
      v
Live Monitoring
      |
      +---- Residual Analysis
      |
      +---- Resource Monitoring
      |
      +---- Lifecycle Detection
      |
      v
SQLite Storage
      |
      v
Streamlit Dashboard
```

## Project Structure

```text
OpenFOAM-Sentinel/
├── config/
├── dashboard/
│   └── app.py
├── data/
├── logs/
├── sentinel/
│   ├── adapters/
│   │   └── openfoam/
│   ├── core/
│   ├── diagnostics/
│   ├── monitoring/
│   └── storage/
├── tests/
├── .gitignore
├── README.md
└── requirements.txt
```

## Technology Stack

- Python
- OpenFOAM Foundation
- Streamlit
- Plotly
- Pandas
- SQLite
- Linux `/proc` process interface

## Installation

Clone the repository and enter the project directory:

```bash
git clone <repository-url>
cd OpenFOAM-Sentinel
```

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Launch Dashboard

```bash
python -m streamlit run dashboard/app.py
```

The dashboard is available at:

```text
http://localhost:8501
```

## Current Development Status

**Version:** 0.1 — In Development

Current focus:

- Reliable simulation discovery and lifecycle monitoring.
- Live residual and resource monitoring.
- Persistent simulation history.
- Historical results reconstruction.
- Engineering-level CFD results extraction.

## Development Principles

1. OpenFOAM remains responsible for CFD computation.
2. Sentinel operates independently as a monitoring platform.
3. Existing OpenFOAM workflows must remain unchanged.
4. Missing simulation data must never be fabricated.
5. Engineering assessments must distinguish numerical convergence from physical accuracy.
6. Simulation history must remain accessible after solver termination.

## Future Development

- Engineering results extraction for pressure, velocity and turbulence fields.
- Boundary-condition analysis.
- Mass-flow and pressure-drop calculations.
- Wall y+ analysis.
- Mesh quality assessment.
- ParaView integration.
- Engineering reports and export functionality.
- Extensible solver adapters.

---

*OpenFOAM Sentinel is an independent engineering software project under active development.*