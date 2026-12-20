# OpenFOAM Sentinel

**CFD Monitoring, Diagnostics & Engineering Intelligence Platform**

_Run your simulation. Understand what's happening. Get the engineering results._

## 1. Overview

OpenFOAM Sentinel is an independent monitoring, diagnostics and engineering-analysis platform for OpenFOAM simulations.

It detects running solver processes, identifies simulation cases, monitors solver logs, analyses convergence behaviour, tracks computational resources, inspects simulation data and performs engineering calculations.

Sentinel operates independently of the OpenFOAM solver. Engineers can continue using their normal OpenFOAM workflow.

## 2. Core Capabilities

- Automatic OpenFOAM solver process detection.
- Simulation case and log discovery.
- Live residual and continuity monitoring.
- CPU and memory monitoring.
- Simulation lifecycle tracking.
- SQLite-based simulation history.
- Live Streamlit dashboard.
- YAML-driven engineering analysis.
- OpenFOAM field and physical-property inspection.
- Flow, turbulence and mesh calculations.
- Calculation validation based on available simulation data.

## 3. Project Architecture

```text
OpenFOAM-Sentinel/
│
├── config/                         # Engineer-editable Sentinel configuration
│   └── sentinel.yaml               # Defines requested studies, results and analysis settings
│
├── dashboard/                      # User interface and visualization
│   └── app.py                       # Streamlit dashboard for live monitoring and simulation history
│
├── data/                            # Runtime database and persistent application data
│
├── logs/                            # Sentinel application logs
│
├── sentinel/                        # Main Python application package
│   │
│   ├── adapters/                    # Interfaces for reading solver-specific data
│   │   ├── openfoam/                # OpenFOAM-specific adapters
│   │   │   └── log_parser.py        # Extracts residuals, continuity errors and timing from solver logs
│   │   └── __init__.py              # Initializes the adapters package
│   │
│   ├── core/                        # Fundamental application logic
│   │   ├── case_detector.py         # Detects and inspects OpenFOAM case directories
│   │   ├── config_loader.py         # Loads and parses Sentinel YAML configuration
│   │   ├── config_validator.py      # Validates configuration structure and supported options
│   │   └── __init__.py              # Initializes the core package
│   │
│   ├── diagnostics/                 # Numerical and solver-performance diagnostics
│   │   ├── case_assessment.py       # Produces structured findings about simulation behaviour
│   │   ├── convergence.py            # Summarizes numerical convergence indicators
│   │   ├── mass_conservation.py     # Calculates supported inlet/outlet flow imbalance
│   │   ├── residual_analysis.py     # Analyses residual history and classifies residual trends
│   │   └── __init__.py              # Initializes the diagnostics package
│   │
│   ├── engineering/                 # Engineering data inspection and calculation framework
│   │   ├── calculations/            # Implementations of engineering calculations
│   │   │   ├── flow.py              # Velocity, pressure, volumetric flow and mass-flow calculations
│   │   │   ├── turbulence.py        # Turbulence-related engineering calculations
│   │   │   ├── mesh.py              # Mesh size and mesh-quality calculations
│   │   │   └── __init__.py          # Initializes the calculations package
│   │   │
│   │   ├── registry/                # Central calculation registration system
│   │   │   ├── calculation_registry.py # Defines calculation metadata and the shared registry
│   │   │   └── __init__.py          # Initializes the registry package
│   │   │
│   │   ├── analysis_engine.py       # Coordinates validation and execution of requested calculations
│   │   ├── analysis_validator.py    # Checks whether requested calculations are supported by case data
│   │   ├── case_inspector.py        # Inspects fields, mesh-related information and turbulence models
│   │   ├── field_reader.py          # Reads supported ASCII OpenFOAM solution fields
│   │   ├── field_statistics.py      # Calculates arithmetic and volume-weighted field statistics
│   │   ├── parallel_field_reader.py # Reads and combines fields from decomposed processor directories
│   │   └── physical_properties.py   # Detects available physical properties such as density
│   │
│   ├── monitoring/                  # Independent monitoring of OpenFOAM simulations
│   │   ├── process_detector.py      # Discovers supported OpenFOAM solver processes
│   │   ├── process_monitor.py       # Coordinates process monitoring and log discovery
│   │   ├── log_discovery.py         # Identifies solver log files associated with processes
│   │   ├── log_monitor.py           # Reads new log output incrementally
│   │   ├── resource_monitor.py      # Collects CPU, memory and process information
│   │   ├── solver_lifecycle.py      # Determines whether a simulation is running or finished
│   │   ├── live_monitor.py          # Provides thread-safe live monitoring functionality
│   │   ├── live_loop.py             # Supports repeated live-monitoring operations
│   │   ├── monitor_loop.py          # Provides the monitoring execution loop
│   │   └── __init__.py              # Initializes the monitoring package
│   │
│   ├── postprocessing/              # Future post-processing and visualization integrations
│   │
│   ├── storage/                     # Persistent simulation data management
│   │   ├── database.py              # Defines and initializes the SQLite database
│   │   ├── repository.py            # Stores and retrieves simulation records and analysis data
│   │   └── __init__.py              # Initializes the storage package
│   │
│   └── __init__.py                  # Initializes the main Sentinel package
│
├── tests/                           # Automated tests
│   ├── test_case_assessment.py      # Tests simulation assessment functionality
│   ├── test_case_detector.py        # Tests OpenFOAM case detection
│   ├── test_log_parser.py            # Tests solver log parsing
│   └── test_mass_conservation.py    # Tests flow conservation calculations
│
├── .gitignore                       # Excludes virtual environments, runtime data and generated files from Git
├── README.md                        # Main project documentation and repository guide
├── PROJECT_HANDOVER.md              # Technical implementation status and development handover
└── requirements.txt                 # Python dependencies required by Sentinel
```

## 4. Technology Stack

- Python
- OpenFOAM Foundation
- Streamlit
- Plotly
- Pandas
- PyYAML
- SQLite
- Linux `/proc`
- WSL Ubuntu

## 5. Installation

Clone the repository:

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

## 6. Configuration

Sentinel uses one central configuration file:

```text
config/sentinel.yaml
```

Engineers can enable or disable studies and select the engineering results they want.

The configuration currently covers:

- Flow
- Turbulence
- Thermal
- Species
- Combustion
- Multiphase
- Mesh

The requested calculations are compared against detected case capabilities and the calculation registry before execution.

## 7. Launch Dashboard

```bash
python -m streamlit run dashboard/app.py
```

Dashboard address:

```text
http://localhost:8501
```

## 8. Engineering Calculation Framework

The engineering framework follows four separate stages:

1. **Configuration:** Reads the engineer's requested results.
2. **Capability detection:** Inspects the available simulation fields, physical properties and model information.
3. **Validation:** Checks whether the requested calculations can be performed.
4. **Execution:** Runs supported calculations through the central registry.

A missing field, property or calculation must never be replaced with an assumed value.

## 9. Development Status

**Version:** 0.1 — In Development

Implemented areas include:

- Process and log monitoring.
- Residual and continuity analysis.
- Simulation lifecycle tracking.
- SQLite persistence.
- Streamlit monitoring dashboard.
- YAML configuration loading and validation.
- Parallel field reading for supported ASCII fields.
- Volume-weighted field statistics.
- Flow, turbulence and mesh calculation modules.
- Calculation registry and analysis engine.

Some requested calculations remain unimplemented, including wall y+ and wall shear stress. Variable-density mass-flow integration is also not yet supported.

## 10. Development Principles

1. OpenFOAM remains responsible for CFD computation.
2. Sentinel operates independently of the solver.
3. Existing OpenFOAM workflows must remain unchanged.
4. Missing simulation data must never be fabricated.
5. Engineering calculations must respect physical dimensions and units.
6. Parallel calculations must account for all relevant processors.
7. Numerical convergence must not be confused with physical accuracy.
8. YAML configuration must remain declarative and must not execute arbitrary code.

## 11. Future Development

- Wall y+ and wall shear stress calculations.
- Expanded thermophysical-property detection.
- Variable-density mass-flow calculations.
- Thermal and energy analysis.
- Species transport and combustion analysis.
- ParaView integration.
- Historical engineering-result visualization.
- Automated engineering reports.
- Expanded OpenFOAM version compatibility.
- Additional solver adapters.

## 12. Author

**Developed by:** Nuhad Kottampara  
**Academic Background:** Master's Student in Aerospace Engineering  
**Institution:** Technical University of Darmstadt, Germany

---

*OpenFOAM Sentinel is an independent engineering software project developed by Nuhad Kottampara.*
