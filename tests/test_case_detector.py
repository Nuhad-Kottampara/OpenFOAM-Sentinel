
from pathlib import Path

from sentinel.core.case_detector import inspect_openfoam_case


PROJECT_ROOT = Path(
    "/home/nuhad/OpenFOAM/nuhad-13/run/"
    "turbulent-pipe-expansion-cfd"
)

CASE_NAMES = [
    "sudden-expansion",
    "sudden-expansion-fine",
    "sudden-expansion-refined",
    "baseline-straight-pipe",
]


def test_cases():

    for case_name in CASE_NAMES:

        case_path = PROJECT_ROOT / case_name

        result = inspect_openfoam_case(case_path)

        print(f"\nCase: {case_name}")

        for check, status in result.items():
            print(f"  {check}: {status}")


if __name__ == "__main__":
    test_cases()
