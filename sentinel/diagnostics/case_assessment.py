
import re
from pathlib import Path

from sentinel.adapters.openfoam.log_parser import parse_log_file
from sentinel.diagnostics.convergence import summarize_convergence
from sentinel.diagnostics.mass_conservation import (
    calculate_mass_conservation,
)


def create_finding(
    category,
    status,
    message,
    evidence,
    recommendation,
    source,
):
    """
    Create a standardised, traceable diagnostic finding.
    """

    return {
        "category": category,
        "status": status,
        "message": message,
        "evidence": evidence,
        "recommendation": recommendation,
        "source": source,
    }


def assess_case(
    log_file,
    phi_file,
    inlet_patch="inlet",
    outlet_patch="outlet",
    mass_tolerance_percent=0.1,
):
    """
    Combine solver convergence, residual, continuity
    and mass-conservation diagnostics.
    """

    log_file = Path(log_file)
    phi_file = Path(phi_file)

    if not log_file.is_file():
        raise FileNotFoundError(
            f"Solver log not found: {log_file}"
        )

    if not phi_file.is_file():
        raise FileNotFoundError(
            f"Flux field not found: {phi_file}"
        )

    log_text = log_file.read_text(errors="replace")

    # Detect explicit solver convergence.
    convergence_match = re.search(
        r"SIMPLE solution converged in (\d+) iterations",
        log_text,
    )

    solver_reported_convergence = convergence_match is not None

    reported_iterations = (
        int(convergence_match.group(1))
        if convergence_match
        else None
    )

    # Parse solver log and summarise residual behaviour.
    iterations = parse_log_file(log_file)

    convergence_summary = summarize_convergence(iterations)

    # Calculate integrated inlet/outlet volumetric flux balance.
    mass_summary = calculate_mass_conservation(
        phi_file=phi_file,
        inlet_patch=inlet_patch,
        outlet_patch=outlet_patch,
        tolerance_percent=mass_tolerance_percent,
    )

    final_continuity = convergence_summary["final_continuity"]

    findings = []

    # Finding 1: Explicit solver convergence.
    if solver_reported_convergence:

        findings.append(
            create_finding(
                category="SOLVER",
                status="CONFIRMED",
                message="OpenFOAM explicitly reported solver convergence.",
                evidence={
                    "reported_iterations": reported_iterations,
                },
                recommendation=(
                    "Continue with engineering validation. "
                    "Solver convergence alone does not establish "
                    "physical accuracy."
                ),
                source=str(log_file),
            )
        )

    else:

        findings.append(
            create_finding(
                category="SOLVER",
                status="REVIEW_REQUIRED",
                message=(
                    "No explicit SIMPLE convergence statement "
                    "was detected in the solver log."
                ),
                evidence={
                    "parsed_iterations": (
                        convergence_summary["total_iterations"]
                    ),
                },
                recommendation=(
                    "Inspect the solver termination condition "
                    "and residual history."
                ),
                source=str(log_file),
            )
        )

    # Finding 2: Residual reduction.
    residual_evidence = {}

    for field, values in convergence_summary["residuals"].items():

        residual_evidence[field] = {
            "first_final_residual": (
                values["first_final_residual"]
            ),
            "last_final_residual": (
                values["last_final_residual"]
            ),
            "reduction_factor": values["reduction_factor"],
        }

    findings.append(
        create_finding(
            category="RESIDUALS",
            status="OBSERVATION",
            message=(
                "First-to-last residual changes were calculated "
                "for the available solver fields."
            ),
            evidence=residual_evidence,
            recommendation=(
                "Inspect the complete residual history for "
                "oscillations, divergence and stagnation."
            ),
            source=str(log_file),
        )
    )

    # Finding 3: Final continuity measurements.
    findings.append(
        create_finding(
            category="CONTINUITY",
            status="REVIEW_REQUIRED",
            message=(
                "Cumulative continuity requires engineering review. "
                "No acceptance criterion is currently configured."
            ),
            evidence=final_continuity,
            recommendation=(
                "Review cumulative continuity history and compare "
                "it with integrated inlet/outlet flux balance."
            ),
            source=str(log_file),
        )
    )

    # Finding 4: Integrated volumetric flux balance.
    if mass_summary["conservation_satisfied"]:

        mass_status = "CONFIRMED"

        mass_message = (
            "Inlet and outlet volumetric flux imbalance "
            "is within the configured tolerance."
        )

        mass_recommendation = (
            "Retain this result as evidence of volumetric "
            "flow balance at the inspected iteration."
        )

    else:

        mass_status = "REVIEW_REQUIRED"

        mass_message = (
            "Inlet and outlet volumetric flux imbalance "
            "exceeds the configured tolerance."
        )

        mass_recommendation = (
            "Inspect boundary patches, flux values, "
            "and the selected solution time."
        )

    findings.append(
        create_finding(
            category="MASS_CONSERVATION",
            status=mass_status,
            message=mass_message,
            evidence=mass_summary,
            recommendation=mass_recommendation,
            source=str(phi_file),
        )
    )

    return {
        "solver": {
            "reported_convergence": solver_reported_convergence,
            "reported_iterations": reported_iterations,
            "parsed_iterations": convergence_summary[
                "total_iterations"
            ],
        },
        "residuals": convergence_summary["residuals"],
        "continuity": {
            **final_continuity,
            "status": "REVIEW_REQUIRED",
        },
        "mass_conservation": mass_summary,
        "findings": findings,
    }
