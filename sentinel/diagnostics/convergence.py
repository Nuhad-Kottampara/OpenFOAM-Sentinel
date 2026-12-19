def summarize_convergence(iterations):
    """
    Summarize residual and continuity information
    from a parsed OpenFOAM log.
    """

    if not iterations:
        raise ValueError("No iteration data was provided.")

    first_iteration = iterations[0]
    last_iteration = iterations[-1]

    first_residuals = {
        record["field"]: record["final_residual"]
        for record in first_iteration["solver_records"]
    }

    last_residuals = {
        record["field"]: record["final_residual"]
        for record in last_iteration["solver_records"]
    }

    residual_summary = {}

    for field, final_value in last_residuals.items():

        first_value = first_residuals.get(field)

        if first_value is None:
            continue

        if first_value != 0:
            reduction_factor = first_value / final_value if final_value != 0 else None
        else:
            reduction_factor = None

        residual_summary[field] = {
            "first_final_residual": first_value,
            "last_final_residual": final_value,
            "reduction_factor": reduction_factor,
        }

    continuity = last_iteration["continuity"]

    if continuity is None:
        raise ValueError("Final iteration has no continuity data.")

    return {
        "total_iterations": len(iterations),
        "first_time_value": first_iteration["time_value"],
        "last_time_value": last_iteration["time_value"],
        "residuals": residual_summary,
        "final_continuity": {
            "local_error": continuity["local_error"],
            "global_error": continuity["global_error"],
            "absolute_global_error": abs(continuity["global_error"]),
            "cumulative_error": continuity["cumulative_error"],
        },
    }