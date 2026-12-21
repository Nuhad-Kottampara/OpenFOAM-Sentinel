from pathlib import Path
from datetime import datetime, timezone
import logging

from sentinel.core.case_detector import (
    is_openfoam_case,
    inspect_openfoam_case,
)

from sentinel.engineering.case_inspector import (
    inspect_all_solution_fields,
    detect_turbulence_model,
)

from sentinel.engineering.physical_properties import (
    detect_density,
)

from sentinel.engineering.calculations.mesh import (
    _get_mesh_directories,
    _mesh_fingerprint,
    _get_mesh_results,
)


logger = logging.getLogger(__name__)


class CaseInspectionEngine:
    """
    Coordinates automatic inspection of an OpenFOAM case.

    Responsibilities:
    - Inspect case structure.
    - Discover available solution fields.
    - Detect turbulence configuration.
    - Detect physical properties.
    - Inspect mesh structure and quality.
    - Produce a unified capability snapshot.

    This class does not execute engineering calculations.
    """

    def __init__(self, config=None):
        self.config = config or {}

    # ---------------------------------------------------------
    # Configuration
    # ---------------------------------------------------------

    def _inspection_enabled(self, setting):
        """
        Read inspection settings from YAML.

        Missing settings default to enabled.
        """

        case_detection = self.config.get(
            "case_detection",
            {},
        )

        return case_detection.get(setting, True) is True

    # ---------------------------------------------------------
    # Case structure
    # ---------------------------------------------------------

    def inspect_structure(self, case_path):
        """
        Inspect the basic OpenFOAM case structure.
        """

        case_path = Path(case_path).expanduser().resolve()

        if not case_path.is_dir():
            return {
                "status": "FAILED",
                "case_path": str(case_path),
                "reason": "Case directory does not exist.",
            }

        if not is_openfoam_case(case_path):
            return {
                "status": "FAILED",
                "case_path": str(case_path),
                "reason": "Directory is not recognised as an OpenFOAM case.",
            }

        try:
            inspection = inspect_openfoam_case(case_path)

            return {
                "status": "SUCCESS",
                "case_path": str(case_path),
                "details": inspection,
            }

        except Exception as error:
            logger.exception("Case structure inspection failed.")

            return {
                "status": "FAILED",
                "case_path": str(case_path),
                "reason": str(error),
            }

    # ---------------------------------------------------------
    # Solution fields
    # ---------------------------------------------------------

    def inspect_solution_fields(self, case_path):
        """
        Discover available solution fields and metadata.
        """

        if not self._inspection_enabled(
            "inspect_available_fields"
        ):
            return {
                "status": "SKIPPED",
                "reason": "Solution field inspection disabled in configuration.",
                "available_fields": [],
                "fields": {},
                "latest_time": None,
                "processors": 1,
            }

        try:
            inspection = inspect_all_solution_fields(case_path)

            if not isinstance(inspection, dict):
                return {
                    "status": "FAILED",
                    "reason": "Invalid field inspection response.",
                    "available_fields": [],
                    "fields": {},
                    "latest_time": None,
                    "processors": 1,
                }

            if inspection.get("status") != "SUCCESS":
                return {
                    "status": inspection.get(
                        "status",
                        "FAILED",
                    ),
                    "reason": inspection,
                    "available_fields": [],
                    "fields": {},
                    "latest_time": inspection.get("latest_time"),
                    "processors": inspection.get(
                        "processors",
                        1,
                    ),
                }

            fields = inspection.get("fields", {})

            return {
                "status": "SUCCESS",
                "available_fields": list(fields.keys()),
                "fields": fields,
                "latest_time": inspection.get("latest_time"),
                "processors": inspection.get("processors", 1),
            }

        except Exception as error:
            logger.exception("Solution field inspection failed.")

            return {
                "status": "FAILED",
                "reason": str(error),
                "available_fields": [],
                "fields": {},
                "latest_time": None,
                "processors": 1,
            }

    # ---------------------------------------------------------
    # Turbulence
    # ---------------------------------------------------------

    def inspect_turbulence(self, case_path):
        """
        Detect turbulence approach and model.
        """

        if not self._inspection_enabled(
            "detect_turbulence_model"
        ):
            return {
                "status": "SKIPPED",
                "reason": "Turbulence inspection disabled.",
            }

        try:
            result = detect_turbulence_model(case_path)

            if not isinstance(result, dict):
                return {
                    "status": "FAILED",
                    "reason": "Invalid turbulence inspection response.",
                }

            return result

        except Exception as error:
            logger.exception("Turbulence inspection failed.")

            return {
                "status": "FAILED",
                "reason": str(error),
            }

    # ---------------------------------------------------------
    # Physical properties
    # ---------------------------------------------------------

    def inspect_physical_properties(self, case_path):
        """
        Detect supported physical properties.

        Currently supports density detection.
        """

        if not self._inspection_enabled(
            "inspect_material_properties"
        ):
            return {
                "status": "SKIPPED",
                "density": {
                    "status": "SKIPPED",
                    "available": False,
                    "reason": "Material property inspection disabled.",
                },
            }

        try:
            density = detect_density(case_path)

            return {
                "status": density.get(
                    "status",
                    "UNKNOWN",
                ),
                "density": density,
            }

        except Exception as error:
            logger.exception("Physical property inspection failed.")

            return {
                "status": "FAILED",
                "density": {
                    "status": "FAILED",
                    "available": False,
                    "reason": str(error),
                },
            }

    # ---------------------------------------------------------
    # Mesh
    # ---------------------------------------------------------

    def inspect_mesh(self, case_path):
        """
        Inspect mesh structure and, when enabled, mesh quality.

        Structural discovery and checkMesh execution have
        independent statuses.
        """

        if not self._inspection_enabled("inspect_mesh"):
            return {
                "status": "SKIPPED",
                "reason": "Mesh inspection disabled.",
            }

        try:
            mesh_structure = _get_mesh_directories(case_path)

            if mesh_structure.get("status") != "SUCCESS":
                return {
                    "status": "FAILED",
                    "structure": mesh_structure,
                    "quality": {
                        "status": "NOT_EXECUTED",
                    },
                }

            directories = mesh_structure["directories"]

            fingerprint = _mesh_fingerprint(directories)

            structure = {
                "status": "SUCCESS",
                "parallel": mesh_structure["parallel"],
                "processor_count": mesh_structure["processor_count"],
                "directories": [
                    str(directory)
                    for directory in directories
                ],
                "fingerprint": repr(fingerprint),
            }

            quality = {
                "status": "NOT_EXECUTED",
                "reason": "Mesh quality inspection was not requested.",
            }

            # checkMesh is expensive. Execute it only when requested.
            mesh_settings = self.config.get("studies", {}).get(
                "mesh",
                {},
            )

            quality_requested = (
                mesh_settings.get("enabled", False)
                and any(
                    mesh_settings.get("results", {}).values()
                )
            )

            if quality_requested:
                quality = _get_mesh_results(case_path)

            if quality.get("status") == "SUCCESS":
                overall_status = "SUCCESS"
            elif quality_requested:
                overall_status = "PARTIAL_SUCCESS"
            else:
                overall_status = "SUCCESS"

            return {
                "status": overall_status,
                "structure": structure,
                "quality": quality,
            }

        except Exception as error:
            logger.exception("Mesh inspection failed.")

            return {
                "status": "FAILED",
                "reason": str(error),
            }

    # ---------------------------------------------------------
    # Not yet implemented
    # ---------------------------------------------------------

    def inspect_boundary_conditions(self, case_path):
        """
        Boundary-condition inspection will be implemented
        in a subsequent development step.
        """

        return {
            "status": "NOT_IMPLEMENTED",
            "reason": "Boundary-condition inspection is not implemented yet.",
        }

    def inspect_physics(self, case_path):
        """
        Detailed physics classification will be implemented
        in a subsequent development step.
        """

        return {
            "status": "NOT_IMPLEMENTED",
            "reason": "Detailed physics classification is not implemented yet.",
        }

    def inspect_numerical_configuration(self, case_path):
        """
        Numerical configuration inspection will be implemented
        in a subsequent development step.
        """

        return {
            "status": "NOT_IMPLEMENTED",
            "reason": "Numerical configuration inspection is not implemented yet.",
        }

    # ---------------------------------------------------------
    # Main inspection
    # ---------------------------------------------------------

    def inspect_case(self, case_path):
        """
        Perform a complete inspection using currently
        implemented inspection capabilities.
        """

        case_path = Path(case_path).expanduser().resolve()

        inspected_at = datetime.now(
            timezone.utc
        ).isoformat()

        structure = self.inspect_structure(case_path)

        if structure["status"] != "SUCCESS":
            return {
                "status": "FAILED",
                "case_path": str(case_path),
                "inspected_at": inspected_at,
                "structure": structure,
                "capabilities": {},
            }

        fields = self.inspect_solution_fields(case_path)

        turbulence = self.inspect_turbulence(case_path)

        properties = self.inspect_physical_properties(case_path)

        mesh = self.inspect_mesh(case_path)

        boundary_conditions = self.inspect_boundary_conditions(
            case_path
        )

        physics = self.inspect_physics(case_path)

        numerical_configuration = (
            self.inspect_numerical_configuration(case_path)
        )

        capabilities = {
            "available_fields": fields.get(
                "available_fields",
                [],
            ),
            "fields": fields.get("fields", {}),
            "latest_time": fields.get("latest_time"),
            "processors": fields.get("processors", 1),
            "turbulence": turbulence,
            "density": properties.get(
                "density",
                {},
            ),
            "mesh": mesh,
            "boundary_conditions": boundary_conditions,
            "physics": physics,
            "numerical_configuration": numerical_configuration,
        }

        inspection_sections = {
            "structure": structure,
            "solution_fields": fields,
            "turbulence": turbulence,
            "physical_properties": properties,
            "mesh": mesh,
            "boundary_conditions": boundary_conditions,
            "physics": physics,
            "numerical_configuration": numerical_configuration,
        }

        failed_sections = [
            name
            for name, result in inspection_sections.items()
            if isinstance(result, dict)
            and result.get("status") == "FAILED"
        ]

        if failed_sections:
            overall_status = "PARTIAL_SUCCESS"
        else:
            overall_status = "SUCCESS"

        return {
            "status": overall_status,
            "case_path": str(case_path),
            "inspected_at": inspected_at,
            "inspection_sections": inspection_sections,
            "capabilities": capabilities,
        }

    # ---------------------------------------------------------
    # Runtime field refresh
    # ---------------------------------------------------------

    def refresh_solution_fields(self, case_path):
        """
        Refresh only the solution field inventory.

        Static case information and mesh quality are not
        recalculated during runtime field discovery.
        """

        return self.inspect_solution_fields(case_path)