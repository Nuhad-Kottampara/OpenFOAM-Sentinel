
from sentinel.engineering.registry.calculation_registry import registry

from sentinel.engineering.case_inspector import (
    inspect_all_solution_fields,
    detect_turbulence_model,
)

from sentinel.engineering.physical_properties import detect_density


class AnalysisValidator:
    """
    Validates requested engineering calculations against
    registered calculations and detected case capabilities.
    """

    def __init__(self, config, case_capabilities=None):
        self.config = config
        self.registry = registry
        self.case_capabilities = case_capabilities or {}

    def detect_case_capabilities(self, case_path):
        """
        Detect available solution fields, metadata,
        turbulence modelling configuration and physical properties.
        """

        # Step 1: Inspect solution fields.
        inspection = inspect_all_solution_fields(case_path)

        if inspection["status"] != "SUCCESS":
            return {
                "status": "INSPECTION_FAILED",
                "reason": inspection,
            }

        field_metadata = inspection["fields"]

        # Step 2: Detect turbulence model.
        turbulence_detection = detect_turbulence_model(case_path)

        # Step 3: Detect physical properties.
        density_detection = detect_density(case_path)

        # Step 4: Store all detected capabilities.
        self.case_capabilities = {
            "available_fields": list(field_metadata.keys()),
            "fields": field_metadata,
            "latest_time": inspection["latest_time"],
            "processors": inspection["processors"],
            "turbulence": turbulence_detection,
            "density": density_detection,
        }

        return {
            "status": "SUCCESS",
            "latest_time": inspection["latest_time"],
            "processors": inspection["processors"],
            "available_fields": list(field_metadata.keys()),
            "turbulence": turbulence_detection,
            "density": density_detection,
        }

    def get_requested_results(self):
        """
        Collect all enabled engineering results from YAML.
        """

        requested = []

        studies = self.config.get("studies", {})

        for study_name, study_settings in studies.items():

            if not study_settings.get("enabled", False):
                continue

            results = study_settings.get("results", {})

            for result_name, enabled in results.items():

                if enabled:
                    requested.append({
                        "study": study_name,
                        "result": result_name,
                    })

        return requested

    def find_calculation(self, study_name, result_name):
        """
        Find a registered calculation for a requested result.
        """

        calculations = self.registry.get_by_study(study_name)

        for calculation in calculations.values():

            if calculation.result_key == result_name:
                return calculation

        return None

    def validate_registered_calculations(self):
        """
        Check whether every requested result has a registered calculation.
        """

        requested = self.get_requested_results()

        validation_results = []

        for item in requested:

            calculation = self.find_calculation(
                item["study"],
                item["result"],
            )

            if calculation is None:
                validation_results.append({
                    **item,
                    "status": "UNSUPPORTED",
                    "reason": "No registered calculation found.",
                })

            else:
                validation_results.append({
                    **item,
                    "status": "REGISTERED",
                    "calculation_id": calculation.calculation_id,
                })

        return validation_results

    def validate_model_compatibility(self, calculation):
        """
        Validate whether the detected turbulence approach
        and model are supported by the calculation.

        Empty compatibility tuples mean no registry-level
        restriction has been defined.
        """

        supported_approaches = calculation.supported_approaches
        supported_models = calculation.supported_models

        # No restrictions defined.
        if not supported_approaches and not supported_models:
            return {
                "status": "COMPATIBLE",
                "reason": "No model compatibility restrictions defined.",
            }

        turbulence = self.case_capabilities.get(
            "turbulence", {}
        )

        if turbulence.get("status") != "SUCCESS":
            return {
                "status": "UNKNOWN",
                "reason": "Turbulence configuration could not be detected.",
                "detected_turbulence": turbulence,
            }

        detected_approach = turbulence.get("approach")
        detected_model = turbulence.get("model")

        # Validate turbulence approach.
        if (
            supported_approaches
            and detected_approach not in supported_approaches
        ):
            return {
                "status": "INCOMPATIBLE_APPROACH",
                "reason": (
                    f"Detected approach '{detected_approach}' "
                    f"is not supported. "
                    f"Supported approaches: {supported_approaches}"
                ),
                "detected_approach": detected_approach,
                "supported_approaches": supported_approaches,
            }

        # Validate turbulence model.
        if (
            supported_models
            and detected_model not in supported_models
        ):
            return {
                "status": "INCOMPATIBLE_MODEL",
                "reason": (
                    f"Detected model '{detected_model}' "
                    f"is not supported. "
                    f"Supported models: {supported_models}"
                ),
                "detected_model": detected_model,
                "supported_models": supported_models,
            }

        return {
            "status": "COMPATIBLE",
            "detected_approach": detected_approach,
            "detected_model": detected_model,
        }

    def validate_required_properties(self, calculation):
        """
        Validate physical properties required by a calculation.

        A property is accepted only when:
        1. It exists in detected case capabilities.
        2. Its availability flag is True.
        3. Its detection status is SUCCESS.
        """

        required_properties = getattr(
            calculation,
            "required_properties",
            (),
        )

        unavailable_properties = {}

        for property_name in required_properties:

            property_data = self.case_capabilities.get(
                property_name
            )

            if not isinstance(property_data, dict):
                unavailable_properties[property_name] = {
                    "reason": "Property was not detected.",
                    "detected": None,
                }
                continue

            if (
                property_data.get("available") is not True
                or property_data.get("status") != "SUCCESS"
            ):
                unavailable_properties[property_name] = {
                    "reason": property_data.get(
                        "reason",
                        "Property is unavailable or not validated.",
                    ),
                    "detected": property_data,
                }

        if unavailable_properties:
            return {
                "status": "UNAVAILABLE_PROPERTIES",
                "unavailable_properties": unavailable_properties,
            }

        return {
            "status": "PROPERTIES_AVAILABLE",
            "validated_properties": list(required_properties),
        }

    def validate_calculation_requirements(self, calculation):
        """
        Validate:
        1. Required fields.
        2. Field classes.
        3. Field dimensions.
        4. Required physical properties.
        5. Turbulence approach compatibility.
        6. Turbulence model compatibility.
        """

        available_fields = self.case_capabilities.get(
            "available_fields", []
        )

        field_metadata = self.case_capabilities.get(
            "fields", {}
        )

        turbulence = self.case_capabilities.get(
            "turbulence", {}
        )

        required_fields = calculation.required_fields

        # Step 1: Check missing fields.
        missing_fields = [
            field
            for field in required_fields
            if field not in available_fields
        ]

        if missing_fields:
            return {
                "status": "MISSING_FIELDS",
                "missing_fields": missing_fields,
                "turbulence": turbulence,
            }

        class_mismatches = {}
        dimension_mismatches = {}
        inconsistent_fields = []

        # Step 2: Validate field metadata.
        for field in required_fields:

            metadata = field_metadata.get(field)

            if metadata is None:
                inconsistent_fields.append(field)
                continue

            if not metadata.get("consistent", False):
                inconsistent_fields.append(field)
                continue

            expected_class = calculation.required_field_classes.get(
                field
            )

            actual_class = metadata.get("class")

            if (
                expected_class is not None
                and actual_class != expected_class
            ):
                class_mismatches[field] = {
                    "expected": expected_class,
                    "actual": actual_class,
                }

            expected_dimensions = calculation.required_dimensions.get(
                field
            )

            actual_dimensions = metadata.get("dimensions")

            if expected_dimensions is not None:

                expected_dimensions = tuple(
                    float(value)
                    for value in expected_dimensions
                )

                if actual_dimensions != expected_dimensions:
                    dimension_mismatches[field] = {
                        "expected": expected_dimensions,
                        "actual": actual_dimensions,
                    }

        if inconsistent_fields:
            return {
                "status": "INCONSISTENT_FIELDS",
                "fields": inconsistent_fields,
                "turbulence": turbulence,
            }

        if class_mismatches:
            return {
                "status": "CLASS_MISMATCH",
                "mismatches": class_mismatches,
                "turbulence": turbulence,
            }

        if dimension_mismatches:
            return {
                "status": "DIMENSION_MISMATCH",
                "mismatches": dimension_mismatches,
                "turbulence": turbulence,
            }

        # Step 3: Validate required physical properties.
        property_validation = self.validate_required_properties(
            calculation
        )

        if property_validation["status"] != "PROPERTIES_AVAILABLE":
            return {
                "status": "UNAVAILABLE_PROPERTIES",
                "property_validation": property_validation,
                "turbulence": turbulence,
            }

        # Step 4: Validate turbulence compatibility.
        compatibility = self.validate_model_compatibility(
            calculation
        )

        if compatibility["status"] != "COMPATIBLE":
            return {
                "status": "MODEL_INCOMPATIBLE",
                "compatibility": compatibility,
                "turbulence": turbulence,
            }

        # Step 5: All requirements passed.
        return {
            "status": "REQUIREMENTS_MET",
            "validated_fields": list(required_fields),
            "validated_properties": property_validation[
                "validated_properties"
            ],
            "compatibility": compatibility,
            "turbulence": turbulence,
        }
