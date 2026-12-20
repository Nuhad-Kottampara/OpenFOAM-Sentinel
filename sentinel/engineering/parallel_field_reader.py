from pathlib import Path

from sentinel.engineering.field_reader import read_ascii_internal_field


def read_parallel_field(case_path, field_name, time_name="latest"):
    """
    Read a field from all OpenFOAM processor directories.

    Combines cell-centred and face-based values from individual
    processors into one dataset.

    Validates field class, value type, dimensions and time consistency.
    """

    case_path = Path(case_path)

    if not case_path.is_dir():
        return {
            "status": "INVALID_CASE_PATH",
            "case_path": str(case_path),
        }

    processor_dirs = sorted(
        path for path in case_path.iterdir()
        if path.is_dir()
        and path.name.startswith("processor")
        and path.name[9:].isdigit()
    )

    if not processor_dirs:
        return {
            "status": "NO_PROCESSORS_FOUND",
            "field": field_name,
        }

    processor_data = []

    reference_class = None
    reference_value_type = None
    reference_dimensions = None
    reference_time = None

    for processor_dir in processor_dirs:

        if time_name == "latest":

            time_dirs = [
                path for path in processor_dir.iterdir()
                if path.is_dir()
                and path.name.replace(".", "", 1).isdigit()
            ]

            if not time_dirs:
                return {
                    "status": "TIME_DIRECTORY_NOT_FOUND",
                    "processor": processor_dir.name,
                }

            time_dir = max(
                time_dirs,
                key=lambda path: float(path.name)
            )

        else:
            time_dir = processor_dir / str(time_name)

        if not time_dir.is_dir():
            return {
                "status": "TIME_DIRECTORY_NOT_FOUND",
                "processor": processor_dir.name,
            }

        if reference_time is None:
            reference_time = time_dir.name

        elif time_dir.name != reference_time:
            return {
                "status": "INCONSISTENT_PROCESSOR_TIMES",
                "processor": processor_dir.name,
            }

        field_path = time_dir / field_name

        result = read_ascii_internal_field(field_path)

        if result.get("status") != "SUCCESS":
            return {
                "status": "FIELD_READ_FAILED",
                "processor": processor_dir.name,
                "details": result,
            }

        dimensions = result.get("dimensions")

        if dimensions is None:
            return {
                "status": "FIELD_DIMENSIONS_UNAVAILABLE",
                "processor": processor_dir.name,
                "field": field_name,
            }

        if reference_class is None:
            reference_class = result["class"]
            reference_value_type = result["value_type"]
            reference_dimensions = dimensions

        elif (
            result["class"] != reference_class
            or result["value_type"] != reference_value_type
            or dimensions != reference_dimensions
        ):
            return {
                "status": "INCONSISTENT_FIELD_METADATA",
                "processor": processor_dir.name,
            }

        processor_data.append(result)

    combined_values = []

    for result in processor_data:
        combined_values.extend(result["values"])

    return {
        "status": "SUCCESS",
        "field": field_name,
        "class": reference_class,
        "value_type": reference_value_type,
        "dimensions": reference_dimensions,
        "time": reference_time,
        "processor_count": len(processor_dirs),
        "count": len(combined_values),
        "values": combined_values,
    }