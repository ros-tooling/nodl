# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Parameter transformations shared by code generators."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, TypeVar, cast

from nodl_schema.parameters import validate_parameter_names

T = TypeVar('T')


def _validate_maps(parameters: Mapping[str, Any]) -> None:
    """Check generate_parameter_library maps after all includes have been merged."""
    maps: dict[str, str] = {}
    for name in parameters:
        if '__map_' not in name:
            continue
        match = re.fullmatch(r'(.+)\.__map_([A-Za-z_][A-Za-z0-9_]*)\..+', name)
        if not match or name.count('__map_') != 1:
            raise ValueError(f'invalid mapped parameter {name!r}: expected group.__map_<keys>.field')
        group, key = match.groups()
        maps[group] = key

    for group, key in maps.items():
        declaration = parameters.get(key)
        if not isinstance(declaration, Mapping) or declaration.get('type') != 'string_array':
            raise ValueError(f'mapped group {group!r} requires a top-level string_array parameter {key!r}')

        # The generator looks up keys in enclosing scopes before the root.
        scope = group.rpartition('.')[0]
        while scope:
            if f'{scope}.{key}' in parameters:
                raise ValueError(f'parameter {scope}.{key} shadows the map key array {key!r} for {group!r}')
            scope = scope.rpartition('.')[0]

        # The Python generator creates one entry type per mapped group.
        prefix = f'{group}.__map_{key}.'
        for name in parameters:
            if name.startswith(group + '.') and not name.startswith(prefix):
                raise ValueError(f'mapped group {group!r} cannot contain other declarations such as {name!r}')


def nest_dotted_parameters(parameters: Mapping[str, T]) -> dict[str, Any]:
    """Expand flat dotted parameter names into a nested, ordered mapping.

    ``generate_parameter_library`` uses nested mappings to generate dotted ROS
    parameter names and nested typed accessors.
    Input values are retained without copying.
    """
    if error := validate_parameter_names(parameters):
        raise ValueError(error)
    _validate_maps(parameters)

    nested: dict[str, Any] = {}
    for name, value in parameters.items():
        parts = name.split('.')
        branch = nested
        for part in parts[:-1]:
            child = branch.setdefault(part, {})
            branch = cast(dict[str, Any], child)
        branch[parts[-1]] = value
    return nested
