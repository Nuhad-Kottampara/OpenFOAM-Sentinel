
from dataclasses import dataclass
from typing import Callable, Any


@dataclass
class CalculationDefinition:
    """
    Defines a registered engineering calculation.
    """

    calculation_id: str
    study: str
    result_key: str
    description: str
    required_fields: tuple
    required_dimensions: dict
    required_field_classes: dict
    required_capabilities: tuple
    output_unit: str
    calculate: Callable

    # Physics and turbulence-model compatibility.
    # Empty tuples mean no registry-level restriction.
    supported_approaches: tuple = ()
    supported_models: tuple = ()

    # Required physical properties.
    # Examples: density, dynamic_viscosity, specific_heat_capacity.
    required_properties: tuple = ()


class CalculationRegistry:
    """
    Central registry for Sentinel engineering calculations.
    """

    def __init__(self):
        self._calculations = {}

    def register(self, definition: CalculationDefinition):
        """
        Register a new engineering calculation.
        """

        if not isinstance(definition, CalculationDefinition):
            raise TypeError(
                "Registration requires a CalculationDefinition."
            )

        calculation_id = definition.calculation_id

        if not calculation_id:
            raise ValueError("Calculation ID cannot be empty.")

        if calculation_id in self._calculations:
            raise ValueError(
                f"Calculation already registered: {calculation_id}"
            )

        self._calculations[calculation_id] = definition

    def get(self, calculation_id: str):
        """
        Retrieve a calculation by its ID.
        """

        return self._calculations.get(calculation_id)

    def get_all(self):
        """
        Return all registered calculations.
        """

        return dict(self._calculations)

    def get_by_study(self, study: str):
        """
        Return calculations belonging to a particular study.
        """

        return {
            calculation_id: definition
            for calculation_id, definition in self._calculations.items()
            if definition.study == study
        }

    def unregister(self, calculation_id: str):
        """
        Remove a registered calculation.
        """

        return self._calculations.pop(calculation_id, None)

    def __len__(self):
        return len(self._calculations)


# Shared registry instance
registry = CalculationRegistry()