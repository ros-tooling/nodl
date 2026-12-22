# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0

import pytest

from nodl_generator_common.parameters import nest_dotted_parameters


def test_nest_dotted_parameters_groups_namespaces_and_preserves_order():
    definitions = {
        'enabled': 'enabled definition',
        'colour.r': 'red definition',
        'colour.g': 'green definition',
        'camera.exposure.auto': 'auto exposure definition',
    }

    assert nest_dotted_parameters(definitions) == {
        'enabled': 'enabled definition',
        'colour': {
            'r': 'red definition',
            'g': 'green definition',
        },
        'camera': {
            'exposure': {
                'auto': 'auto exposure definition',
            },
        },
    }


@pytest.mark.parametrize('name', ['', '.colour', 'colour.', 'colour..r'])
def test_nest_dotted_parameters_rejects_empty_name_components(name):
    with pytest.raises(ValueError, match='components cannot be empty'):
        nest_dotted_parameters({name: object()})


@pytest.mark.parametrize(
    'parameters',
    [
        {'colour': object(), 'colour.r': object()},
        {'colour.r': object(), 'colour': object()},
        {'camera.exposure.auto': object(), 'camera.exposure': object()},
    ],
)
def test_nest_dotted_parameters_rejects_namespace_conflicts(parameters):
    with pytest.raises(ValueError, match='cannot also be a parameter namespace'):
        nest_dotted_parameters(parameters)


def test_map_uses_the_same_key_array_across_groups():
    keys = {'type': 'string_array'}
    gain = {'type': 'double', 'default_value': 0.0}
    nested = nest_dotted_parameters({'gains.__map_joints.p': gain, 'limits.__map_joints.max': gain, 'joints': keys})
    assert nested == {'gains': {'__map_joints': {'p': gain}}, 'limits': {'__map_joints': {'max': gain}}, 'joints': keys}


@pytest.mark.parametrize(
    'name',
    [
        'prefix__map_joints.p',
        '__map_joints.p',
        'gains.__map_joints',
        'gains.__map_.p',
        'gains.__map_joints.__map_axes.p',
        'gains.__map_bad-key.p',
    ],
)
def test_invalid_map_marker(name):
    with pytest.raises(ValueError, match='invalid mapped parameter'):
        nest_dotted_parameters({name: {'type': 'double'}})


@pytest.mark.parametrize(
    'other, message',
    [
        ({}, 'string_array'),
        ({'joints': 'int_array'}, 'string_array'),
        ({'joints': 'string_array', 'arm.joints': 'string_array'}, 'shadows'),
        ({'joints': 'string_array', 'arm.gains.left.p': 'double'}, 'other declarations'),
        ({'joints': 'string_array', 'axes': 'string_array', 'arm.gains.__map_axes.d': 'double'}, 'other declarations'),
    ],
)
def test_invalid_map_declarations(other, message):
    types = {'arm.gains.__map_joints.p': 'double', **other}
    with pytest.raises(ValueError, match=message):
        nest_dotted_parameters({name: {'type': value} for name, value in types.items()})
