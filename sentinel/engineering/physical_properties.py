from pathlib import Path
import math
import re


DENSITY_DIMENSIONS = (1, -3, 0, 0, 0, 0, 0)


def detect_density(case_path):
    """
    Detect density information from an OpenFOAM case.

    Supported sources:
    1. Constant density in transportProperties.
    2. Density solution field (rho).

    Returns a structured result describing availability and source.
    """

    case_path = Path(case_path)

    result = {
        "status": "UNSUPPORTED",
        "available": False,
        "source": None,
        "type": None,
        "value": None,
        "field": None,
        "dimensions": None,
        "unit": "kg/m3",
        "reason": None,
    }

    if not case_path.is_dir():
        result["status"] = "FAILED"
        result["reason"] = "Case directory does not exist."
        return result

    # ---------------------------------------------------------
    # Source 1: Constant density in transportProperties
    # ---------------------------------------------------------

    transport_file = case_path / "constant" / "transportProperties"

    if transport_file.is_file():

        try:
            content = transport_file.read_text(encoding="utf-8")

            content = re.sub(
                r"/\*.*?\*/|//[^\n]*",
                "",
                content,
                flags=re.DOTALL,
            )

            match = re.search(
                r"(?m)^\s*rho\s+"
                r"(?:(\[[^\]]+\])\s*)?"
                r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*;",
                content,
            )

            if match:

                dimensions_text = match.group(1)
                density_value = float(match.group(2))

                if dimensions_text:

                    dimensions = tuple(
                        float(value)
                        for value in dimensions_text.strip("[]").split()
                    )

                    if dimensions != DENSITY_DIMENSIONS:
                        result["status"] = "INVALID"
                        result["reason"] = (
                            "Density entry has incorrect physical dimensions."
                        )
                        return result

                if not math.isfinite(density_value) or density_value <= 0:
                    result["status"] = "INVALID"
                    result["reason"] = "Density must be finite and positive."
                    return result

                result.update({
                    "status": "SUCCESS",
                    "available": True,
                    "source": str(transport_file),
                    "type": "CONSTANT",
                    "value": density_value,
                    "dimensions": list(DENSITY_DIMENSIONS),
                    "reason": "Constant density detected.",
                })

                return result

        except (OSError, ValueError) as error:

            result["status"] = "FAILED"
            result["reason"] = str(error)
            return result

    # ---------------------------------------------------------
    # Source 2: Density solution field
    # ---------------------------------------------------------

    serial_times = [
        directory
        for directory in case_path.iterdir()
        if directory.is_dir()
        and re.fullmatch(r"\d+(?:\.\d+)?", directory.name)
    ]

    processor_directories = sorted(
        directory
        for directory in case_path.glob("processor*")
        if directory.is_dir()
        and re.fullmatch(r"processor\d+", directory.name)
    )

    if processor_directories:

        latest_times = []

        for processor in processor_directories:

            times = [
                directory
                for directory in processor.iterdir()
                if directory.is_dir()
                and re.fullmatch(r"\d+(?:\.\d+)?", directory.name)
            ]

            if not times:
                result["reason"] = (
                    "No solution time directories found in processor."
                )
                return result

            latest_times.append(
                max(times, key=lambda directory: float(directory.name))
            )

        if len(set(directory.name for directory in latest_times)) != 1:
            result["reason"] = (
                "Processor solution times are inconsistent."
            )
            return result

        field_paths = [
            directory / "rho"
            for directory in latest_times
        ]

        if not all(path.is_file() for path in field_paths):
            result["reason"] = (
                "No constant density or complete parallel rho field found."
            )
            return result

        source_paths = field_paths

    else:

        if not serial_times:
            result["reason"] = "No solution time directories found."
            return result

        latest_time = max(
            serial_times,
            key=lambda directory: float(directory.name),
        )

        field_path = latest_time / "rho"

        if not field_path.is_file():
            result["reason"] = (
                "No constant density or rho solution field found."
            )
            return result

        source_paths = [field_path]

    # Validate rho field dimensions on every processor.

    try:

        for field_path in source_paths:

            content = field_path.read_text(
                encoding="utf-8"
            )[:4096]

            dimensions_match = re.search(
                r"dimensions\s*\[([^\]]+)\]",
                content,
            )

            if not dimensions_match:
                result["status"] = "INVALID"
                result["reason"] = (
                    "Density field dimensions could not be established."
                )
                return result

            dimensions = tuple(
                float(value)
                for value in dimensions_match.group(1).split()
            )

            if dimensions != DENSITY_DIMENSIONS:
                result["status"] = "INVALID"
                result["reason"] = (
                    "Density field has incorrect physical dimensions."
                )
                return result

    except (OSError, ValueError) as error:

        result["status"] = "FAILED"
        result["reason"] = str(error)
        return result

    result.update({
        "status": "SUCCESS",
        "available": True,
        "source": [str(path) for path in source_paths],
        "type": "FIELD",
        "field": "rho",
        "dimensions": list(DENSITY_DIMENSIONS),
        "reason": "Density field detected and dimensions validated.",
    })

    return result