from pathlib import Path
import re


def read_ascii_internal_field(field_path):
    """
    Read internalField values and metadata from an ASCII OpenFOAM field.

    Supports:
    - volScalarField
    - volVectorField
    - surfaceScalarField

    Supports nonuniform ASCII fields only.
    """

    field_path = Path(field_path)

    if not field_path.is_file():
        return {
            "status": "NOT_FOUND",
            "field": field_path.name,
        }

    try:
        content = field_path.read_text(
            encoding="utf-8",
            errors="replace"
        )

        format_match = re.search(
            r"\bformat\s+(\w+)\s*;",
            content
        )

        if not format_match or format_match.group(1) != "ascii":
            return {
                "status": "UNSUPPORTED_FORMAT",
                "field": field_path.name,
            }

        class_match = re.search(
            r"\bclass\s+(\w+)\s*;",
            content
        )

        if not class_match:
            return {
                "status": "INVALID_FIELD",
                "field": field_path.name,
            }

        field_class = class_match.group(1)

        if field_class not in {
            "volScalarField",
            "volVectorField",
            "surfaceScalarField",
        }:
            return {
                "status": "UNSUPPORTED_FIELD_CLASS",
                "field": field_path.name,
                "class": field_class,
            }

        dimensions_match = re.search(
            r"\bdimensions\s*\[\s*"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s+"
            r"([-+]?\d+)\s*"
            r"\]\s*;",
            content
        )

        if not dimensions_match:
            return {
                "status": "MISSING_DIMENSIONS",
                "field": field_path.name,
            }

        dimensions = [
            int(value)
            for value in dimensions_match.groups()
        ]

        internal_match = re.search(
            r"\binternalField\s+nonuniform\s+List<"
            r"(scalar|vector)>\s*(\d+)\s*\((.*?)\)\s*;",
            content,
            re.DOTALL
        )

        if not internal_match:
            return {
                "status": "UNSUPPORTED_INTERNAL_FIELD",
                "field": field_path.name,
            }

        value_type = internal_match.group(1)
        expected_count = int(internal_match.group(2))
        raw_values = internal_match.group(3)

        if field_class in {
            "volScalarField",
            "surfaceScalarField",
        } and value_type != "scalar":
            return {
                "status": "FIELD_TYPE_MISMATCH",
                "field": field_path.name,
            }

        if field_class == "volVectorField" and value_type != "vector":
            return {
                "status": "FIELD_TYPE_MISMATCH",
                "field": field_path.name,
            }

        if value_type == "scalar":

            values = [
                float(value)
                for value in re.findall(
                    r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?",
                    raw_values
                )
            ]

        else:

            vector_pattern = (
                r"\(\s*"
                r"([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)\s+"
                r"([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)\s+"
                r"([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)"
                r"\s*\)"
            )

            values = [
                tuple(map(float, match))
                for match in re.findall(vector_pattern, raw_values)
            ]

        if len(values) != expected_count:
            return {
                "status": "VALUE_COUNT_MISMATCH",
                "field": field_path.name,
                "expected": expected_count,
                "actual": len(values),
            }

        return {
            "status": "SUCCESS",
            "field": field_path.name,
            "class": field_class,
            "value_type": value_type,
            "dimensions": dimensions,
            "count": len(values),
            "values": values,
        }

    except (OSError, ValueError) as error:

        return {
            "status": "READ_ERROR",
            "field": field_path.name,
            "error": str(error),
        }