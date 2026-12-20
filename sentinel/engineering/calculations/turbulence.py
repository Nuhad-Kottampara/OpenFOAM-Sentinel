import math

from sentinel.engineering.parallel_field_reader import read_parallel_field
from sentinel.engineering.field_statistics import (
    calculate_volume_weighted_statistics,
)
from sentinel.engineering.registry.calculation_registry import (
    CalculationDefinition,
    registry,
)


def _calculate_field_statistics(case_path, field_name, time=None):
    """
    Calculate volume-weighted statistics for a turbulence field.
    """

    field_data = read_parallel_field(
        case_path,
        field_name,
        time_name=time or "latest",
    )

    if field_data.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "field": field_name,
            "reason": "Could not read the requested field.",
            "details": field_data,
        }

    volume_data = read_parallel_field(
        case_path,
        "Vc",
        time_name=field_data["time"],
    )

    if volume_data.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "field": field_name,
            "reason": "Cell-volume field Vc is unavailable.",
            "details": volume_data,
        }

    statistics = calculate_volume_weighted_statistics(
        field_data,
        volume_data,
    )

    if statistics.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "field": field_name,
            "reason": "Volume-weighted statistics calculation failed.",
            "details": statistics,
        }

    return {
        "status": "SUCCESS",
        "field": field_name,
        "time": field_data["time"],
        "processor_count": field_data["processor_count"],
        "cell_count": field_data["count"],
        "statistics": statistics,
    }


def calculate_turbulent_kinetic_energy(case_path, time=None):
    """
    Volume-weighted turbulent kinetic energy statistics.

    OpenFOAM field: k
    Unit: m2/s2
    """

    return _calculate_field_statistics(case_path, "k", time)


def calculate_specific_dissipation_rate(case_path, time=None):
    """
    Volume-weighted specific dissipation rate statistics.

    OpenFOAM field: omega
    Unit: 1/s
    """

    return _calculate_field_statistics(case_path, "omega", time)


def calculate_turbulent_viscosity(case_path, time=None):
    """
    Volume-weighted turbulent viscosity statistics.

    OpenFOAM field: nut
    Unit: m2/s
    """

    return _calculate_field_statistics(case_path, "nut", time)


def calculate_turbulence_intensity(case_path, time=None):
    """
    Calculate local turbulence intensity using:

        I = sqrt(2*k/3) / |U| * 100

    The result is calculated cell by cell and summarized
    using volume-weighted statistics.

    OpenFOAM fields:
        U  : velocity
        k  : turbulent kinetic energy
        Vc : cell volume

    Output unit: %
    """

    selected_time = time or "latest"

    velocity_data = read_parallel_field(
        case_path,
        "U",
        time_name=selected_time,
    )

    if velocity_data.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "reason": "Could not read velocity field U.",
            "details": velocity_data,
        }

    selected_time = velocity_data["time"]

    kinetic_energy_data = read_parallel_field(
        case_path,
        "k",
        time_name=selected_time,
    )

    if kinetic_energy_data.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "reason": "Could not read turbulent kinetic energy field k.",
            "details": kinetic_energy_data,
        }

    volume_data = read_parallel_field(
        case_path,
        "Vc",
        time_name=selected_time,
    )

    if volume_data.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "reason": "Could not read cell-volume field Vc.",
            "details": volume_data,
        }

    # ---------------------------------------------------------
    # Validate field consistency
    # ---------------------------------------------------------

    fields = [
        velocity_data,
        kinetic_energy_data,
        volume_data,
    ]

    for field in fields:
        if field["time"] != selected_time:
            return {
                "status": "FAILED",
                "reason": "Input fields do not share the same time.",
            }

        if field["processor_count"] != velocity_data["processor_count"]:
            return {
                "status": "FAILED",
                "reason": "Input fields have inconsistent processor counts.",
            }

        if field["count"] != velocity_data["count"]:
            return {
                "status": "FAILED",
                "reason": "Input fields have inconsistent cell counts.",
            }

    if velocity_data["class"] != "volVectorField":
        return {
            "status": "FAILED",
            "reason": "U must be a volVectorField.",
        }

    if kinetic_energy_data["class"] != "volScalarField":
        return {
            "status": "FAILED",
            "reason": "k must be a volScalarField.",
        }

    if volume_data["class"] != "volScalarField":
        return {
            "status": "FAILED",
            "reason": "Vc must be a volScalarField.",
        }

    # ---------------------------------------------------------
    # Validate physical dimensions
    # ---------------------------------------------------------

    expected_dimensions = {
        "U": (0, 1, -1, 0, 0, 0, 0),
        "k": (0, 2, -2, 0, 0, 0, 0),
        "Vc": (0, 3, 0, 0, 0, 0, 0),
    }

    actual_dimensions = {
        "U": tuple(velocity_data["dimensions"]),
        "k": tuple(kinetic_energy_data["dimensions"]),
        "Vc": tuple(volume_data["dimensions"]),
    }

    for field_name, expected in expected_dimensions.items():
        if actual_dimensions[field_name] != expected:
            return {
                "status": "FAILED",
                "reason": f"Unexpected dimensions for {field_name}.",
                "expected": expected,
                "actual": actual_dimensions[field_name],
            }

    # ---------------------------------------------------------
    # Calculate cell-wise turbulence intensity
    # ---------------------------------------------------------

    velocity_values = velocity_data["values"]
    kinetic_energy_values = kinetic_energy_data["values"]

    intensity_values = []
    zero_velocity_cells = 0

    for velocity, kinetic_energy in zip(
        velocity_values,
        kinetic_energy_values,
    ):

        if len(velocity) != 3:
            return {
                "status": "FAILED",
                "reason": "Invalid velocity vector encountered.",
            }

        u_magnitude = math.sqrt(
            sum(component ** 2 for component in velocity)
        )

        if not math.isfinite(kinetic_energy) or kinetic_energy < 0:
            return {
                "status": "FAILED",
                "reason:": "Invalid turbulent kinetic energy encountered.",
            }

        if u_magnitude <= 1e-12:
            zero_velocity_cells += 1
            continue

        intensity = (
            math.sqrt(2.0 * kinetic_energy / 3.0)
            / u_magnitude
        ) * 100.0

        if not math.isfinite(intensity):
            return {
                "status": "FAILED",
                "reason": "Non-finite turbulence intensity encountered.",
            }

        intensity_values.append(intensity)

    if zero_velocity_cells:
        return {
            "status": "FAILED",
            "reason": (
                "Turbulence intensity is undefined in cells "
                "with zero mean velocity."
            ),
            "zero_velocity_cells": zero_velocity_cells,
            "total_cells": velocity_data["count"],
        }

    # ---------------------------------------------------------
    # Construct derived field
    # ---------------------------------------------------------

    intensity_field = {
        "status": "SUCCESS",
        "field": "turbulence_intensity",
        "class": "volScalarField",
        "value_type": "scalar",
        "dimensions": (0, 0, 0, 0, 0, 0, 0),
        "time": selected_time,
        "processor_count": velocity_data["processor_count"],
        "count": len(intensity_values),
        "values": intensity_values,
    }

    # ---------------------------------------------------------
    # Calculate volume-weighted statistics
    # ---------------------------------------------------------

    statistics = calculate_volume_weighted_statistics(
        intensity_field,
        volume_data,
    )

    if statistics.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "reason": "Turbulence intensity statistics failed.",
            "details": statistics,
        }

    return {
        "status": "SUCCESS",
        "field": "turbulence_intensity",
        "time": selected_time,
        "processor_count": velocity_data["processor_count"],
        "cell_count": velocity_data["count"],
        "unit": "%",
        "method": "Isotropic turbulence approximation",
        "formula": "sqrt(2*k/3)/|U| * 100",
        "statistics": statistics,
    }


# ---------------------------------------------------------
# Register turbulence calculations
# ---------------------------------------------------------

TURBULENCE_CALCULATIONS = [
    CalculationDefinition(
        calculation_id="turbulence.turbulent_kinetic_energy",
        study="turbulence",
        result_key="turbulent_kinetic_energy",
        description="Volume-weighted turbulent kinetic energy statistics.",
        required_fields=("k", "Vc"),
        required_dimensions={
            "k": (0, 2, -2, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "k": "volScalarField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="m2/s2",
        calculate=calculate_turbulent_kinetic_energy,
        supported_approaches=("RANS",),
        supported_models=("kOmegaSST",),
    ),

    CalculationDefinition(
        calculation_id="turbulence.specific_dissipation_rate",
        study="turbulence",
        result_key="specific_dissipation_rate",
        description="Volume-weighted specific dissipation rate statistics.",
        required_fields=("omega", "Vc"),
        required_dimensions={
            "omega": (0, 0, -1, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "omega": "volScalarField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="1/s",
        calculate=calculate_specific_dissipation_rate,
        supported_approaches=("RANS",),
        supported_models=("kOmegaSST",),
    ),

    CalculationDefinition(
        calculation_id="turbulence.turbulent_viscosity",
        study="turbulence",
        result_key="turbulent_viscosity",
        description="Volume-weighted turbulent viscosity statistics.",
        required_fields=("nut", "Vc"),
        required_dimensions={
            "nut": (0, 2, -1, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "nut": "volScalarField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="m2/s",
        calculate=calculate_turbulent_viscosity,
        supported_approaches=("RANS",),
        supported_models=("kOmegaSST",),
    ),

    CalculationDefinition(
        calculation_id="turbulence.turbulence_intensity",
        study="turbulence",
        result_key="turbulence_intensity",
        description="Volume-weighted local turbulence intensity statistics.",
        required_fields=("U", "k", "Vc"),
        required_dimensions={
            "U": (0, 1, -1, 0, 0, 0, 0),
            "k": (0, 2, -2, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "U": "volVectorField",
            "k": "volScalarField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="%",
        calculate=calculate_turbulence_intensity,
        supported_approaches=("RANS",),
        supported_models=("kOmegaSST",),
    ),
]


for calculation in TURBULENCE_CALCULATIONS:
    if registry.get(calculation.calculation_id) is None:
        registry.register(calculation)