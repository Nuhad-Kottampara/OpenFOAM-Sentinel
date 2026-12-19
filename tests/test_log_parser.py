from pathlib import Path

from sentinel.adapters.openfoam.log_parser import parse_log_file
from sentinel.diagnostics.convergence import summarize_convergence

LOG_FILE = Path(
    "/home/nuhad/OpenFOAM/nuhad-13/run/"
    "turbulent-pipe-expansion-cfd/"
    "sudden-expansion-refined/log.refined"
)


def validate_log():

    iterations = parse_log_file(LOG_FILE)

    summary = summarize_convergence(iterations)
    print("\nLAST 10 ITERATIONS")
    print("-------------------------")

    for record in iterations[-10:]:

        residuals = {
            solver["field"]: solver["final_residual"]
            for solver in record["solver_records"]
        }

        continuity = record["continuity"]

        print(
            f"Iteration {record['iteration']:4d} | "
            f"p: {residuals.get('p', float('nan')):.3e} | "
            f"Ux: {residuals.get('Ux', float('nan')):.3e} | "
            f"k: {residuals.get('k', float('nan')):.3e} | "
            f"Global: {continuity['global_error']:.3e} | "
            f"Cumulative: {continuity['cumulative_error']:.6f}"
        )

    print("\nCONVERGENCE SUMMARY")
    print("-------------------------")
    print(f"Iterations: {summary['total_iterations']}")

    for field, values in summary["residuals"].items():
        print(
            f"{field}: "
            f"{values['first_final_residual']:.6e} -> "
            f"{values['last_final_residual']:.6e}"
        )

    print("\nFinal continuity:")
    print(summary["final_continuity"])

    expected_fields = {"Ux", "Uy", "Uz", "p", "omega", "k"}

    missing_solver_records = []
    missing_continuity = []
    missing_execution_time = []
    unexpected_fields = []

    for record in iterations:

        iteration = record["iteration"]

        actual_fields = {
            solver["field"]
            for solver in record["solver_records"]
        }

        if actual_fields != expected_fields:
            unexpected_fields.append(
                (iteration, actual_fields)
            )

        if len(record["solver_records"]) != 6:
            missing_solver_records.append(iteration)

        if record["continuity"] is None:
            missing_continuity.append(iteration)

        if record["execution_time_seconds"] is None:
            missing_execution_time.append(iteration)

    print("LOG VALIDATION")
    print("-------------------------")
    print(f"Total iterations: {len(iterations)}")
    print(f"Expected solver fields: {sorted(expected_fields)}")
    print(f"Iterations with incorrect solver fields: {len(unexpected_fields)}")
    print(f"Iterations with incorrect solver count: {len(missing_solver_records)}")
    print(f"Iterations missing continuity data: {len(missing_continuity)}")
    print(f"Iterations missing execution time: {len(missing_execution_time)}")

    if iterations:
        print(f"First iteration: {iterations[0]['time_value']}")
        print(f"Last iteration: {iterations[-1]['time_value']}")

    if not any([
        unexpected_fields,
        missing_solver_records,
        missing_continuity,
        missing_execution_time,
    ]):
        print("\nRESULT: All structural checks passed.")
    else:
        print("\nRESULT: Issues detected. Inspect the records above.")


if __name__ == "__main__":
    validate_log()