# OpenFOAM Sentinel

**CFD Monitoring, Diagnostics & Engineering Intelligence Platform**

_Run your simulation. Understand what's happening. Get the engineering results._

## 1. Overview

OpenFOAM Sentinel is an independent monitoring, diagnostics and engineering-analysis platform for OpenFOAM simulations.

It automatically detects running OpenFOAM solver processes, identifies simulation cases, monitors solver logs, analyses convergence behaviour, tracks computational resources, inspects simulation data and performs engineering calculations.

Sentinel operates independently of the OpenFOAM solver. Engineers can continue using their normal OpenFOAM workflow without changing how simulations are launched or executed.

The platform is designed to transform raw simulation data into structured engineering information through automated monitoring, case inspection, calculation validation and post-simulation analysis.

## 2. Core Capabilities

- Automatic OpenFOAM solver process detection.
- Automatic simulation case and log discovery.
- Independent monitoring of OpenFOAM solver processes.
- Live residual and continuity monitoring.
- CPU and memory resource monitoring.
- Simulation lifecycle detection and tracking.
- SQLite-based simulation and engineering-result storage.
- Live Streamlit dashboard.
- Automatic engineering analysis after completed simulations.
- YAML-driven engineering analysis configuration.
- OpenFOAM field and physical-property inspection.
- Support for reading decomposed parallel simulation fields.
- Volume-weighted field statistics.
- Flow, turbulence and mesh calculations.
- Central calculation registry.
- Calculation validation based on available simulation data.
- Structured engineering analysis results and validation summaries.
- Case inspection framework for collecting simulation information.

## 3. Project Architecture

```text
OpenFOAM-Sentinel/
│
├── config/                         # Engineer-editable Sentinel configuration
│   └── sentinel.yaml               # Defines requested studies, calculations and analysis settings
│
├── dashboard/                      # User interface and visualization
│   └── app.py                       # Streamlit dashboard for live monitoring, simulation history and engineering results
│
├── data/                            # Runtime database and persistent application data
│
├── logs/                            # Sentinel application logs
│
├── sentinel/                        # Main Python application package
│   │
│   ├── adapters/                    # Interfaces for reading solver-specific data
│   │   ├── openfoam/                # OpenFOAM-specific adapters
│   │   │   └── log_parser.py        # Extracts residuals, continuity errors and timing information from solver logs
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
│   │   │   ├── flow.py              # Velocity, pressure, volumetric flow and supported mass-flow calculations
│   │   │   ├── turbulence.py        # Turbulence-related engineering calculations
│   │   │   ├── mesh.py              # Mesh size and mesh-quality calculations
│   │   │   └── __init__.py          # Initializes the calculations package
│   │   │
│   │   ├── registry/                # Central calculation registration system
│   │   │   ├── calculation_registry.py # Defines calculation metadata and the shared calculation registry
│   │   │   └── __init__.py          # Initializes the registry package
│   │   │
│   │   ├── analysis_engine.py       # Coordinates validation and execution of requested engineering calculations
│   │   ├── analysis_validator.py    # Checks whether requested calculations are supported by available case data
│   │   ├── case_inspection_engine.py # Coordinates structured inspection of OpenFOAM case information
│   │   ├── case_inspector.py        # Inspects solution fields, mesh-related information and turbulence models
│   │   ├── field_reader.py          # Reads supported ASCII OpenFOAM solution fields
│   │   ├── field_statistics.py      # Calculates arithmetic and volume-weighted field statistics
│   │   ├── parallel_field_reader.py # Reads and combines fields from decomposed processor directories
│   │   └── physical_properties.py   # Detects available physical properties such as density
│   │
│   ├── monitoring/                  # Independent monitoring of OpenFOAM simulations
│   │   ├── process_detector.py      # Discovers supported OpenFOAM solver processes
│   │   ├── process_monitor.py       # Coordinates process monitoring and log discovery
│   │   ├── log_discovery.py         # Identifies solver log files associated with processes
│   │   ├── log_monitor.py           # Reads new solver log output incrementally
│   │   ├── resource_monitor.py      # Collects CPU, memory and process information
│   │   ├── solver_lifecycle.py      # Determines whether a simulation is running or finished
│   │   ├── live_monitor.py          # Coordinates live monitoring, simulation tracking and analysis submission
│   │   ├── live_loop.py             # Supports repeated live-monitoring operations
│   │   ├── monitor_loop.py          # Provides the monitoring execution loop
│   │   └── __init__.py              # Initializes the monitoring package
│   │
│   ├── postprocessing/              # Reserved for future post-processing and visualization integrations
│   │
│   ├── storage/                     # Persistent simulation data management
│   │   ├── database.py              # Defines and initializes the SQLite database and data tables
│   │   ├── repository.py            # Creates, updates and retrieves simulation and engineering-analysis records
│   │   └── __init__.py              # Initializes the storage package
│   │
│   └── __init__.py                  # Initializes the main Sentinel package
│
├── tests/                           # Automated tests
│   ├── test_case_assessment.py      # Tests simulation assessment functionality
│   ├── test_case_detector.py        # Tests OpenFOAM case detection
│   ├── test_log_parser.py           # Tests solver log parsing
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
git clone https://github.com/Nuhad-Kottampara/OpenFOAM-Sentinel.git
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

Ensure that OpenFOAM is installed and available in the environment where Sentinel will monitor simulations.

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

This allows Sentinel to distinguish between calculations that can be performed, calculations that are unsupported and calculations for which required simulation properties are unavailable.

## 7. Launch Dashboard

Activate the project virtual environment:

```bash
source .venv/bin/activate
```

Launch the Streamlit dashboard:

```bash
python -m streamlit run dashboard/app.py
```

Dashboard address:

```text
http://localhost:8501
```

The dashboard currently provides access to live simulation monitoring, simulation history and engineering-analysis results.

## 8. Engineering Calculation Framework

The engineering framework follows four separate stages:

1. **Configuration:** Reads the engineer's requested results from the YAML configuration.
2. **Capability detection:** Inspects available simulation fields, physical properties and model information.
3. **Validation:** Checks whether the requested calculations can be performed using the available case data.
4. **Execution:** Runs supported calculations through the central calculation registry.

The framework separates calculation implementation from calculation registration and validation.

Each calculation produces a structured result containing its status and available engineering information.

A missing field, property or calculation must never be replaced with an assumed value.

Calculations that cannot be performed are explicitly classified rather than silently omitted or populated with fabricated values.

## 9. Monitoring and Simulation Lifecycle

Sentinel is designed to observe OpenFOAM simulations independently of the solver process.

The monitoring workflow is:

1. Detect supported OpenFOAM solver processes.
2. Identify the associated simulation case and solver log.
3. Collect residuals, continuity information and computational resource data.
4. Track the simulation lifecycle.
5. Detect solver completion.
6. Finalize the simulation record.
7. Submit completed simulations for engineering analysis.
8. Store engineering results and validation information in SQLite.

The monitoring system uses a separate execution workflow for engineering analysis so that the main simulation-monitoring process can continue independently.

SQLite provides persistent storage for simulation records and engineering-analysis results.

## 10. Development Status

**Version:** 0.1 — In Development

Implemented areas include:

- Automatic OpenFOAM process detection.
- Simulation case and log discovery.
- Independent solver monitoring.
- Residual and continuity analysis.
- CPU and memory monitoring.
- Simulation lifecycle tracking.
- SQLite database initialization and repository operations.
- Simulation record creation and retrieval.
- Engineering-analysis result persistence.
- Background engineering-analysis execution.
- Streamlit monitoring dashboard.
- YAML configuration loading and validation.
- OpenFOAM case inspection framework.
- Parallel field reading for supported ASCII fields.
- Volume-weighted field statistics.
- Physical-property detection.
- Flow, turbulence and mesh calculation modules.
- Central calculation registry.
- Engineering calculation validation.
- Structured engineering results and validation summaries.

Some requested calculations and inspection capabilities remain incomplete.

Examples include:

- Wall y+ calculation.
- Wall shear stress calculation.
- Variable-density mass-flow integration.
- Complete boundary-condition inspection.
- Detailed physics and numerical-configuration inspection.
- Dedicated inlet/outlet engineering statistics for all supported quantities.
- Expanded thermal, species and combustion analysis.

The dashboard architecture and persistent historical monitoring experience also require further development.

## 11. Development Principles

1. OpenFOAM remains responsible for CFD computation.
2. Sentinel operates independently of the solver.
3. Existing OpenFOAM workflows must remain unchanged.
4. Missing simulation data must never be fabricated.
5. Engineering calculations must respect physical dimensions and units.
6. Parallel calculations must account for all relevant processors.
7. Numerical convergence must not be confused with physical accuracy.
8. YAML configuration must remain declarative and must not execute arbitrary code.
9. Monitoring, engineering calculations and visualization should remain separate application responsibilities.
10. Simulation and engineering records should remain traceable and reproducible.

## 12. Future Development

- Dedicated inlet and outlet engineering analysis.
- Expanded boundary-condition inspection.
- Expanded physics and model detection.
- Numerical configuration and solver-setting inspection.
- Persistent time-series monitoring data.
- Dedicated simulation archive and historical inspection interface.
- Three-tab dashboard architecture for monitoring, engineering analysis and simulation history.
- Simulation comparison and historical trend visualization.
- Wall y+ and wall shear stress calculations.
- Expanded thermophysical-property detection.
- Variable-density mass-flow calculations.
- Thermal and energy analysis.
- Species transport and combustion analysis.
- ParaView integration.
- Automated engineering reports.
- Expanded OpenFOAM version compatibility.
- Additional solver adapters.
- Remote dashboard access within a local network.

## 13. Author

**Developed by:** Nuhad Kottampara  
**Academic Background:** Master's Student in Aerospace Engineering  
**Institution:** Technical University of Darmstadt, Germany

---

*OpenFOAM Sentinel is an independent engineering software project developed by Nuhad Kottampara.*