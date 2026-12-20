from pathlib import Path
import re


def _is_time_directory(directory):
    """Check whether a directory represents an OpenFOAM time value."""

    if not directory.is_dir():
        return False

    try:
        float(directory.name)
        return True
    except ValueError:
        return False


def _get_processor_directories(case_path):
    """Return all processor directories in an OpenFOAM case."""

    return sorted(
        path for path in Path(case_path).glob("processor*")
        if path.is_dir()
    )


def find_latest_time_directory(case_path):
    """
    Find the latest available solution time directory.

    Supports serial and decomposed parallel cases.
    """

    case_path = Path(case_path)

    processor_dirs = _get_processor_directories(case_path)

    search_path = processor_dirs[0] if processor_dirs else case_path

    if not search_path.is_dir():
        return None

    time_directories = [
        path for path in search_path.iterdir()
        if _is_time_directory(path)
    ]

    if not time_directories:
        return None

    return max(
        time_directories,
        key=lambda path: float(path.name)
    )


def discover_solution_fields(case_path):
    """
    Discover available OpenFOAM solution fields.

    Returns the latest time directory and field filenames.
    """

    case_path = Path(case_path)

    latest_time = find_latest_time_directory(case_path)

    if latest_time is None:
        return {
            "status": "NO_SOLUTION_DATA",
            "latest_time": None,
            "fields": [],
        }

    fields = []

    for field_file in latest_time.iterdir():

        if not field_file.is_file():
            continue

        if field_file.name.startswith(("uniform", ".")):
            continue

        fields.append(field_file.name)

    return {
        "status": "SUCCESS",
        "latest_time": latest_time.name,
        "fields": sorted(fields),
    }


def validate_parallel_fields(case_path):
    """
    Check whether solution fields are consistently available
    across all processor directories.
    """

    case_path = Path(case_path)

    processor_dirs = _get_processor_directories(case_path)

    if not processor_dirs:
        return {
            "status": "SERIAL_CASE",
            "processors": 1,
            "consistent": True,
            "missing_fields": {},
        }

    latest_times = {}

    for processor in processor_dirs:

        latest_time = find_latest_time_directory(processor)

        latest_times[processor.name] = (
            latest_time.name if latest_time else None
        )

    valid_times = [
        time for time in latest_times.values()
        if time is not None
    ]

    if not valid_times:
        return {
            "status": "NO_SOLUTION_DATA",
            "processors": len(processor_dirs),
            "consistent": False,
            "missing_fields": {},
        }

    reference_time = max(valid_times, key=float)

    reference_processor = next(
        processor
        for processor in processor_dirs
        if latest_times[processor.name] == reference_time
    )

    reference_directory = reference_processor / reference_time

    reference_fields = {
        file.name
        for file in reference_directory.iterdir()
        if file.is_file()
        and not file.name.startswith(("uniform", "."))
    }

    missing_fields = {}

    for processor in processor_dirs:

        processor_time = latest_times[processor.name]

        if processor_time is None:
            missing_fields[processor.name] = sorted(reference_fields)
            continue

        processor_directory = processor / processor_time

        processor_fields = {
            file.name
            for file in processor_directory.iterdir()
            if file.is_file()
            and not file.name.startswith(("uniform", "."))
        }

        missing = reference_fields - processor_fields

        if missing:
            missing_fields[processor.name] = sorted(missing)

    same_time = len(set(latest_times.values())) == 1

    return {
        "status": "SUCCESS" if same_time else "INCONSISTENT_TIME",
        "processors": len(processor_dirs),
        "reference_time": reference_time,
        "processor_times": latest_times,
        "consistent": not bool(missing_fields) and same_time,
        "missing_fields": missing_fields,
    }


def inspect_field_metadata(field_path):
    """
    Read metadata from an OpenFOAM field file.

    Extracts:
    - Field name
    - OpenFOAM field class
    - Object name
    - SI dimensions
    - File format

    Supports ASCII field headers.
    """

    field_path = Path(field_path)

    if not field_path.is_file():
        return {
            "status": "NOT_FOUND",
            "field": field_path.name,
        }

    metadata = {
        "field": field_path.name,
        "class": None,
        "location": None,
        "dimensions": None,
        "format": None,
    }

    try:

        with field_path.open(
            "r",
            encoding="utf-8",
            errors="replace"
        ) as file:

            header = file.read(4096)

        class_match = re.search(
            r"\bclass\s+(\w+)\s*;",
            header
        )

        location_match = re.search(
            r"\bobject\s+(\w+)\s*;",
            header
        )

        dimensions_match = re.search(
            r"\bdimensions\s*\[\s*([^\]]+)\s*\]",
            header
        )

        format_match = re.search(
            r"\bformat\s+(\w+)\s*;",
            header
        )

        if class_match:
            metadata["class"] = class_match.group(1)

        if location_match:
            metadata["location"] = location_match.group(1)

        if dimensions_match:

            dimension_values = dimensions_match.group(1).split()

            if len(dimension_values) == 7:

                metadata["dimensions"] = tuple(
                    float(value)
                    for value in dimension_values
                )

        if format_match:
            metadata["format"] = format_match.group(1)

        if not metadata["class"]:
            metadata["status"] = "UNRECOGNIZED"

        elif metadata["dimensions"] is None:
            metadata["status"] = "INCOMPLETE_METADATA"

        else:
            metadata["status"] = "SUCCESS"

    except (OSError, ValueError) as error:

        metadata["status"] = "READ_ERROR"
        metadata["error"] = str(error)

    return metadata


def inspect_all_solution_fields(case_path):
    """
    Inspect solution fields across all processors or a serial case.

    Checks:
    - Field availability
    - Field classes
    - SI dimensions
    - File formats
    - Processor consistency
    - Latest solution time consistency
    """

    case_path = Path(case_path)

    processor_dirs = _get_processor_directories(case_path)

    search_dirs = (
        processor_dirs
        if processor_dirs
        else [case_path]
    )

    processor_results = {}
    processor_times = {}

    for directory in search_dirs:

        latest_time = find_latest_time_directory(directory)

        if latest_time is None:

            processor_results[directory.name] = {}
            processor_times[directory.name] = None

            continue

        processor_times[directory.name] = latest_time.name

        fields = {}

        for field_file in sorted(latest_time.iterdir()):

            if not field_file.is_file():
                continue

            if field_file.name.startswith(("uniform", ".")):
                continue

            fields[field_file.name] = inspect_field_metadata(
                field_file
            )

        processor_results[directory.name] = fields

    valid_times = {
        time
        for time in processor_times.values()
        if time is not None
    }

    if not valid_times:

        return {
            "status": "NO_SOLUTION_DATA",
            "processors": len(search_dirs),
            "processor_times": processor_times,
            "fields": {},
        }

    all_field_names = set()

    for fields in processor_results.values():
        all_field_names.update(fields.keys())

    field_inventory = {}

    for field_name in sorted(all_field_names):

        processor_metadata = {
            processor: fields[field_name]
            for processor, fields in processor_results.items()
            if field_name in fields
        }

        missing_processors = [
            processor
            for processor, fields in processor_results.items()
            if field_name not in fields
        ]

        metadata_values = list(processor_metadata.values())

        classes = {
            metadata["class"]
            for metadata in metadata_values
        }

        dimensions = {
            metadata["dimensions"]
            for metadata in metadata_values
        }

        formats = {
            metadata["format"]
            for metadata in metadata_values
        }

        metadata_valid = all(
            metadata["status"] == "SUCCESS"
            for metadata in metadata_values
        )

        consistent = (
            not missing_processors
            and len(classes) == 1
            and len(dimensions) == 1
            and len(formats) == 1
            and metadata_valid
        )

        reference_metadata = metadata_values[0]

        field_inventory[field_name] = {
            "class": reference_metadata["class"],
            "dimensions": reference_metadata["dimensions"],
            "format": reference_metadata["format"],
            "status": (
                "SUCCESS"
                if metadata_valid
                else "INCOMPLETE_METADATA"
            ),
            "consistent": consistent,
            "missing_processors": missing_processors,
            "processor_metadata": processor_metadata,
        }

    same_time = len(valid_times) == 1 and all(
        time is not None
        for time in processor_times.values()
    )

    return {
        "status": (
            "SUCCESS"
            if same_time
            else "INCONSISTENT_TIME"
        ),
        "processors": len(search_dirs),
        "processor_times": processor_times,
        "latest_time": (
            next(iter(valid_times))
            if same_time
            else None
        ),
        "fields": field_inventory,
    }

# =========================================================
# TURBULENCE MODEL AND SIMULATION APPROACH DETECTION
# =========================================================

def _read_openfoam_dictionary(file_path):
    """
    Read an OpenFOAM dictionary and remove comments.
    """

    file_path = Path(file_path)

    if not file_path.is_file():
        return None

    try:
        content = file_path.read_text(
            encoding="utf-8",
            errors="replace",
        )

        # Remove block comments.
        content = re.sub(
            r"/\*.*?\*/",
            "",
            content,
            flags=re.DOTALL,
        )

        # Remove line comments.
        content = re.sub(
            r"//.*",
            "",
            content,
        )

        return content

    except OSError:
        return None


def _extract_dictionary_value(content, key):
    """
    Extract a simple OpenFOAM dictionary entry.
    """

    if not content:
        return None

    match = re.search(
        rf"\b{re.escape(key)}\s+([^;{{}}]+)\s*;",
        content,
    )

    if match:
        return match.group(1).strip()

    return None


def _extract_dictionary_block(content, block_name):
    """
    Extract a named OpenFOAM dictionary block.
    """

    if not content:
        return None

    match = re.search(
        rf"\b{re.escape(block_name)}\s*\{{",
        content,
    )

    if not match:
        return None

    start = match.end()
    depth = 1

    for index in range(start, len(content)):

        if content[index] == "{":
            depth += 1

        elif content[index] == "}":
            depth -= 1

            if depth == 0:
                return content[start:index]

    return None


def detect_turbulence_model(case_path):
    """
    Detect turbulence modelling configuration.

    Supports:
    - RANS
    - LES
    - Laminar

    Also identifies whether the temporal discretisation
    indicates a steady or transient simulation.

    DNS is never confirmed from the absence of a
    turbulence closure model alone.
    """

    case_path = Path(case_path)

    configuration_files = [
        case_path / "constant" / "turbulenceProperties",
        case_path / "constant" / "momentumTransport",
    ]

    configuration_path = None
    content = None

    for file_path in configuration_files:

        content = _read_openfoam_dictionary(file_path)

        if content is not None:
            configuration_path = file_path
            break

    if content is None:
        return {
            "status": "CONFIGURATION_NOT_FOUND",
            "approach": "UNKNOWN",
            "model": None,
            "turbulence_enabled": None,
            "source": None,
        }

    simulation_type = _extract_dictionary_value(
        content,
        "simulationType",
    )

    if simulation_type is None:
        return {
            "status": "INCOMPLETE_CONFIGURATION",
            "approach": "UNKNOWN",
            "model": None,
            "turbulence_enabled": None,
            "source": str(configuration_path),
        }

    simulation_type = simulation_type.strip()

    model = None
    turbulence_enabled = None

    if simulation_type == "RAS":

        model_block = _extract_dictionary_block(
            content,
            "RAS",
        )

        model = _extract_dictionary_value(
            model_block,
            "model",
        )

        if model is None:
            model = _extract_dictionary_value(
                model_block,
                "RASModel",
            )

        turbulence_value = _extract_dictionary_value(
            model_block,
            "turbulence",
        )

        if turbulence_value is not None:
            turbulence_enabled = (
                turbulence_value.lower() == "on"
            )

        approach = "RANS"

    elif simulation_type == "LES":

        model_block = _extract_dictionary_block(
            content,
            "LES",
        )

        model = _extract_dictionary_value(
            model_block,
            "model",
        )

        turbulence_value = _extract_dictionary_value(
            model_block,
            "turbulence",
        )

        if turbulence_value is not None:
            turbulence_enabled = (
                turbulence_value.lower() == "on"
            )

        approach = "LES"

    elif simulation_type.lower() == "laminar":

        approach = "LAMINAR"
        turbulence_enabled = False

    else:

        return {
            "status": "UNSUPPORTED_APPROACH",
            "approach": "UNKNOWN",
            "simulation_type": simulation_type,
            "model": None,
            "turbulence_enabled": None,
            "source": str(configuration_path),
        }

    # Detect temporal discretisation.
    fv_schemes_path = case_path / "system" / "fvSchemes"

    fv_schemes = _read_openfoam_dictionary(
        fv_schemes_path
    )

    ddt_block = _extract_dictionary_block(
        fv_schemes,
        "ddtSchemes",
    )

    ddt_scheme = _extract_dictionary_value(
        ddt_block,
        "default",
    )

    if ddt_scheme is None:
        temporal_mode = "UNKNOWN"

    elif ddt_scheme.strip() == "steadyState":
        temporal_mode = "STEADY"

    else:
        temporal_mode = "TRANSIENT"

    if approach == "RANS" and temporal_mode == "TRANSIENT":
        simulation_classification = "URANS_CANDIDATE"

    elif approach == "RANS" and temporal_mode == "STEADY":
        simulation_classification = "STEADY_RANS"

    elif approach == "LES" and temporal_mode == "TRANSIENT":
        simulation_classification = "TRANSIENT_LES"

    elif approach == "LES" and temporal_mode == "STEADY":
        simulation_classification = "UNUSUAL_STEADY_LES"

    elif approach == "LAMINAR" and temporal_mode == "TRANSIENT":
        simulation_classification = "TRANSIENT_LAMINAR"

    elif approach == "LAMINAR":
        simulation_classification = "STEADY_LAMINAR"

    else:
        simulation_classification = "UNCLASSIFIED"

    return {
        "status": "SUCCESS",
        "approach": approach,
        "model": model,
        "turbulence_enabled": turbulence_enabled,
        "temporal_mode": temporal_mode,
        "simulation_classification": simulation_classification,
        "ddt_scheme": ddt_scheme,
        "dns_assessment": (
            "NOT_CONFIRMED: DNS requires independent "
            "numerical-resolution and modelling assessment."
        ),
        "source": str(configuration_path),
    }