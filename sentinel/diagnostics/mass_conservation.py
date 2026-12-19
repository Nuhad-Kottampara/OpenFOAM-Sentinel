
import re
from pathlib import Path


def extract_patch_flux(phi_file, patch_name):
    """
    Extract and integrate volumetric flux from an OpenFOAM
    surfaceScalarField boundary patch.
    """

    phi_file = Path(phi_file)
    content = phi_file.read_text()

    # Verify that this is a volumetric surface flux field.
    field_class = re.search(
        r"\bclass\s+(\w+)\s*;",
        content
    )

    dimensions = re.search(
        r"\bdimensions\s*\[([^\]]+)\]",
        content
    )

    if not field_class or field_class.group(1) != "surfaceScalarField":
        raise ValueError("The supplied file is not a surfaceScalarField.")

    if not dimensions:
        raise ValueError("Could not identify field dimensions.")

    expected_dimensions = "0 3 -1 0 0 0 0"

    actual_dimensions = " ".join(dimensions.group(1).split())

    if actual_dimensions != expected_dimensions:
        raise ValueError(
            "The field does not have volumetric flux dimensions."
        )

    # Locate the requested boundary patch.
    pattern = (
        rf"\b{re.escape(patch_name)}\s*\{{"
        rf".*?value\s+nonuniform\s+List<scalar>\s+"
        rf"(\d+)\s*\((.*?)\)\s*;"
    )

    match = re.search(pattern, content, re.DOTALL)

    if not match:
        raise ValueError(
            f"Could not extract flux for patch: {patch_name}"
        )

    expected_faces = int(match.group(1))

    flux_values = [
        float(value)
        for value in re.findall(
            r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?",
            match.group(2)
        )
    ]

    if len(flux_values) != expected_faces:
        raise ValueError(
            f"{patch_name}: expected {expected_faces} faces, "
            f"but extracted {len(flux_values)} values."
        )

    return {
        "patch": patch_name,
        "face_count": expected_faces,
        "signed_flux": sum(flux_values),
    }


def calculate_mass_conservation(
    phi_file,
    inlet_patch="inlet",
    outlet_patch="outlet",
    tolerance_percent=0.1,
):
    """
    Assess volumetric flux conservation between inlet and outlet.

    The tolerance is configurable and expressed as a percentage.
    """

    if tolerance_percent < 0:
        raise ValueError("Tolerance cannot be negative.")

    inlet = extract_patch_flux(phi_file, inlet_patch)
    outlet = extract_patch_flux(phi_file, outlet_patch)

    inlet_flow = abs(inlet["signed_flux"])
    outlet_flow = abs(outlet["signed_flux"])

    if inlet_flow == 0:
        raise ValueError("Inlet flow rate is zero.")

    flow_difference = abs(inlet_flow - outlet_flow)

    imbalance_percent = (
        flow_difference / inlet_flow
    ) * 100

    return {
        "inlet": inlet,
        "outlet": outlet,
        "inlet_flow_rate": inlet_flow,
        "outlet_flow_rate": outlet_flow,
        "absolute_flow_difference": flow_difference,
        "imbalance_percent": imbalance_percent,
        "tolerance_percent": tolerance_percent,
        "conservation_satisfied": (
            imbalance_percent <= tolerance_percent
        ),
    }
