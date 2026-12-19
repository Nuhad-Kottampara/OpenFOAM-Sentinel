def extract_solver_records(records):
    """
    Extract valid solver residual records from monitoring records.
    """

    if not records:
        return []

    solver_records = []

    for record in records:

        if record.get("record_type") != "solver":
            continue

        required_fields = [
            "field",
            "initial_residual",
            "final_residual",
        ]

        if not all(key in record for key in required_fields):
            continue

        solver_records.append(record)

    return solver_records


def group_residuals_by_field(records):
    """
    Group final residual values by solver field.
    """

    solver_records = extract_solver_records(records)

    residual_history = {}

    for record in solver_records:

        field = record["field"]
        final_residual = record["final_residual"]

        if field not in residual_history:
            residual_history[field] = []

        residual_history[field].append(final_residual)

    return residual_history


def calculate_residual_reduction(residual_history):
    """
    Calculate first-to-last residual reduction
    for each solver field.
    """

    reduction_summary = {}

    for field, values in residual_history.items():

        if not values:
            continue

        first_residual = values[0]
        last_residual = values[-1]

        if last_residual == 0 or first_residual == 0:
            reduction_factor = None
        else:
            reduction_factor = first_residual / last_residual

        reduction_summary[field] = {
            "first_residual": first_residual,
            "last_residual": last_residual,
            "reduction_factor": reduction_factor,
        }

    return reduction_summary


def calculate_recent_statistics(residual_history, window_size=10):
    """
    Calculate recent residual statistics for each field.
    """

    if window_size < 2:
        raise ValueError("Window size must be at least 2.")

    statistics = {}

    for field, values in residual_history.items():

        if len(values) < 2:
            continue

        recent_values = values[-window_size:]

        statistics[field] = {
            "sample_count": len(recent_values),
            "minimum": min(recent_values),
            "maximum": max(recent_values),
            "mean": sum(recent_values) / len(recent_values),
            "first_recent": recent_values[0],
            "last_recent": recent_values[-1],
        }

    return statistics


def calculate_residual_changes(residual_history):
    """
    Count consecutive residual increases and decreases.
    """

    change_summary = {}

    for field, values in residual_history.items():

        increases = 0
        decreases = 0
        unchanged = 0

        for previous, current in zip(values, values[1:]):

            if current > previous:
                increases += 1

            elif current < previous:
                decreases += 1

            else:
                unchanged += 1

        change_summary[field] = {
            "increases": increases,
            "decreases": decreases,
            "unchanged": unchanged,
            "total_comparisons": max(len(values) - 1, 0),
        }

    return change_summary


def classify_residual_trend(
    residual_history,
    window_size=10,
    dominance_threshold=0.60,
    stagnation_tolerance=0.01,
):
    """
    Classify recent residual behaviour.

    These classifications are heuristic indicators,
    not proof of convergence or divergence.
    """

    if window_size < 3:
        raise ValueError("Window size must be at least 3.")

    if not 0.5 < dominance_threshold <= 1.0:
        raise ValueError(
            "Dominance threshold must be greater than 0.5 "
            "and at most 1.0."
        )

    if stagnation_tolerance < 0:
        raise ValueError("Stagnation tolerance cannot be negative.")

    classifications = {}

    for field, values in residual_history.items():

        recent_values = values[-window_size:]

        if len(recent_values) < 3:
            classifications[field] = "INSUFFICIENT_DATA"
            continue

        changes = calculate_residual_changes({
            field: recent_values
        })[field]

        total = changes["total_comparisons"]

        increase_ratio = changes["increases"] / total
        decrease_ratio = changes["decreases"] / total

        minimum = min(recent_values)
        maximum = max(recent_values)
        mean = sum(recent_values) / len(recent_values)

        relative_range = (
            (maximum - minimum) / mean
            if mean > 0
            else 0
        )

        if relative_range <= stagnation_tolerance:
            trend = "STAGNATING"

        elif increase_ratio > dominance_threshold:
            trend = "INCREASING"

        elif decrease_ratio > dominance_threshold:
            trend = "DECREASING"

        elif (
            changes["increases"] > 0
            and changes["decreases"] > 0
        ):
            trend = "OSCILLATING"

        else:
            trend = "STAGNATING"

        classifications[field] = trend

    return classifications


def analyze_residual_history(records, window_size=10):
    """
    Perform complete residual history analysis.
    """

    solver_records = extract_solver_records(records)

    if not solver_records:
        raise ValueError(
            "No valid solver records were provided."
        )

    residual_history = group_residuals_by_field(solver_records)

    return {
        "residual_history": residual_history,

        "reduction": calculate_residual_reduction(
            residual_history
        ),

        "recent_statistics": calculate_recent_statistics(
            residual_history,
            window_size,
        ),

        "changes": calculate_residual_changes(
            residual_history
        ),

        "classifications": classify_residual_trend(
            residual_history,
            window_size,
        ),
    }


class ResidualAnalyzer:
    """
    Maintain residual history across multiple monitoring scans.
    """

    def __init__(self, window_size=10):

        if window_size < 3:
            raise ValueError("Window size must be at least 3.")

        self.window_size = window_size
        self.records = []

    def update(self, new_records):
        """
        Add newly received solver records.
        """

        valid_records = extract_solver_records(new_records)

        self.records.extend(valid_records)

    def get_history(self):
        """
        Return residual history grouped by solver field.
        """

        return group_residuals_by_field(self.records)

    def analyze(self):
        """
        Analyse the accumulated residual history.
        """

        if not self.records:
            return None

        return analyze_residual_history(
            self.records,
            window_size=self.window_size,
        )
