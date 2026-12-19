
from pathlib import Path

from sentinel.diagnostics.mass_conservation import (
    calculate_mass_conservation,
)


PHI_FILE = Path(
    "/home/nuhad/OpenFOAM/nuhad-13/run/"
    "turbulent-pipe-expansion-cfd/"
    "sudden-expansion-refined/1390/phi"
)


def test_mass_conservation():

    result = calculate_mass_conservation(
        phi_file=PHI_FILE,
        inlet_patch="inlet",
        outlet_patch="outlet",
        tolerance_percent=0.1,
    )

    print("\nMASS CONSERVATION REPORT")
    print("-------------------------")

    print(
        f"Inlet flow rate: "
        f"{result['inlet_flow_rate']:.10e} m3/s"
    )

    print(
        f"Outlet flow rate: "
        f"{result['outlet_flow_rate']:.10e} m3/s"
    )

    print(
        f"Flow difference: "
        f"{result['absolute_flow_difference']:.10e} m3/s"
    )

    print(
        f"Flow imbalance: "
        f"{result['imbalance_percent']:.8f}%"
    )

    print(
        f"Tolerance: "
        f"{result['tolerance_percent']}%"
    )

    print(
        f"Conservation satisfied: "
        f"{result['conservation_satisfied']}"
    )


if __name__ == "__main__":
    test_mass_conservation()
