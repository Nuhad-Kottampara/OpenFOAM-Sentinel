
from pathlib import Path

from sentinel.diagnostics.case_assessment import assess_case


CASE_DIR = Path(
    "/home/nuhad/OpenFOAM/nuhad-13/run/"
    "turbulent-pipe-expansion-cfd/"
    "sudden-expansion-fine"
)


def test_case_assessment():

    result = assess_case(
        log_file=CASE_DIR / "log.fine",
        phi_file=CASE_DIR / "3000" / "phi",
        mass_tolerance_percent=0.1,
    )

    print("\nOPENFOAM SENTINEL")
    print("=========================")
    print("CASE: sudden-expansion-fine")

    print("\nDIAGNOSTIC FINDINGS")
    print("-------------------------")

    for index, finding in enumerate(result["findings"], start=1):

        print(f"\n{index}. {finding['category']}")
        print(f"Status: {finding['status']}")
        print(f"Message: {finding['message']}")
        print(f"Evidence: {finding['evidence']}")
        print(f"Recommendation: {finding['recommendation']}")
        print(f"Source: {finding['source']}")

    print("\nSUMMARY")
    print("-------------------------")

    for status in [
        "CONFIRMED",
        "OBSERVATION",
        "REVIEW_REQUIRED",
    ]:

        count = sum(
            finding["status"] == status
            for finding in result["findings"]
        )

        print(f"{status}: {count}")


if __name__ == "__main__":
    test_case_assessment()
