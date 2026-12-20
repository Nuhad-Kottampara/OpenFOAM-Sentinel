from pathlib import Path

import yaml


class ConfigurationError(Exception):
    """Raised when Sentinel configuration is invalid."""


def load_config(config_path):
    """
    Load the Sentinel YAML configuration file.

    Parameters
    ----------
    config_path : str or Path
        Path to sentinel.yaml.

    Returns
    -------
    dict
        Parsed configuration.
    """

    config_path = Path(config_path)

    if not config_path.exists():
        raise ConfigurationError(
            f"Configuration file not found: {config_path}"
        )

    if not config_path.is_file():
        raise ConfigurationError(
            f"Configuration path is not a file: {config_path}"
        )

    try:
        with config_path.open("r", encoding="utf-8") as file:
            config = yaml.safe_load(file)

    except yaml.YAMLError as error:
        raise ConfigurationError(
            f"Invalid YAML syntax: {error}"
        ) from error

    if not isinstance(config, dict):
        raise ConfigurationError(
            "Configuration must contain a YAML mapping."
        )

    return config

def load_validated_config(config_path):
    """
    Load and validate Sentinel configuration.

    Returns
    -------
    dict
        Validated configuration.
    """

    from sentinel.core.config_validator import validate_config

    config = load_config(config_path)

    errors = validate_config(config)

    if errors:
        raise ConfigurationError(
            "Configuration validation failed:\n"
            + "\n".join(errors)
        )

    return config