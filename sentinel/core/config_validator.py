class ConfigurationValidationError(Exception):
    """Raised when Sentinel configuration validation fails."""


SUPPORTED_STUDIES = {
    "flow",
    "turbulence",
    "thermal",
    "species",
    "combustion",
    "multiphase",
    "mesh",
}


def validate_config(config):
    """
    Validate the structure and basic values of Sentinel configuration.

    Returns
    -------
    list
        Validation errors. An empty list means the configuration
        passed structural validation.
    """

    errors = []

    # --------------------------------------------------
    # Root validation
    # --------------------------------------------------

    if not isinstance(config, dict):
        return ["Configuration must be a dictionary."]

    required_sections = {
        "config_version",
        "project",
        "case_detection",
        "studies",
        "boundary_analysis",
        "validation",
        "visualization",
        "reporting",
    }

    for section in required_sections:
        if section not in config:
            errors.append(f"Missing required section: {section}")

    if errors:
        return errors

    # --------------------------------------------------
    # Version validation
    # --------------------------------------------------

    if config["config_version"] != 1:
        errors.append("Unsupported configuration version.")

    # --------------------------------------------------
    # Project validation
    # --------------------------------------------------

    project = config["project"]

    if not isinstance(project, dict):
        errors.append("'project' must be a dictionary.")
    elif not isinstance(project.get("name"), str) or not project["name"].strip():
        errors.append("Project name must be a non-empty string.")

    # --------------------------------------------------
    # Case detection validation
    # --------------------------------------------------

    case_detection = config["case_detection"]

    if not isinstance(case_detection, dict):
        errors.append("'case_detection' must be a dictionary.")
    else:
        for name, value in case_detection.items():
            if not isinstance(value, bool):
                errors.append(
                    f"case_detection.{name} must be true or false."
                )

    # --------------------------------------------------
    # Engineering studies validation
    # --------------------------------------------------

    studies = config["studies"]

    if not isinstance(studies, dict):
        errors.append("'studies' must be a dictionary.")
        return errors

    for study_name, study_config in studies.items():

        if study_name not in SUPPORTED_STUDIES:
            errors.append(
                f"Unsupported study: '{study_name}'."
            )
            continue

        if not isinstance(study_config, dict):
            errors.append(
                f"Study '{study_name}' must be a dictionary."
            )
            continue

        enabled = study_config.get("enabled")

        if not isinstance(enabled, bool):
            errors.append(
                f"Study '{study_name}' requires a boolean 'enabled' value."
            )

        results = study_config.get("results")

        if not isinstance(results, dict):
            errors.append(
                f"Study '{study_name}' requires a 'results' dictionary."
            )
            continue

        for result_name, result_enabled in results.items():

            if not isinstance(result_enabled, bool):
                errors.append(
                    f"Result '{study_name}.{result_name}' "
                    "must be true or false."
                )

    # --------------------------------------------------
    # Boundary analysis validation
    # --------------------------------------------------

    boundaries = config["boundary_analysis"]

    if not isinstance(boundaries, dict):
        errors.append("'boundary_analysis' must be a dictionary.")

    # --------------------------------------------------
    # Validation settings
    # --------------------------------------------------

    validation = config["validation"]

    if not isinstance(validation, dict):
        errors.append("'validation' must be a dictionary.")

    # --------------------------------------------------
    # Visualization settings
    # --------------------------------------------------

    visualization = config["visualization"]

    if not isinstance(visualization, dict):
        errors.append("'visualization' must be a dictionary.")
    elif not isinstance(visualization.get("enabled"), bool):
        errors.append("'visualization.enabled' must be true or false.")

    # --------------------------------------------------
    # Reporting settings
    # --------------------------------------------------

    reporting = config["reporting"]

    if not isinstance(reporting, dict):
        errors.append("'reporting' must be a dictionary.")
    elif not isinstance(reporting.get("enabled"), bool):
        errors.append("'reporting.enabled' must be true or false.")

    return errors