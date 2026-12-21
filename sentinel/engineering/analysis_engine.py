
import sentinel.engineering.calculations.flow
import sentinel.engineering.calculations.turbulence
import sentinel.engineering.calculations.mesh

from sentinel.engineering.registry.calculation_registry import registry
from sentinel.engineering.analysis_validator import AnalysisValidator


class AnalysisEngine:
    def __init__(self, config, case_capabilities=None):
        self.config = config
        self.registry = registry

        self.case_capabilities = (
            case_capabilities if case_capabilities else None
        )

        self.validator = AnalysisValidator(
            config,
            case_capabilities=self.case_capabilities,
        )

    def set_case_capabilities(self, case_capabilities):
        if not isinstance(case_capabilities, dict) or not case_capabilities:
            self.case_capabilities = None
            self.validator.case_capabilities = {}
            return

        self.case_capabilities = case_capabilities
        self.validator.set_case_capabilities(case_capabilities)

    def execute_calculation(self, calculation, case_path):
        try:
            result = calculation.calculate(case_path)

            if not isinstance(result, dict):
                return {
                    "calculation_id": calculation.calculation_id,
                    "study": calculation.study,
                    "result_key": calculation.result_key,
                    "status": "FAILED",
                    "unit": calculation.output_unit,
                    "error": "Calculation returned an invalid result format.",
                }

            return {
                "calculation_id": calculation.calculation_id,
                "study": calculation.study,
                "result_key": calculation.result_key,
                "status": result.get("status", "UNKNOWN"),
                "unit": calculation.output_unit,
                "result": result,
            }

        except Exception as error:
            return {
                "calculation_id": calculation.calculation_id,
                "study": calculation.study,
                "result_key": calculation.result_key,
                "status": "FAILED",
                "unit": calculation.output_unit,
                "error": str(error),
            }

    def run(self, case_path, case_capabilities=None):
        case_path = str(case_path)

        requested_results = self.validator.get_requested_results()

        empty_summary = {
            "total_requested": len(requested_results),
            "total_executed": 0,
            "successful": 0,
            "failed": 0,
            "unsupported": 0,
            "invalid": 0,
        }

        if not requested_results:
            return {
                "status": "NO_REQUESTED_CALCULATIONS",
                "case_path": case_path,
                "summary": {
                    "total_requested": 0,
                    "total_executed": 0,
                    "successful": 0,
                    "failed": 0,
                    "unsupported": 0,
                    "invalid": 0,
                },
                "results": [],
            }

        if case_capabilities is not None:
            self.set_case_capabilities(case_capabilities)

        if not self.case_capabilities:
            detection = self.validator.detect_case_capabilities(
                case_path
            )

            if detection["status"] != "SUCCESS":
                return {
                    "status": "CASE_INSPECTION_FAILED",
                    "case_path": case_path,
                    "case_detection": detection,
                    "summary": empty_summary,
                    "results": [],
                }

        else:
            detection = {
                "status": "SUCCESS",
                "source": "PROVIDED_INSPECTION_SNAPSHOT",
                "capabilities": self.case_capabilities,
            }

        results = []

        for item in requested_results:
            study_name = item["study"]
            result_name = item["result"]
            request_id = f"{study_name}.{result_name}"

            calculation = self.validator.find_calculation(
                study_name,
                result_name,
            )

            if calculation is None:
                results.append({
                    "calculation_id": request_id,
                    "study": study_name,
                    "result_key": result_name,
                    "status": "UNSUPPORTED",
                    "reason": "No registered calculation found.",
                })
                continue

            validation = self.validator.validate_calculation_requirements(
                calculation
            )

            if validation["status"] != "REQUIREMENTS_MET":
                validation_status = validation["status"]

                unsupported_statuses = {
                    "UNAVAILABLE_PROPERTIES",
                    "MISSING_FIELDS",
                }

                result_status = (
                    "UNSUPPORTED"
                    if validation_status in unsupported_statuses
                    else "INVALID_REQUIREMENTS"
                )

                results.append({
                    "calculation_id": calculation.calculation_id,
                    "study": study_name,
                    "result_key": result_name,
                    "status": result_status,
                    "validation": validation,
                })
                continue

            execution = self.execute_calculation(
                calculation,
                case_path,
            )

            execution["validation"] = validation
            results.append(execution)

        total_requested = len(requested_results)

        total_executed = sum(
            result["status"] in ("SUCCESS", "FAILED", "UNKNOWN")
            for result in results
        )

        successful = sum(
            result["status"] == "SUCCESS"
            for result in results
        )

        failed = sum(
            result["status"] == "FAILED"
            for result in results
        )

        unsupported = sum(
            result["status"] == "UNSUPPORTED"
            for result in results
        )

        invalid = sum(
            result["status"] == "INVALID_REQUIREMENTS"
            for result in results
        )

        if successful == total_requested:
            overall_status = "SUCCESS"
        elif successful > 0:
            overall_status = "PARTIAL_SUCCESS"
        elif total_executed == 0:
            overall_status = "NO_VALID_CALCULATIONS"
        else:
            overall_status = "FAILED"

        summary = {
            "total_requested": total_requested,
            "total_executed": total_executed,
            "successful": successful,
            "failed": failed,
            "unsupported": unsupported,
            "invalid": invalid,
        }

        return {
            "status": overall_status,
            "case_path": case_path,
            "case_detection": detection,
            "summary": summary,
            "results": results,
        }
