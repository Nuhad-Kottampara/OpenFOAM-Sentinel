import re
import math
from pathlib import Path

from sentinel.engineering.registry.calculation_registry import (
    CalculationDefinition,
    registry,
)

from sentinel.engineering.parallel_field_reader import read_parallel_field
from sentinel.engineering.physical_properties import detect_density

from sentinel.engineering.field_statistics import (
    calculate_volume_weighted_statistics,
)


# ============================================================
# General OpenFOAM file utilities
# ============================================================

_NUMBER_PATTERN = (
    r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)


def _strip_comments(content):
    """Remove C++ style comments from an OpenFOAM dictionary."""

    content = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
    content = re.sub(r"//.*?$", "", content, flags=re.MULTILINE)

    return content


def _extract_list_content(content):
    """
    Extract the contents of an ASCII OpenFOAM list.

    Expected format:
        count
        (
            values
        )
    """

    content = _strip_comments(content)

    match = re.search(r"\b\d+\s*\(", content)

    if not match:
        raise ValueError("Could not identify OpenFOAM list.")

    count_match = re.search(r"\d+", match.group())

    expected_count = int(count_match.group())

    opening = content.find("(", match.start())
    depth = 0

    for index in range(opening, len(content)):

        if content[index] == "(":
            depth += 1

        elif content[index] == ")":
            depth -= 1

            if depth == 0:
                return (
                    expected_count,
                    content[opening + 1:index],
                )

    raise ValueError("Unclosed OpenFOAM list.")


def _extract_dictionary_block(content, block_name):
    """Extract a named dictionary block using brace matching."""

    content = _strip_comments(content)

    match = re.search(
        rf"(?m)^\s*{re.escape(block_name)}\s*\{{",
        content,
    )

    if not match:
        raise ValueError(
            f"Dictionary block not found: {block_name}"
        )

    opening = content.find("{", match.start())
    depth = 0

    for index in range(opening, len(content)):

        if content[index] == "{":
            depth += 1

        elif content[index] == "}":
            depth -= 1

            if depth == 0:
                return content[opening + 1:index]

    raise ValueError(
        f"Unclosed dictionary block: {block_name}"
    )


def _read_ascii_file(file_path):
    """Read an ASCII OpenFOAM file."""

    file_path = Path(file_path)

    if not file_path.is_file():
        raise FileNotFoundError(file_path)

    content = file_path.read_text(encoding="utf-8")

    format_match = re.search(
        r"\bformat\s+(\w+)\s*;",
        content,
    )

    if format_match and format_match.group(1) != "ascii":
        raise ValueError(
            f"Unsupported file format in {file_path}: "
            f"{format_match.group(1)}"
        )

    return content


def _numeric_time_directories(directory):
    """Return numerical time directories."""

    return [
        path
        for path in directory.iterdir()
        if path.is_dir()
        and re.fullmatch(r"\d+(?:\.\d+)?", path.name)
    ]


def _select_time(directory, requested_time):
    """Select a time directory."""

    if requested_time != "latest":

        selected = directory / str(requested_time)

        if not selected.is_dir():
            raise ValueError(
                f"Time directory not found: {selected}"
            )

        return str(requested_time)

    time_directories = _numeric_time_directories(directory)

    if not time_directories:
        raise ValueError(
            f"No numerical time directories in {directory}"
        )

    return max(
        time_directories,
        key=lambda path: float(path.name),
    ).name


def _get_case_directories(case_path):
    """Return processor directories or the serial case directory."""

    case_path = Path(case_path)

    processor_dirs = sorted(
        [
            path
            for path in case_path.glob("processor*")
            if path.is_dir()
            and re.fullmatch(r"processor\d+", path.name)
        ],
        key=lambda path: int(path.name.replace("processor", "")),
    )

    return processor_dirs or [case_path]


# ============================================================
# Existing calculations
# ============================================================

def calculate_volume_weighted_velocity(case_path, time=None):
    """Calculate volume-weighted velocity statistics."""

    selected_time = time if time is not None else "latest"

    velocity = read_parallel_field(
        case_path,
        "U",
        time_name=selected_time,
    )

    volumes = read_parallel_field(
        case_path,
        "Vc",
        time_name=selected_time,
    )

    if velocity["status"] != "SUCCESS":
        return velocity

    if volumes["status"] != "SUCCESS":
        return volumes

    return calculate_volume_weighted_statistics(
        velocity,
        volumes,
    )


def calculate_volume_weighted_pressure(case_path, time=None):
    """Calculate volume-weighted pressure statistics."""

    selected_time = time if time is not None else "latest"

    pressure = read_parallel_field(
        case_path,
        "p",
        time_name=selected_time,
    )

    volumes = read_parallel_field(
        case_path,
        "Vc",
        time_name=selected_time,
    )

    if pressure["status"] != "SUCCESS":
        return pressure

    if volumes["status"] != "SUCCESS":
        return volumes

    return calculate_volume_weighted_statistics(
        pressure,
        volumes,
    )


# ============================================================
# Boundary flux extraction
# ============================================================

def _extract_patch_block(content, patch_name):
    """Extract one top-level boundary patch block."""

    boundary_match = re.search(
        r"\bboundaryField\s*\{",
        content,
    )

    if not boundary_match:
        raise ValueError("boundaryField section not found.")

    start_search = boundary_match.end()

    patch_match = re.search(
        rf"(?m)^\s*{re.escape(patch_name)}\s*\{{",
        content[start_search:],
    )

    if not patch_match:
        raise ValueError(
            f"Patch not found: {patch_name}"
        )

    block_start = start_search + patch_match.start()
    brace_start = content.find("{", block_start)

    depth = 0

    for index in range(brace_start, len(content)):

        if content[index] == "{":
            depth += 1

        elif content[index] == "}":
            depth -= 1

            if depth == 0:
                return content[brace_start + 1:index]

    raise ValueError(
        f"Unclosed boundary block: {patch_name}"
    )


def _extract_patch_values(content, patch_name):
    """Extract numerical flux values from a physical patch."""

    block = _extract_patch_block(
        content,
        patch_name,
    )

    match = re.search(
        r"\bvalue\s+nonuniform\s+List<scalar>\s+"
        r"(\d+)\s*\((.*?)\)\s*;",
        block,
        re.DOTALL,
    )

    if not match:
        raise ValueError(
            f"Unsupported or missing flux representation "
            f"for patch: {patch_name}"
        )

    expected_count = int(match.group(1))

    values = [
        float(value)
        for value in re.findall(
            _NUMBER_PATTERN,
            match.group(2),
        )
    ]

    if len(values) != expected_count:
        raise ValueError(
            f"{patch_name}: expected {expected_count} values, "
            f"found {len(values)}."
        )

    if not all(math.isfinite(value) for value in values):
        raise ValueError(
            f"{patch_name}: non-finite flux values detected."
        )

    return values


def extract_parallel_patch_flux(
    case_path,
    patch_name,
    time="latest",
):
    """Integrate volumetric flux over a patch across all processors."""

    case_path = Path(case_path)
    directories = _get_case_directories(case_path)

    total_flux = 0.0
    total_faces = 0
    contributions = []
    selected_times = []

    for directory in directories:

        try:
            selected_time = _select_time(directory, time)
            selected_times.append(selected_time)

            phi_file = directory / selected_time / "phi"
            content = _read_ascii_file(phi_file)

            field_class = re.search(
                r"\bclass\s+(\w+)\s*;",
                content,
            )

            dimensions = re.search(
                r"\bdimensions\s*\[([^\]]+)\]",
                content,
            )

            if (
                not field_class
                or field_class.group(1) != "surfaceScalarField"
            ):
                raise ValueError(
                    f"Invalid phi field in {directory.name}."
                )

            if not dimensions:
                raise ValueError(
                    "Could not identify phi dimensions."
                )

            actual_dimensions = tuple(
                float(value)
                for value in dimensions.group(1).split()
            )

            expected_dimensions = (0, 3, -1, 0, 0, 0, 0)

            if actual_dimensions != expected_dimensions:
                raise ValueError(
                    "phi does not have volumetric flux dimensions."
                )

            values = _extract_patch_values(
                content,
                patch_name,
            )

            processor_flux = sum(values)

            total_flux += processor_flux
            total_faces += len(values)

            contributions.append({
                "processor": directory.name,
                "face_count": len(values),
                "signed_flux": processor_flux,
            })

        except (ValueError, FileNotFoundError) as error:
            return {
                "status": "FAILED",
                "reason": str(error),
            }

    if len(set(selected_times)) != 1:
        return {
            "status": "FAILED",
            "reason": "Processors do not share the same selected time.",
            "processor_times": selected_times,
        }

    if total_faces == 0:
        return {
            "status": "FAILED",
            "reason": f"No faces found for patch {patch_name}.",
        }

    return {
        "status": "SUCCESS",
        "patch": patch_name,
        "face_count": total_faces,
        "signed_flux": total_flux,
        "flow_rate": abs(total_flux),
        "time": selected_times[0],
        "processor_count": len(directories),
        "processor_contributions": contributions,
        "unit": "m3/s",
    }


# ============================================================
# Volumetric flow calculations
# ============================================================

def calculate_volumetric_flow_rate(
    case_path,
    time=None,
    inlet_patch="inlet",
    outlet_patch="outlet",
):
    """Calculate inlet and outlet volumetric flow rates."""

    selected_time = time if time is not None else "latest"

    inlet = extract_parallel_patch_flux(
        case_path,
        inlet_patch,
        selected_time,
    )

    if inlet["status"] != "SUCCESS":
        return inlet

    outlet = extract_parallel_patch_flux(
        case_path,
        outlet_patch,
        selected_time,
    )

    if outlet["status"] != "SUCCESS":
        return outlet

    return {
        "status": "SUCCESS",
        "inlet": inlet,
        "outlet": outlet,
        "inlet_flow_rate": inlet["flow_rate"],
        "outlet_flow_rate": outlet["flow_rate"],
        "unit": "m3/s",
    }



def calculate_mass_flow_rate(
    case_path,
    time=None,
    inlet_patch="inlet",
    outlet_patch="outlet",
):
    """
    Calculate inlet and outlet mass-flow rates using constant density.

    Variable-density rho fields are deliberately not supported yet because
    they require face-level density interpolation and integration.
    """

    density = detect_density(case_path)

    if density.get("status") != "SUCCESS" or not density.get("available"):
        return {
            "status": (
                "FAILED"
                if density.get("status") in ("FAILED", "INVALID")
                else "UNSUPPORTED"
            ),
            "reason": density.get(
                "reason",
                "A valid density source is unavailable.",
            ),
            "density": density,
            "unit": "kg/s",
        }

    if density.get("type") != "CONSTANT":
        return {
            "status": "UNSUPPORTED",
            "reason": (
                "Variable-density mass flow is not implemented. "
                "Face-level density interpolation is required."
            ),
            "density": density,
            "unit": "kg/s",
        }

    density_value = density.get("value")

    if (
        not isinstance(density_value, (int, float))
        or not math.isfinite(density_value)
        or density_value <= 0
    ):
        return {
            "status": "FAILED",
            "reason": "Detected constant density is not finite and positive.",
            "density": density,
            "unit": "kg/s",
        }

    selected_time = time if time is not None else "latest"

    inlet = extract_parallel_patch_flux(
        case_path,
        inlet_patch,
        selected_time,
    )
    if inlet.get("status") != "SUCCESS":
        return inlet

    outlet = extract_parallel_patch_flux(
        case_path,
        outlet_patch,
        selected_time,
    )
    if outlet.get("status") != "SUCCESS":
        return outlet

    if inlet.get("time") != outlet.get("time"):
        return {
            "status": "FAILED",
            "reason": "Inlet and outlet flux times do not match.",
            "inlet_time": inlet.get("time"),
            "outlet_time": outlet.get("time"),
            "unit": "kg/s",
        }

    inlet_signed_mass_flow = density_value * inlet["signed_flux"]
    outlet_signed_mass_flow = density_value * outlet["signed_flux"]

    inlet_contributions = [
        {
            **contribution,
            "signed_mass_flow_rate": density_value * contribution["signed_flux"],
            "mass_flow_rate": abs(density_value * contribution["signed_flux"]),
        }
        for contribution in inlet["processor_contributions"]
    ]
    outlet_contributions = [
        {
            **contribution,
            "signed_mass_flow_rate": density_value * contribution["signed_flux"],
            "mass_flow_rate": abs(density_value * contribution["signed_flux"]),
        }
        for contribution in outlet["processor_contributions"]
    ]

    return {
        "status": "SUCCESS",
        "time": inlet["time"],
        "density": {
            "value": density_value,
            "unit": "kg/m3",
            "type": "CONSTANT",
            "source": density.get("source"),
        },
        "inlet": {
            "patch": inlet_patch,
            "signed_mass_flow_rate": inlet_signed_mass_flow,
            "mass_flow_rate": abs(inlet_signed_mass_flow),
            "unit": "kg/s",
            "volumetric_flow": inlet,
            "processor_contributions": inlet_contributions,
        },
        "outlet": {
            "patch": outlet_patch,
            "signed_mass_flow_rate": outlet_signed_mass_flow,
            "mass_flow_rate": abs(outlet_signed_mass_flow),
            "unit": "kg/s",
            "volumetric_flow": outlet,
            "processor_contributions": outlet_contributions,
        },
        "inlet_mass_flow_rate": abs(inlet_signed_mass_flow),
        "outlet_mass_flow_rate": abs(outlet_signed_mass_flow),
        "inlet_signed_mass_flow_rate": inlet_signed_mass_flow,
        "outlet_signed_mass_flow_rate": outlet_signed_mass_flow,
        "unit": "kg/s",
        "method": "CONSTANT_DENSITY_TIMES_INTEGRATED_VOLUMETRIC_FLUX",
    }


def calculate_volumetric_flow_balance(
    case_path,
    time=None,
    tolerance_percent=0.1,
):
    """Calculate volumetric flow imbalance between inlet and outlet."""

    if tolerance_percent < 0:
        return {
            "status": "FAILED",
            "reason": "Tolerance cannot be negative.",
        }

    flow = calculate_volumetric_flow_rate(
        case_path,
        time=time,
    )

    if flow["status"] != "SUCCESS":
        return flow

    inlet_flow = flow["inlet_flow_rate"]
    outlet_flow = flow["outlet_flow_rate"]

    if inlet_flow == 0:
        return {
            "status": "FAILED",
            "reason": "Inlet flow rate is zero.",
        }

    difference = abs(inlet_flow - outlet_flow)

    imbalance = (
        difference / inlet_flow
    ) * 100

    return {
        "status": "SUCCESS",
        "inlet_flow_rate": inlet_flow,
        "outlet_flow_rate": outlet_flow,
        "absolute_flow_difference": difference,
        "imbalance_percent": imbalance,
        "tolerance_percent": tolerance_percent,
        "conservation_satisfied": (
            imbalance <= tolerance_percent
        ),
        "unit": "%",
        "flow_data": flow,
    }


# ============================================================
# Mesh geometry readers for pressure-drop calculation
# ============================================================

def _read_points(file_path):
    """Read an ASCII OpenFOAM points file."""

    content = _read_ascii_file(file_path)

    expected_count, body = _extract_list_content(content)

    points = re.findall(
        rf"\(\s*({_NUMBER_PATTERN})\s+"
        rf"({_NUMBER_PATTERN})\s+"
        rf"({_NUMBER_PATTERN})\s*\)",
        body,
    )

    if len(points) != expected_count:
        raise ValueError(
            f"Points count mismatch in {file_path}: "
            f"expected {expected_count}, found {len(points)}."
        )

    return [
        tuple(float(component) for component in point)
        for point in points
    ]


def _read_faces(file_path):
    """Read an ASCII OpenFOAM faceList."""

    content = _read_ascii_file(file_path)

    expected_count, body = _extract_list_content(content)

    faces = []

    for match in re.finditer(
        r"(\d+)\s*\(([^()]*)\)",
        body,
    ):
        face = [
            int(value)
            for value in re.findall(r"\d+", match.group(2))
        ]

        if len(face) != int(match.group(1)):
            raise ValueError(
                f"Invalid face definition in {file_path}."
            )

        faces.append(face)

    if len(faces) != expected_count:
        raise ValueError(
            f"Face count mismatch in {file_path}: "
            f"expected {expected_count}, found {len(faces)}."
        )

    return faces


def _read_owner(file_path):
    """Read an ASCII OpenFOAM owner labelList."""

    content = _read_ascii_file(file_path)

    expected_count, body = _extract_list_content(content)

    owners = [
        int(value)
        for value in re.findall(r"-?\d+", body)
    ]

    if len(owners) != expected_count:
        raise ValueError(
            f"Owner count mismatch in {file_path}: "
            f"expected {expected_count}, found {len(owners)}."
        )

    if any(owner < 0 for owner in owners):
        raise ValueError("Negative owner cell index detected.")

    return owners


def _read_patch_metadata(boundary_file, patch_name):
    """Read startFace and nFaces from a mesh boundary dictionary."""

    content = _read_ascii_file(boundary_file)

    boundary_match = re.search(
        r"(?m)^\s*\d+\s*\(",
        _strip_comments(content),
    )

    if not boundary_match:
        raise ValueError("Invalid polyMesh boundary file.")

    content = _strip_comments(content)

    patch_match = re.search(
        rf"(?m)^\s*{re.escape(patch_name)}\s*\{{",
        content,
    )

    if not patch_match:
        raise ValueError(
            f"Mesh patch not found: {patch_name}"
        )

    block = _extract_dictionary_block(
        content,
        patch_name,
    )

    start_face = re.search(
        r"\bstartFace\s+(\d+)\s*;",
        block,
    )

    n_faces = re.search(
        r"\bnFaces\s+(\d+)\s*;",
        block,
    )

    if not start_face or not n_faces:
        raise ValueError(
            f"Missing startFace or nFaces for {patch_name}."
        )

    return {
        "start_face": int(start_face.group(1)),
        "n_faces": int(n_faces.group(1)),
    }


def _calculate_polygon_area(points, face):
    """
    Calculate polygon area using triangulation around the first vertex.

    Supports planar polygon faces with three or more vertices.
    """

    if len(face) < 3:
        raise ValueError("A face must have at least three vertices.")

    vertices = []

    for point_index in face:

        if point_index < 0 or point_index >= len(points):
            raise ValueError(
                f"Invalid point index: {point_index}"
            )

        vertices.append(points[point_index])

    origin = vertices[0]

    area_vector = [0.0, 0.0, 0.0]

    for index in range(1, len(vertices) - 1):

        a = [
            vertices[index][axis] - origin[axis]
            for axis in range(3)
        ]

        b = [
            vertices[index + 1][axis] - origin[axis]
            for axis in range(3)
        ]

        cross = (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

        for axis in range(3):
            area_vector[axis] += 0.5 * cross[axis]

    area = math.sqrt(
        sum(component ** 2 for component in area_vector)
    )

    if not math.isfinite(area) or area <= 0:
        raise ValueError("Invalid or zero face area.")

    return area


# ============================================================
# Pressure field readers
# ============================================================

def _read_internal_pressure(content):
    """Read internalField nonuniform scalar pressure values."""

    match = re.search(
        r"\binternalField\s+nonuniform\s+List<scalar>\s+"
        r"(\d+)\s*\((.*?)\)\s*;",
        content,
        re.DOTALL,
    )

    if not match:
        raise ValueError(
            "Unsupported pressure internalField representation. "
            "Expected ASCII nonuniform List<scalar>."
        )

    expected_count = int(match.group(1))

    values = [
        float(value)
        for value in re.findall(
            _NUMBER_PATTERN,
            match.group(2),
        )
    ]

    if len(values) != expected_count:
        raise ValueError(
            f"Pressure internalField count mismatch: "
            f"expected {expected_count}, found {len(values)}."
        )

    if not all(math.isfinite(value) for value in values):
        raise ValueError(
            "Non-finite internal pressure values detected."
        )

    return values


def _read_boundary_pressure(content, patch_name, owner_values):
    """
    Obtain pressure values for a patch.

    Supported conditions:
      - zeroGradient: use adjacent owner-cell pressure.
      - fixedValue: use uniform or nonuniform prescribed values.
    """

    block = _extract_patch_block(
        content,
        patch_name,
    )

    condition = re.search(
        r"\btype\s+(\w+)\s*;",
        block,
    )

    if not condition:
        raise ValueError(
            f"Missing boundary condition for {patch_name}."
        )

    condition_type = condition.group(1)

    if condition_type == "zeroGradient":
        return {
            "condition": condition_type,
            "values": owner_values,
        }

    if condition_type == "fixedValue":

        uniform = re.search(
            rf"\bvalue\s+uniform\s+({_NUMBER_PATTERN})\s*;",
            block,
        )

        if uniform:
            value = float(uniform.group(1))

            if not math.isfinite(value):
                raise ValueError(
                    f"Invalid uniform pressure on {patch_name}."
                )

            return {
                "condition": condition_type,
                "values": [value] * len(owner_values),
            }

        nonuniform = re.search(
            r"\bvalue\s+nonuniform\s+List<scalar>\s+"
            r"(\d+)\s*\((.*?)\)\s*;",
            block,
            re.DOTALL,
        )

        if nonuniform:

            expected_count = int(nonuniform.group(1))

            values = [
                float(value)
                for value in re.findall(
                    _NUMBER_PATTERN,
                    nonuniform.group(2),
                )
            ]

            if len(values) != expected_count:
                raise ValueError(
                    f"Boundary pressure count mismatch on {patch_name}."
                )

            if expected_count != len(owner_values):
                raise ValueError(
                    f"Boundary pressure count does not match mesh "
                    f"face count on {patch_name}."
                )

            if not all(math.isfinite(value) for value in values):
                raise ValueError(
                    f"Non-finite boundary pressure on {patch_name}."
                )

            return {
                "condition": condition_type,
                "values": values,
            }

        raise ValueError(
            f"Unsupported fixedValue representation on {patch_name}."
        )

    raise ValueError(
        f"Unsupported pressure boundary condition "
        f"{condition_type} on {patch_name}. "
        "Only zeroGradient and fixedValue are currently supported."
    )


# ============================================================
# Area-weighted patch pressure
# ============================================================

def extract_parallel_patch_pressure(
    case_path,
    patch_name,
    time="latest",
):
    """
    Calculate area-weighted pressure on a physical boundary patch.

    Supports:
      - Serial cases.
      - Decomposed cases.
      - ASCII mesh files.
      - zeroGradient and fixedValue pressure conditions.
    """

    case_path = Path(case_path)
    directories = _get_case_directories(case_path)

    total_area = 0.0
    pressure_area_sum = 0.0
    total_faces = 0
    contributions = []
    selected_times = []

    for directory in directories:

        try:
            selected_time = _select_time(directory, time)
            selected_times.append(selected_time)

            mesh_directory = (
                directory / "constant" / "polyMesh"
            )

            time_directory = directory / selected_time

            pressure_file = time_directory / "p"

            boundary_file = mesh_directory / "boundary"
            points_file = mesh_directory / "points"
            faces_file = mesh_directory / "faces"
            owner_file = mesh_directory / "owner"

            pressure_content = _read_ascii_file(
                pressure_file
            )

            field_class = re.search(
                r"\bclass\s+(\w+)\s*;",
                pressure_content,
            )

            dimensions = re.search(
                r"\bdimensions\s*\[([^\]]+)\]",
                pressure_content,
            )

            if (
                not field_class
                or field_class.group(1) != "volScalarField"
            ):
                raise ValueError(
                    f"Invalid pressure field in {directory.name}."
                )

            if not dimensions:
                raise ValueError(
                    "Could not identify pressure dimensions."
                )

            pressure_dimensions = tuple(
                float(value)
                for value in dimensions.group(1).split()
            )

            expected_dimensions = (0, 2, -2, 0, 0, 0, 0)

            if pressure_dimensions != expected_dimensions:
                raise ValueError(
                    "Pressure field does not have the expected "
                    "kinematic pressure dimensions."
                )

            patch_metadata = _read_patch_metadata(
                boundary_file,
                patch_name,
            )

            start_face = patch_metadata["start_face"]
            n_faces = patch_metadata["n_faces"]

            if n_faces == 0:
                contributions.append({
                    "processor": directory.name,
                    "face_count": 0,
                    "area": 0.0,
                    "pressure_area_sum": 0.0,
                })
                continue

            points = _read_points(points_file)
            faces = _read_faces(faces_file)
            owners = _read_owner(owner_file)

            internal_pressure = _read_internal_pressure(
                pressure_content
            )

            end_face = start_face + n_faces

            if end_face > len(faces):
                raise ValueError(
                    f"Patch face range exceeds faces list "
                    f"on {directory.name}."
                )

            if end_face > len(owners):
                raise ValueError(
                    f"Patch face range exceeds owner list "
                    f"on {directory.name}."
                )

            patch_faces = faces[start_face:end_face]

            owner_cells = owners[start_face:end_face]

            if any(
                cell >= len(internal_pressure)
                for cell in owner_cells
            ):
                raise ValueError(
                    f"Invalid owner cell index on {directory.name}."
                )

            owner_pressures = [
                internal_pressure[cell]
                for cell in owner_cells
            ]

            boundary_pressure = _read_boundary_pressure(
                pressure_content,
                patch_name,
                owner_pressures,
            )

            pressure_values = boundary_pressure["values"]

            if len(pressure_values) != n_faces:
                raise ValueError(
                    f"Pressure and mesh face counts differ "
                    f"on {directory.name}."
                )

            processor_area = 0.0
            processor_pressure_area = 0.0

            for face, pressure_value in zip(
                patch_faces,
                pressure_values,
            ):

                area = _calculate_polygon_area(
                    points,
                    face,
                )

                processor_area += area
                processor_pressure_area += (
                    pressure_value * area
                )

            total_area += processor_area
            pressure_area_sum += processor_pressure_area
            total_faces += n_faces

            contributions.append({
                "processor": directory.name,
                "face_count": n_faces,
                "area": processor_area,
                "pressure_area_sum": processor_pressure_area,
                "boundary_condition": boundary_pressure["condition"],
            })

        except (
            ValueError,
            FileNotFoundError,
            IndexError,
        ) as error:

            return {
                "status": "FAILED",
                "patch": patch_name,
                "reason": str(error),
                "processor": directory.name,
            }

    if len(set(selected_times)) != 1:
        return {
            "status": "FAILED",
            "reason": (
                "Processors do not share the same selected time."
            ),
            "processor_times": selected_times,
        }

    if total_faces == 0 or total_area <= 0:
        return {
            "status": "FAILED",
            "patch": patch_name,
            "reason": (
                f"No valid faces or area found for patch {patch_name}."
            ),
        }

    average_pressure = pressure_area_sum / total_area

    return {
        "status": "SUCCESS",
        "patch": patch_name,
        "time": selected_times[0],
        "face_count": total_faces,
        "total_area": total_area,
        "area_weighted_pressure": average_pressure,
        "boundary_condition": next(
            (
                contribution.get("boundary_condition")
                for contribution in contributions
                if contribution.get("face_count", 0) > 0
                and contribution.get("boundary_condition") is not None
            ),
            None,
        ),
        "processor_count": len(directories),
        "processor_contributions": contributions,
        "unit": "m2/s2",
    }


# ============================================================
# Pressure-drop calculation
# ============================================================

def calculate_pressure_drop(
    case_path,
    time=None,
    inlet_patch="inlet",
    outlet_patch="outlet",
):
    """
    Calculate area-weighted inlet-to-outlet kinematic pressure drop.

    Positive result:
        Mean inlet pressure > mean outlet pressure.

    Negative result:
        Mean outlet pressure > mean inlet pressure.
    """

    selected_time = time if time is not None else "latest"

    inlet = extract_parallel_patch_pressure(
        case_path,
        inlet_patch,
        selected_time,
    )

    if inlet["status"] != "SUCCESS":
        return inlet

    outlet = extract_parallel_patch_pressure(
        case_path,
        outlet_patch,
        selected_time,
    )

    if outlet["status"] != "SUCCESS":
        return outlet

    if inlet["time"] != outlet["time"]:
        return {
            "status": "FAILED",
            "reason": "Inlet and outlet pressure times do not match.",
        }

    inlet_pressure = inlet["area_weighted_pressure"]
    outlet_pressure = outlet["area_weighted_pressure"]

    pressure_difference = (
        inlet_pressure - outlet_pressure
    )

    return {
        "status": "SUCCESS",
        "field": "pressure_drop",
        "time": selected_time if selected_time != "latest" else inlet["time"],
        "inlet_patch": inlet_patch,
        "outlet_patch": outlet_patch,
        "inlet_pressure": inlet_pressure,
        "outlet_pressure": outlet_pressure,
        "pressure_drop": pressure_difference,
        "unit": "m2/s2",
        "pressure_type": "KINEMATIC_PRESSURE",
        "method": "AREA_WEIGHTED_PATCH_AVERAGE",
        "inlet_data": inlet,
        "outlet_data": outlet,
    }


# ============================================================
# Calculation registrations
# ============================================================

def _register_calculation(definition):
    """Register a calculation without duplicate registrations."""

    if registry.get(definition.calculation_id) is None:
        registry.register(definition)


_register_calculation(
    CalculationDefinition(
        calculation_id="volume_weighted_velocity",
        study="flow",
        result_key="velocity",
        description="Calculate volume-weighted velocity statistics.",
        required_fields=("U", "Vc"),
        required_dimensions={
            "U": (0, 1, -1, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "U": "volVectorField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="m/s",
        calculate=calculate_volume_weighted_velocity,
    )
)

_register_calculation(
    CalculationDefinition(
        calculation_id="volume_weighted_pressure",
        study="flow",
        result_key="pressure",
        description="Calculate volume-weighted pressure statistics.",
        required_fields=("p", "Vc"),
        required_dimensions={
            "p": (0, 2, -2, 0, 0, 0, 0),
            "Vc": (0, 3, 0, 0, 0, 0, 0),
        },
        required_field_classes={
            "p": "volScalarField",
            "Vc": "volScalarField",
        },
        required_capabilities=(),
        output_unit="m2/s2",
        calculate=calculate_volume_weighted_pressure,
    )
)

_register_calculation(
    CalculationDefinition(
        calculation_id="volumetric_flow_rate",
        study="flow",
        result_key="volumetric_flow_rate",
        description="Calculate inlet and outlet volumetric flow rates.",
        required_fields=("phi",),
        required_dimensions={
            "phi": (0, 3, -1, 0, 0, 0, 0),
        },
        required_field_classes={
            "phi": "surfaceScalarField",
        },
        required_capabilities=(),
        output_unit="m3/s",
        calculate=calculate_volumetric_flow_rate,
    )
)

_register_calculation(
    CalculationDefinition(
        calculation_id="volumetric_flow_balance",
        study="flow",
        result_key="flow_balance",
        description="Assess volumetric flow balance between inlet and outlet.",
        required_fields=("phi",),
        required_dimensions={
            "phi": (0, 3, -1, 0, 0, 0, 0),
        },
        required_field_classes={
            "phi": "surfaceScalarField",
        },
        required_capabilities=(),
        output_unit="%",
        calculate=calculate_volumetric_flow_balance,
    )
)

_register_calculation(
    CalculationDefinition(
        calculation_id="kinematic_pressure_drop",
        study="flow",
        result_key="pressure_drop",
        description=(
            "Calculate area-weighted inlet-to-outlet "
            "kinematic pressure drop."
        ),
        required_fields=("p",),
        required_dimensions={
            "p": (0, 2, -2, 0, 0, 0, 0),
        },
        required_field_classes={
            "p": "volScalarField",
        },
        required_capabilities=(),
        output_unit="m2/s2",
        calculate=calculate_pressure_drop,
    )
)

# ============================================================
# Total-pressure analysis
# ============================================================

def _read_internal_velocity(content):
    """Read ASCII nonuniform volVectorField internal values."""

    match = re.search(
        r"\binternalField\s+nonuniform\s+List<vector>\s+"
        r"(\d+)\s*\((.*?)\)\s*;",
        content,
        re.DOTALL,
    )

    if not match:
        raise ValueError(
            "Unsupported velocity internalField representation."
        )

    expected_count = int(match.group(1))

    vectors = re.findall(
        rf"\(\s*({_NUMBER_PATTERN})\s+"
        rf"({_NUMBER_PATTERN})\s+"
        rf"({_NUMBER_PATTERN})\s*\)",
        match.group(2),
    )

    if len(vectors) != expected_count:
        raise ValueError(
            f"Velocity count mismatch: expected {expected_count}, "
            f"found {len(vectors)}."
        )

    values = [
        tuple(float(component) for component in vector)
        for vector in vectors
    ]

    if not all(
        math.isfinite(component)
        for vector in values
        for component in vector
    ):
        raise ValueError("Non-finite velocity values detected.")

    return values


def _read_boundary_velocity(content, patch_name, owner_values):
    """Read velocity values for zeroGradient or fixedValue patches."""

    block = _extract_patch_block(content, patch_name)

    condition = re.search(r"\btype\s+(\w+)\s*;", block)

    if not condition:
        raise ValueError(
            f"Missing velocity boundary condition: {patch_name}"
        )

    condition_type = condition.group(1)

    if condition_type == "zeroGradient":
        return {
            "condition": condition_type,
            "values": owner_values,
        }

    if condition_type == "fixedValue":

        uniform = re.search(
            rf"\bvalue\s+uniform\s*"
            rf"\(\s*({_NUMBER_PATTERN})\s+"
            rf"({_NUMBER_PATTERN})\s+"
            rf"({_NUMBER_PATTERN})\s*\)\s*;",
            block,
        )

        if uniform:
            vector = tuple(
                float(value) for value in uniform.groups()
            )

            return {
                "condition": condition_type,
                "values": [vector] * len(owner_values),
            }

        nonuniform = re.search(
            r"\bvalue\s+nonuniform\s+List<vector>\s+"
            r"(\d+)\s*\((.*?)\)\s*;",
            block,
            re.DOTALL,
        )

        if nonuniform:
            expected_count = int(nonuniform.group(1))

            vectors = re.findall(
                rf"\(\s*({_NUMBER_PATTERN})\s+"
                rf"({_NUMBER_PATTERN})\s+"
                rf"({_NUMBER_PATTERN})\s*\)",
                nonuniform.group(2),
            )

            if expected_count != len(owner_values):
                raise ValueError(
                    f"Velocity boundary face count mismatch: "
                    f"{patch_name}"
                )

            if len(vectors) != expected_count:
                raise ValueError(
                    f"Invalid nonuniform velocity values: {patch_name}"
                )

            values = [
                tuple(float(component) for component in vector)
                for vector in vectors
            ]

            return {
                "condition": condition_type,
                "values": values,
            }

    raise ValueError(
        f"Unsupported velocity boundary condition "
        f"{condition_type} on {patch_name}."
    )


def extract_parallel_patch_total_pressure(
    case_path,
    patch_name,
    time="latest",
):
    """
    Calculate area-weighted total pressure on a boundary patch.

    p_total = p + 0.5 * |U|^2

    Pressure must be kinematic pressure.
    """

    case_path = Path(case_path)
    directories = _get_case_directories(case_path)

    total_area = 0.0
    total_pressure_area_sum = 0.0
    total_faces = 0
    selected_times = []
    contributions = []

    for directory in directories:

        try:
            selected_time = _select_time(directory, time)
            selected_times.append(selected_time)

            mesh_directory = directory / "constant" / "polyMesh"
            time_directory = directory / selected_time

            p_content = _read_ascii_file(time_directory / "p")
            u_content = _read_ascii_file(time_directory / "U")

            p_dimensions = re.search(
                r"\bdimensions\s*\[([^\]]+)\]",
                p_content,
            )

            u_dimensions = re.search(
                r"\bdimensions\s*\[([^\]]+)\]",
                u_content,
            )

            if not p_dimensions or not u_dimensions:
                raise ValueError("Missing field dimensions.")

            if tuple(map(float, p_dimensions.group(1).split())) != (
                0, 2, -2, 0, 0, 0, 0
            ):
                raise ValueError("Pressure is not kinematic pressure.")

            if tuple(map(float, u_dimensions.group(1).split())) != (
                0, 1, -1, 0, 0, 0, 0
            ):
                raise ValueError("Velocity dimensions are not m/s.")

            patch = _read_patch_metadata(
                mesh_directory / "boundary",
                patch_name,
            )

            start_face = patch["start_face"]
            n_faces = patch["n_faces"]

            if n_faces == 0:
                contributions.append({
                    "processor": directory.name,
                    "face_count": 0,
                    "area": 0.0,
                })
                continue

            points = _read_points(mesh_directory / "points")
            faces = _read_faces(mesh_directory / "faces")
            owners = _read_owner(mesh_directory / "owner")

            p_internal = _read_internal_pressure(p_content)
            u_internal = _read_internal_velocity(u_content)

            end_face = start_face + n_faces

            patch_faces = faces[start_face:end_face]
            owner_cells = owners[start_face:end_face]

            if len(patch_faces) != n_faces:
                raise ValueError("Mesh face count mismatch.")

            if any(
                cell >= len(p_internal) or cell >= len(u_internal)
                for cell in owner_cells
            ):
                raise ValueError("Invalid owner-cell index.")

            owner_p = [p_internal[cell] for cell in owner_cells]
            owner_u = [u_internal[cell] for cell in owner_cells]

            boundary_p = _read_boundary_pressure(
                p_content, patch_name, owner_p
            )

            boundary_u = _read_boundary_velocity(
                u_content, patch_name, owner_u
            )

            if (
                boundary_p["condition"] != "zeroGradient"
                and boundary_p["condition"] != "fixedValue"
            ):
                raise ValueError("Unsupported pressure condition.")

            if len(boundary_p["values"]) != n_faces:
                raise ValueError("Pressure boundary count mismatch.")

            if len(boundary_u["values"]) != n_faces:
                raise ValueError("Velocity boundary count mismatch.")

            processor_area = 0.0
            processor_pressure_sum = 0.0

            for face, pressure, velocity in zip(
                patch_faces,
                boundary_p["values"],
                boundary_u["values"],
            ):

                area = _calculate_polygon_area(points, face)

                velocity_squared = sum(
                    component ** 2 for component in velocity
                )

                total_pressure = pressure + 0.5 * velocity_squared

                processor_area += area
                processor_pressure_sum += total_pressure * area

            total_area += processor_area
            total_pressure_area_sum += processor_pressure_sum
            total_faces += n_faces

            contributions.append({
                "processor": directory.name,
                "face_count": n_faces,
                "area": processor_area,
                "total_pressure_area_sum": processor_pressure_sum,
            })

        except (ValueError, FileNotFoundError, IndexError) as error:
            return {
                "status": "FAILED",
                "patch": patch_name,
                "reason": str(error),
                "processor": directory.name,
            }

    if len(set(selected_times)) != 1:
        return {
            "status": "FAILED",
            "reason": "Processor times do not match.",
        }

    if total_faces == 0 or total_area <= 0:
        return {
            "status": "FAILED",
            "reason": f"No valid faces found on {patch_name}.",
        }

    return {
        "status": "SUCCESS",
        "patch": patch_name,
        "time": selected_times[0],
        "face_count": total_faces,
        "total_area": total_area,
        "area_weighted_total_pressure": (
            total_pressure_area_sum / total_area
        ),
        "processor_count": len(directories),
        "processor_contributions": contributions,
        "unit": "m2/s2",
    }


def calculate_total_pressure_drop(
    case_path,
    time=None,
    inlet_patch="inlet",
    outlet_patch="outlet",
):
    """Calculate inlet-to-outlet area-weighted total-pressure difference."""

    selected_time = time if time is not None else "latest"

    inlet = extract_parallel_patch_total_pressure(
        case_path, inlet_patch, selected_time
    )

    if inlet["status"] != "SUCCESS":
        return inlet

    outlet = extract_parallel_patch_total_pressure(
        case_path, outlet_patch, selected_time
    )

    if outlet["status"] != "SUCCESS":
        return outlet

    inlet_pressure = inlet["area_weighted_total_pressure"]
    outlet_pressure = outlet["area_weighted_total_pressure"]

    difference = inlet_pressure - outlet_pressure

    return {
        "status": "SUCCESS",
        "field": "total_pressure_drop",
        "time": inlet["time"],
        "inlet_total_pressure": inlet_pressure,
        "outlet_total_pressure": outlet_pressure,
        "total_pressure_drop": difference,
        "interpretation": (
            "TOTAL_PRESSURE_LOSS"
            if difference > 0
            else "TOTAL_PRESSURE_RISE"
            if difference < 0
            else "ZERO_DIFFERENCE"
        ),
        "unit": "m2/s2",
        "method": "AREA_WEIGHTED_BOUNDARY_TOTAL_PRESSURE",
        "inlet_data": inlet,
        "outlet_data": outlet,
    }


_register_calculation(
    CalculationDefinition(
        calculation_id="total_pressure_drop",
        study="flow",
        result_key="total_pressure_drop",
        description="Calculate area-weighted inlet-to-outlet total-pressure difference.",
        required_fields=("p", "U"),
        required_dimensions={
            "p": (0, 2, -2, 0, 0, 0, 0),
            "U": (0, 1, -1, 0, 0, 0, 0),
        },
        required_field_classes={
            "p": "volScalarField",
            "U": "volVectorField",
        },
        required_capabilities=(),
        output_unit="m2/s2",
        calculate=calculate_total_pressure_drop,
    )
)


_register_calculation(
    CalculationDefinition(
        calculation_id="mass_flow_rate",
        study="flow",
        result_key="mass_flow_rate",
        description=(
            "Calculate inlet and outlet mass-flow rates using "
            "a detected constant density."
        ),
        required_fields=("phi",),
        required_dimensions={
            "phi": (0, 3, -1, 0, 0, 0, 0),
        },
        required_field_classes={
            "phi": "surfaceScalarField",
        },
        required_capabilities=(),
        required_properties=("density",),
        output_unit="kg/s",
        calculate=calculate_mass_flow_rate,
    )
)
