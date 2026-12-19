
from pathlib import Path


def is_openfoam_case(case_path):
    """
    Check whether a directory has the basic structure
    of an OpenFOAM case.
    """

    # Convert the supplied path into a Path object
    case_path = Path(case_path)

    # Directories required for basic case recognition
    required_directories = ["0", "constant", "system"]

    # Check each required directory
    for directory in required_directories:

        if not (case_path / directory).is_dir():
            return False

    # All required directories exist
    return True



def inspect_openfoam_case(case_path):
    """
    Inspect the basic configuration and mesh availability
    of an OpenFOAM case.
    """

    case_path = Path(case_path)

    inspection = {
        "case_exists": case_path.is_dir(),
        "control_dict_exists": (
            case_path / "system" / "controlDict"
        ).is_file(),
        "mesh_directory_exists": (
            case_path / "constant" / "polyMesh"
        ).is_dir(),
        "initial_conditions_exist": (
            case_path / "0"
        ).is_dir(),
    }

    return inspection
