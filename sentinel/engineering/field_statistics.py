import math
import statistics


def calculate_field_statistics(field_data):
    """
    Calculate basic statistics for extracted OpenFOAM fields.

    Supports scalar and vector values.

    Results represent the supplied data only.
    They are not automatically volume- or area-weighted.
    """

    if field_data.get("status") != "SUCCESS":
        return {
            "status": "INVALID_FIELD_DATA",
        }

    values = field_data.get("values", [])

    if not values:
        return {
            "status": "EMPTY_FIELD",
        }

    value_type = field_data.get("value_type")

    if value_type == "scalar":

        numeric_values = values

        return {
            "status": "SUCCESS",
            "field": field_data.get("field"),
            "count": len(numeric_values),
            "minimum": min(numeric_values),
            "maximum": max(numeric_values),
            "mean": statistics.fmean(numeric_values),
            "standard_deviation": statistics.pstdev(numeric_values),
            "average_type": "ARITHMETIC",
        }

    if value_type == "vector":

        magnitudes = [
            math.sqrt(x**2 + y**2 + z**2)
            for x, y, z in values
        ]

        return {
            "status": "SUCCESS",
            "field": field_data.get("field"),
            "count": len(values),
            "magnitude_minimum": min(magnitudes),
            "magnitude_maximum": max(magnitudes),
            "magnitude_mean": statistics.fmean(magnitudes),
            "magnitude_standard_deviation": statistics.pstdev(magnitudes),
            "average_type": "ARITHMETIC",
        }

    return {
        "status": "UNSUPPORTED_VALUE_TYPE",
        "value_type": value_type,
    }

def calculate_volume_weighted_statistics(field_data, volume_data):
    """
    Calculate volume-weighted statistics for OpenFOAM cell fields.

    Supports scalar and vector cell-centred fields.

    Validates field class, dimensions, time, processor count,
    data length and numerical values.
    """

    if field_data.get("status") != "SUCCESS":
        return {"status": "INVALID_FIELD_DATA"}

    if volume_data.get("status") != "SUCCESS":
        return {"status": "INVALID_VOLUME_DATA"}

    if field_data.get("class") not in {
        "volScalarField",
        "volVectorField",
    }:
        return {
            "status": "UNSUPPORTED_FIELD_CLASS",
            "class": field_data.get("class"),
        }

    if volume_data.get("class") != "volScalarField":
        return {
            "status": "INVALID_VOLUME_FIELD_CLASS",
            "class": volume_data.get("class"),
        }

    if volume_data.get("dimensions") != [0, 3, 0, 0, 0, 0, 0]:
        return {
            "status": "INVALID_VOLUME_DIMENSIONS",
            "dimensions": volume_data.get("dimensions"),
        }

    if field_data.get("time") != volume_data.get("time"):
        return {
            "status": "TIME_MISMATCH",
            "field_time": field_data.get("time"),
            "volume_time": volume_data.get("time"),
        }

    if field_data.get("processor_count") != volume_data.get("processor_count"):
        return {
            "status": "PROCESSOR_COUNT_MISMATCH",
        }

    values = field_data.get("values", [])
    volumes = volume_data.get("values", [])

    if not values or not volumes:
        return {"status": "EMPTY_FIELD_OR_VOLUME_DATA"}

    if len(values) != len(volumes):
        return {
            "status": "DATA_LENGTH_MISMATCH",
            "field_count": len(values),
            "volume_count": len(volumes),
        }

    if not all(
        isinstance(volume, (int, float))
        and math.isfinite(volume)
        and volume > 0
        for volume in volumes
    ):
        return {"status": "INVALID_CELL_VOLUMES"}

    value_type = field_data.get("value_type")

    if value_type == "scalar":
        numeric_values = values

    elif value_type == "vector":

        try:
            numeric_values = [
                math.sqrt(x**2 + y**2 + z**2)
                for x, y, z in values
            ]
        except (TypeError, ValueError):
            return {"status": "INVALID_VECTOR_DATA"}

    else:
        return {
            "status": "UNSUPPORTED_VALUE_TYPE",
            "value_type": value_type,
        }

    if not all(
        isinstance(value, (int, float))
        and math.isfinite(value)
        for value in numeric_values
    ):
        return {"status": "INVALID_FIELD_VALUES"}

    total_volume = math.fsum(volumes)

    weighted_mean = math.fsum(
        value * volume
        for value, volume in zip(numeric_values, volumes)
    ) / total_volume

    weighted_variance = math.fsum(
        volume * (value - weighted_mean) ** 2
        for value, volume in zip(numeric_values, volumes)
    ) / total_volume

    return {
        "status": "SUCCESS",
        "field": field_data.get("field"),
        "time": field_data.get("time"),
        "processor_count": field_data.get("processor_count"),
        "count": len(numeric_values),
        "total_volume": total_volume,
        "minimum": min(numeric_values),
        "maximum": max(numeric_values),
        "volume_weighted_mean": weighted_mean,
        "volume_weighted_standard_deviation": math.sqrt(
            weighted_variance
        ),
        "average_type": "VOLUME_WEIGHTED",
    }