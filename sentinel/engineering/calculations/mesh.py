import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from sentinel.engineering.registry.calculation_registry import (
    CalculationDefinition,
    registry,
)


# ---------------------------------------------------------------------
# Mesh discovery
# ---------------------------------------------------------------------

MESH_FILES = (
    "points",
    "faces",
    "owner",
    "neighbour",
    "boundary",
)


def _get_mesh_directories(case_path):
    """
    Detect serial or decomposed OpenFOAM mesh directories.
    """

    case_path = Path(case_path).expanduser().resolve()

    processor_directories = []

    for directory in case_path.glob("processor[0-9]*"):
        if not directory.is_dir():
            continue

        poly_mesh = directory / "constant" / "polyMesh"

        if poly_mesh.is_dir():
            match = re.fullmatch(r"processor(\d+)", directory.name)

            if match:
                processor_directories.append(
                    (int(match.group(1)), poly_mesh)
                )

    if processor_directories:
        processor_directories.sort(key=lambda item: item[0])

        return {
            "status": "SUCCESS",
            "parallel": True,
            "processor_count": len(processor_directories),
            "directories": [
                directory for _, directory in processor_directories
            ],
        }

    serial_mesh = case_path / "constant" / "polyMesh"

    if serial_mesh.is_dir():
        return {
            "status": "SUCCESS",
            "parallel": False,
            "processor_count": 1,
            "directories": [serial_mesh],
        }

    return {
        "status": "FAILED",
        "message": "No serial or decomposed OpenFOAM mesh was found.",
    }


# ---------------------------------------------------------------------
# Mesh fingerprint and caching
# ---------------------------------------------------------------------

def _mesh_fingerprint(mesh_directories):
    """
    Generate a fingerprint from mesh file sizes and modification times.

    Used to invalidate cached checkMesh results when the mesh changes.
    """

    fingerprint = []

    for directory in mesh_directories:

        for filename in MESH_FILES:
            file_path = directory / filename

            if not file_path.is_file():
                fingerprint.append(
                    (str(file_path), None, None)
                )
                continue

            stat = file_path.stat()

            fingerprint.append(
                (
                    str(file_path),
                    stat.st_size,
                    stat.st_mtime_ns,
                )
            )

    return tuple(fingerprint)


# ---------------------------------------------------------------------
# checkMesh execution
# ---------------------------------------------------------------------

def _execute_check_mesh(case_path):

    case_path = Path(case_path).expanduser().resolve()

    mesh_info = _get_mesh_directories(case_path)

    if mesh_info["status"] != "SUCCESS":
        return mesh_info

    check_mesh_executable = shutil.which("checkMesh")

    if not check_mesh_executable:
        return {
            "status": "FAILED",
            "message": "checkMesh executable was not found in PATH.",
        }

    if mesh_info["parallel"]:
        if not shutil.which("mpirun"):
            return {
                "status": "FAILED",
                "message": "mpirun was not found in PATH.",
            }

    fingerprint = _mesh_fingerprint(
        mesh_info["directories"]
    )

    return _cached_check_mesh(
        str(case_path),
        fingerprint,
        mesh_info["parallel"],
        mesh_info["processor_count"],
        check_mesh_executable,
    )


@lru_cache(maxsize=16)
def _cached_check_mesh(
    case_path,
    fingerprint,
    parallel,
    processor_count,
    check_mesh_executable,
):
    """
    Run checkMesh once for an unchanged mesh.

    Multiple mesh calculations reuse the same result.
    """

    command = []

    if parallel:
        command.extend(
            [
                shutil.which("mpirun"),
                "-np",
                str(processor_count),
            ]
        )

    command.extend(
        [
            check_mesh_executable,
            "-case",
            case_path,
            "-allGeometry",
            "-allTopology",
        ]
    )

    if parallel:
        command.append("-parallel")

    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )

    except subprocess.TimeoutExpired:
        return {
            "status": "FAILED",
            "message": "checkMesh exceeded the 600-second timeout.",
        }

    except OSError as error:
        return {
            "status": "FAILED",
            "message": f"Unable to execute checkMesh: {error}",
        }

    output = (
        completed.stdout or ""
    ) + "\n" + (
        completed.stderr or ""
    )

    if completed.returncode != 0:
        return {
            "status": "FAILED",
            "return_code": completed.returncode,
            "message": "checkMesh returned a non-zero exit code.",
            "output": output[-5000:],
        }

    parsed = _parse_check_mesh_output(output)

    if parsed["mesh_assessment"] != "MESH_OK":
        return {
            "status": "FAILED",
            "message": "checkMesh did not confirm that the mesh is OK.",
            "parsed_results": parsed,
        }

    parsed.update(
        {
            "status": "SUCCESS",
            "processor_count": processor_count,
            "parallel": parallel,
        }
    )

    return parsed


# ---------------------------------------------------------------------
# checkMesh output parsing
# ---------------------------------------------------------------------

def _extract_number(pattern, output, flags=re.IGNORECASE):
    """
    Extract a floating-point number from checkMesh output.

    Supports:
    - Integer values
    - Decimal values
    - Scientific notation
    """

    number_pattern = (
        r"[-+]?"
        r"(?:\d+(?:\.\d*)?|\.\d+)"
        r"(?:[eE][-+]?\d+)?"
    )

    match = re.search(
        pattern.format(number=number_pattern),
        output,
        flags,
    )

    if not match:
        return None

    try:
        return float(match.group(1))
    except (ValueError, IndexError):
        return None


def _parse_check_mesh_output(output):
    """
    Parse engineering metrics from checkMesh output.
    """

    results = {}

    # -------------------------------------------------------------
    # Topology
    # -------------------------------------------------------------

    results["points"] = _extract_number(
        r"\bpoints:\s*({number})",
        output,
    )

    results["faces"] = _extract_number(
        r"\bfaces:\s*({number})",
        output,
    )

    results["internal_faces"] = _extract_number(
        r"\binternal faces:\s*({number})",
        output,
    )

    results["cells"] = _extract_number(
        r"\bcells:\s*({number})",
        output,
    )

    results["boundary_patches"] = _extract_number(
        r"\bboundary patches:\s*({number})",
        output,
    )

    # -------------------------------------------------------------
    # Cell quality
    # -------------------------------------------------------------

    results["maximum_aspect_ratio"] = _extract_number(
        r"\bMax aspect ratio\s*=\s*({number})",
        output,
    )

    results["maximum_non_orthogonality"] = _extract_number(
        r"\bMesh non-orthogonality\s+Max:\s*({number})",
        output,
    )

    results["average_non_orthogonality"] = _extract_number(
        r"\bMesh non-orthogonality\s+Max:\s*"
        r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?"
        r"\s+average:\s*({number})",
        output,
    )

    results["maximum_skewness"] = _extract_number(
        r"\bMax skewness\s*=\s*({number})",
        output,
    )

    results["maximum_cell_openness"] = _extract_number(
        r"\bMax cell openness\s*=\s*({number})",
        output,
    )

    # -------------------------------------------------------------
    # Cell volumes
    # -------------------------------------------------------------

    results["minimum_cell_volume"] = _extract_number(
        r"\bMin volume\s*=\s*({number})",
        output,
    )

    results["maximum_cell_volume"] = _extract_number(
        r"\bMax volume\s*=\s*({number})",
        output,
    )

    results["total_mesh_volume"] = _extract_number(
        r"\bTotal volume\s*=\s*({number})",
        output,
    )

    # -------------------------------------------------------------
    # Overall mesh assessment
    # -------------------------------------------------------------

    if re.search(r"\bMesh OK\.", output, re.IGNORECASE):
        results["mesh_assessment"] = "MESH_OK"

    else:
        results["mesh_assessment"] = "MESH_NOT_OK"

    return results


# ---------------------------------------------------------------------
# Shared mesh results
# ---------------------------------------------------------------------

def _get_mesh_results(case_path):

    return _execute_check_mesh(case_path)


def _validate_metrics(mesh_results, required_metrics):

    if mesh_results.get("status") != "SUCCESS":
        return {
            "status": "FAILED",
            "message": mesh_results.get(
                "message",
                "Mesh inspection failed.",
            ),
        }

    missing_metrics = [
        metric
        for metric in required_metrics
        if mesh_results.get(metric) is None
    ]

    if missing_metrics:
        return {
            "status": "FAILED",
            "message": (
                "Required mesh metrics could not be extracted: "
                + ", ".join(missing_metrics)
            ),
            "missing_metrics": missing_metrics,
        }

    return {
        "status": "SUCCESS",
    }


# ---------------------------------------------------------------------
# Engineering calculations
# ---------------------------------------------------------------------

def calculate_cell_count(case_path):

    mesh_results = _get_mesh_results(case_path)

    validation = _validate_metrics(
        mesh_results,
        ["cells"],
    )

    if validation["status"] != "SUCCESS":
        return validation

    return {
        "status": "SUCCESS",
        "cell_count": int(mesh_results["cells"]),
        "unit": "cells",
        "processor_count": mesh_results["processor_count"],
    }


def calculate_mesh_quality(case_path):

    mesh_results = _get_mesh_results(case_path)

    required_metrics = [
        "maximum_aspect_ratio",
        "maximum_non_orthogonality",
        "average_non_orthogonality",
        "maximum_skewness",
        "minimum_cell_volume",
        "maximum_cell_volume",
        "total_mesh_volume",
    ]

    validation = _validate_metrics(
        mesh_results,
        required_metrics,
    )

    if validation["status"] != "SUCCESS":
        return validation

    return {
        "status": "SUCCESS",
        "assessment": mesh_results["mesh_assessment"],
        "maximum_aspect_ratio": mesh_results["maximum_aspect_ratio"],
        "maximum_non_orthogonality": (
            mesh_results["maximum_non_orthogonality"]
        ),
        "average_non_orthogonality": (
            mesh_results["average_non_orthogonality"]
        ),
        "maximum_skewness": mesh_results["maximum_skewness"],
        "minimum_cell_volume": mesh_results["minimum_cell_volume"],
        "maximum_cell_volume": mesh_results["maximum_cell_volume"],
        "total_mesh_volume": mesh_results["total_mesh_volume"],
        "volume_unit": "m3",
        "processor_count": mesh_results["processor_count"],
    }


def calculate_non_orthogonality(case_path):

    mesh_results = _get_mesh_results(case_path)

    validation = _validate_metrics(
        mesh_results,
        [
            "maximum_non_orthogonality",
            "average_non_orthogonality",
        ],
    )

    if validation["status"] != "SUCCESS":
        return validation

    return {
        "status": "SUCCESS",
        "maximum": mesh_results["maximum_non_orthogonality"],
        "average": mesh_results["average_non_orthogonality"],
        "unit": "degrees",
    }


def calculate_skewness(case_path):

    mesh_results = _get_mesh_results(case_path)

    validation = _validate_metrics(
        mesh_results,
        ["maximum_skewness"],
    )

    if validation["status"] != "SUCCESS":
        return validation

    return {
        "status": "SUCCESS",
        "maximum_skewness": mesh_results["maximum_skewness"],
        "unit": "dimensionless",
    }


def calculate_aspect_ratio(case_path):

    mesh_results = _get_mesh_results(case_path)

    validation = _validate_metrics(
        mesh_results,
        ["maximum_aspect_ratio"],
    )

    if validation["status"] != "SUCCESS":
        return validation

    return {
        "status": "SUCCESS",
        "maximum_aspect_ratio": mesh_results["maximum_aspect_ratio"],
        "unit": "dimensionless",
    }


# ---------------------------------------------------------------------
# Calculation registry
# ---------------------------------------------------------------------

MESH_CALCULATIONS = [
    CalculationDefinition(
        calculation_id="mesh.cell_count",
        study="mesh",
        result_key="cell_count",
        description="Total number of cells in the computational mesh.",
        required_fields=(),
        required_dimensions={},
        required_field_classes={},
        required_capabilities=(),
        output_unit="cells",
        calculate=calculate_cell_count,
    ),

    CalculationDefinition(
        calculation_id="mesh.mesh_quality",
        study="mesh",
        result_key="mesh_quality",
        description="Overall mesh quality and geometric metrics.",
        required_fields=(),
        required_dimensions={},
        required_field_classes={},
        required_capabilities=(),
        output_unit="assessment",
        calculate=calculate_mesh_quality,
    ),

    CalculationDefinition(
        calculation_id="mesh.non_orthogonality",
        study="mesh",
        result_key="non_orthogonality",
        description="Maximum and average mesh non-orthogonality.",
        required_fields=(),
        required_dimensions={},
        required_field_classes={},
        required_capabilities=(),
        output_unit="degrees",
        calculate=calculate_non_orthogonality,
    ),

    CalculationDefinition(
        calculation_id="mesh.skewness",
        study="mesh",
        result_key="skewness",
        description="Maximum mesh skewness.",
        required_fields=(),
        required_dimensions={},
        required_field_classes={},
        required_capabilities=(),
        output_unit="dimensionless",
        calculate=calculate_skewness,
    ),

    CalculationDefinition(
        calculation_id="mesh.aspect_ratio",
        study="mesh",
        result_key="aspect_ratio",
        description="Maximum mesh aspect ratio.",
        required_fields=(),
        required_dimensions={},
        required_field_classes={},
        required_capabilities=(),
        output_unit="dimensionless",
        calculate=calculate_aspect_ratio,
    ),
]


for calculation in MESH_CALCULATIONS:
    if registry.get(calculation.calculation_id) is None:
        registry.register(calculation)