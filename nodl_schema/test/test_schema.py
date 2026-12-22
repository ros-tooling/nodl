# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for NoDL schema loading and validation."""

import importlib.resources as ir
import io
import json

import pytest
import yaml
from jsonschema import ValidationError

from nodl_schema import dump_nodl, load_schema, parse_nodl, validate
from nodl_schema.models import NodlDocument, Validation
from nodl_schema.parameters import _VALIDATORS

_MIN_QOS = {'history': 'SYSTEM_DEFAULT', 'reliability': 'SYSTEM_DEFAULT'}
_KEEP_LAST_QOS = {'history': 'KEEP_LAST', 'depth': 10, 'reliability': 'RELIABLE'}


# ---------------------------------------------------------------------------
# load_schema
# ---------------------------------------------------------------------------


def test_load_schema_returns_dict():
    schema = load_schema()
    assert isinstance(schema, dict)
    assert '$schema' in schema


def test_load_schema_cached():
    assert load_schema() is load_schema()


# ---------------------------------------------------------------------------
# Valid documents
# ---------------------------------------------------------------------------


def test_minimal_valid_document():
    validate({'nodl_version': 2})


def test_nodl_version_required():
    with pytest.raises(ValidationError):
        validate({})


def test_description_field():
    validate({'nodl_version': 2, 'description': 'A simple node'})


def test_codegen_accepted():
    validate({'nodl_version': 2, 'codegen': {'cpp': {'role': 'base_class', 'header': 'rclcpp/rclcpp.hpp'}}})


def test_codegen_multiple_tool_keys():
    validate({
        'nodl_version': 2,
        'codegen': {
            'cpp': {'role': 'base_class', 'header': 'rclcpp/rclcpp.hpp'},
            'python': {'module': 'rclpy.node'},
        },
    })


def test_codegen_empty_accepted():
    validate({'nodl_version': 2, 'codegen': {}})


def test_codegen_non_object_value_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'codegen': {'cpp': 'a string'}})


def test_codegen_non_object_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'codegen': 'a string'})


@pytest.mark.parametrize(
    'ptype,default',
    [
        ('bool', True),
        ('int', 42),
        ('double', 3.14),
        ('string', 'hello'),
        ('bool_array', [True, False]),
        ('byte_array', [0, 1, 127, 255]),
        ('int_array', [1, 2, 3]),
        ('double_array', [1.0, 2.0]),
        ('string_array', ['a', 'b']),
    ],
)
def test_parameter_types(ptype, default):
    validate({'nodl_version': 2, 'parameters': {'p': {'type': ptype, 'default_value': default}}})


def test_parameter_without_default():
    validate({'nodl_version': 2, 'parameters': {'p': {'type': 'string'}}})


@pytest.mark.parametrize('default', [[-1], [256], [1.5]])
def test_byte_array_rejects_non_byte_values(default):
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'parameters': {'p': {'type': 'byte_array', 'default_value': default}}})


def test_parameter_with_all_fields():
    validate({
        'nodl_version': 2,
        'parameters': {
            'speed': {
                'type': 'double',
                'default_value': 1.0,
                'description': 'Max speed in m/s',
                'read_only': True,
                'additional_constraints': 'Must be positive',
            }
        },
    })


def test_dotted_parameter_names_are_valid():
    validate({
        'nodl_version': 2,
        'parameters': {
            'colour.r': {'type': 'double'},
            'colour.g': {'type': 'double'},
        },
    })


def test_nested_and_dotted_parameters_produce_the_same_model():
    nested = parse_nodl("""
nodl_version: 2
parameters:
  camera:
    exposure:
      auto: {type: bool}
    format.type: {type: string, default_value: rgb}
    mode:
      type: {type: string}
  camera.exposure.gain: {type: double, default_value: 1.0}
""")
    dotted = parse_nodl("""
nodl_version: 2
parameters:
  camera.exposure.auto: {type: bool}
  camera.format.type: {type: string, default_value: rgb}
  camera.mode.type: {type: string}
  camera.exposure.gain: {type: double, default_value: 1.0}
""")
    assert dump_nodl(nested) == dump_nodl(dotted)
    assert nested.parameters is not None and dotted.parameters is not None
    assert list(nested.parameters) == list(dotted.parameters)


def test_nested_parameters_keep_yaml_aliases():
    doc = parse_nodl("""
nodl_version: 2
parameters:
  front: &camera
    gain: {type: double, default_value: 1.0}
  rear: *camera
  side: {<<: [*camera, {offset: {type: int}}]}
""")
    assert doc.parameters is not None
    assert doc.parameters['front.gain'] == doc.parameters['rear.gain'] == doc.parameters['side.gain']
    assert 'side.offset' in doc.parameters


@pytest.mark.parametrize(
    'parameters,message',
    [
        ('  colour: {r: {type: double}}\n  colour.r: {type: double}', "duplicate parameter name 'colour.r'"),
        ('  colour.r: {type: double}\n  colour: {r: {type: double}}', "duplicate parameter name 'colour.r'"),
        ('  colour:\n    r: {type: double}\n    r: {type: double}', "duplicate YAML key 'parameters.colour.r'"),
        ('  colour: {type: double}\n  colour: {r: {type: double}}', "duplicate YAML key 'parameters.colour'"),
        (
            '  camera: {exposure: {type: double}}\n  camera.exposure.gain: {type: double}',
            'cannot also be a parameter namespace',
        ),
        ('  camera: {exposure: {type: map}}', None),
        ('  camera: {exposure: {}}', None),
        (
            '  camera:\n    <<: {gain: {type: double}}\n    <<: {offset: {type: int}}',
            "duplicate YAML key 'parameters.camera.<<'",
        ),
        ('  camera: {<<: {gain: {type: double}, gain: {type: int}}}', 'duplicate YAML key.*camera.gain'),
        ('  camera: {<<: &a {gain: *a}}', 'recursive parameter group'),
        ('  camera: {<<: [{gain: {type: int}}, {gain: {type: int}, gain: {type: bool}}]}', 'duplicate YAML key'),
        ('  camera: &camera {exposure: *camera}', 'recursive parameter group'),
        ('  camera: {exposure: {type: double, default_value: bad}}', 'camera.exposure.*default_value'),
    ],
)
def test_invalid_nested_parameters(parameters, message):
    with pytest.raises(ValidationError, match=message):
        parse_nodl(f'nodl_version: 2\nparameters:\n{parameters}\n')


def test_duplicate_parameters_sections_are_rejected():
    with pytest.raises(ValidationError, match="duplicate YAML key 'parameters'"):
        parse_nodl('nodl_version: 2\nparameters: {gain: {type: double}}\nparameters: {}\n')


@pytest.mark.parametrize(
    'parameters',
    [
        {'colour': {'type': 'string'}, 'colour.r': {'type': 'double'}},
        {'camera.exposure.auto': {'type': 'bool'}, 'camera.exposure': {'type': 'double'}},
        {
            'colour': {'type': 'string'},
            'colour-green': {'type': 'double'},
            'colour.r': {'type': 'double'},
        },
    ],
)
def test_parameter_cannot_also_be_a_namespace(parameters):
    with pytest.raises(ValidationError, match='cannot also be a parameter namespace'):
        validate({'nodl_version': 2, 'parameters': parameters})


def test_parameter_namespace_check_uses_dot_boundaries():
    validate({
        'nodl_version': 2,
        'parameters': {
            'colour': {'type': 'string'},
            'colourful.r': {'type': 'double'},
        },
    })


@pytest.mark.parametrize('name', ['', '.colour', 'colour.', 'colour..r'])
def test_dotted_parameter_names_cannot_have_empty_components(name):
    with pytest.raises(ValidationError, match='components cannot be empty'):
        validate({'nodl_version': 2, 'parameters': {name: {'type': 'double'}}})


def _validate_parameter(definition: dict) -> None:
    validate({'nodl_version': 2, 'parameters': {'p': definition}})


@pytest.mark.parametrize(
    'ptype,default',
    [
        ('double', 1),
        ('double', float('nan')),
        ('double_array', [1, 2.5]),
        ('string_fixed_5', 'abcde'),
        ('int_array_fixed_3', [1, 2]),
        ('double_array_fixed_2', [1.0, 2.0]),
        ('string_array_fixed_2', ['a']),
        ('int_array', []),
    ],
)
def test_default_value_matches_type(ptype, default):
    _validate_parameter({'type': ptype, 'default_value': default})


@pytest.mark.parametrize(
    'ptype,default',
    [
        ('int', 1.5),
        ('int', True),
        ('double', True),
        ('double', '1.0'),
        ('bool', 1),
        ('string', 3),
        ('string', None),
        ('bool_array', True),
        ('int_array', None),
        ('int_array', [1, 2.5]),
        ('string_array', ['a', 1]),
        ('string_fixed_3', 'abcd'),
        ('int_array_fixed_2', [1, 2, 3]),
        ('none', 'anything'),
    ],
)
def test_default_value_mismatching_type_rejected(ptype, default):
    with pytest.raises(ValidationError, match="parameter 'p': .*default_value"):
        _validate_parameter({'type': ptype, 'default_value': default})


@pytest.mark.parametrize(
    'ptype,validation',
    [
        ('int', {'bounds<>': [0, 10]}),
        ('int', {'bounds<>': [3, 3]}),
        ('double', {'bounds': [0, 1.5]}),
        ('double', {'gt_eq<>': 0}),
        ('int', {'one_of<>': [[1, 2, 3]]}),
        ('string', {'one_of<>': [['a', 'b']]}),
        ('bool', {'one_of<>': [[True]]}),
        ('string', {'not_empty<>': None, 'size_lt<>': [10]}),
        ('string_fixed_5', {'fixed_size<>': 5}),
        ('bool_array', {'size_gt<>': [0]}),
        ('string_array', {'unique<>': [], 'subset_of<>': [['x', 'y']]}),
        ('double_array', {'element_bounds<>': [-1, 1.0]}),
        ('int_array_fixed_3', {'lower_element_bounds<>': 0, 'upper_element_bounds<>': [5]}),
        ('none', {'my_ns::custom': [1]}),
        ('int', {'my_ns::custom': ['any', 'args']}),
    ],
)
def test_validator_applies_to_type(ptype, validation):
    _validate_parameter({'type': ptype, 'validation': validation})


@pytest.mark.parametrize(
    'ptype,validation',
    [
        ('string', {'bounds<>': [0, 10]}),
        ('bool', {'gt<>': [0]}),
        ('int_array', {'lt_eq': 3}),
        ('int_array', {'one_of<>': [[1, 2]]}),
        ('int', {'not_empty<>': None}),
        ('double', {'size_lt<>': [3]}),
        ('string', {'unique<>': None}),
        ('int', {'subset_of<>': [[1, 2]]}),
        ('string_array', {'element_bounds<>': [0, 1]}),
        ('bool_array', {'lower_element_bounds': 0}),
        ('double', {'element_bounds<>': [0, 1]}),
        ('none', {'not_empty<>': None}),
    ],
)
def test_validator_not_applying_to_type_rejected(ptype, validation):
    with pytest.raises(ValidationError, match="parameter 'p': validator .* does not apply to type"):
        _validate_parameter({'type': ptype, 'validation': validation})


@pytest.mark.parametrize(
    'ptype,validation',
    [
        ('int', {'bounds<>': [0, 0.5]}),
        ('int', {'gt<>': 1.5}),
        ('int', {'one_of<>': [[1, 'two']]}),
        ('string', {'one_of<>': [['a', 1]]}),
        ('bool', {'one_of<>': [[1]]}),
        ('string_array', {'subset_of<>': [['a', 2]]}),
        ('int_array', {'element_bounds<>': [0.5, 1]}),
        ('int_array', {'upper_element_bounds<>': [2.5]}),
    ],
)
def test_validator_argument_mismatching_type_rejected(ptype, validation):
    with pytest.raises(ValidationError, match="parameter 'p': validator .* argument .* does not match type"):
        _validate_parameter({'type': ptype, 'validation': validation})


@pytest.mark.parametrize(
    'ptype,validation',
    [
        ('double', {'bounds<>': [1.0, 0.0]}),
        ('int_array', {'element_bounds': [5, 1]}),
    ],
)
def test_validator_range_lower_above_upper_rejected(ptype, validation):
    with pytest.raises(ValidationError, match='lower bound .* is greater than upper bound'):
        _validate_parameter({'type': ptype, 'validation': validation})


def test_semantic_validator_table_covers_schema_validators():
    param_schema = yaml.safe_load((ir.files('nodl_schema') / 'schemas' / 'parameter.schema.yaml').read_text())
    schema_names = {name.removesuffix('<>') for name in param_schema['definitions']['validation']['properties']}
    assert set(_VALIDATORS) == schema_names


def test_publisher_minimal():
    validate({
        'nodl_version': 2,
        'publishers': [{'name': '/chatter', 'type': 'std_msgs/msg/String', 'qos': _MIN_QOS}],
    })


def test_publisher_with_keep_last_qos():
    validate({
        'nodl_version': 2,
        'publishers': [
            {
                'name': '/chatter',
                'type': 'std_msgs/msg/String',
                'description': 'Chat messages',
                'qos': _KEEP_LAST_QOS,
            }
        ],
    })


def test_publisher_type_without_middle_namespace():
    validate({
        'nodl_version': 2,
        'publishers': [{'name': '/t', 'type': 'std_msgs/String', 'qos': _MIN_QOS}],
    })


def test_subscription_to_generated_action_type():
    # A node may watch an action through its feedback topic without being its client.
    validate({
        'nodl_version': 2,
        'subscriptions': [
            {
                'name': '/fib/_action/feedback',
                'type': 'example_interfaces/action/Fibonacci_FeedbackMessage',
                'qos': _MIN_QOS,
            }
        ],
    })


@pytest.mark.parametrize('type_', ['std_msgs/msg/string', 'std_msgs/msg/_String', 'std_msgs/msg/Str-ing'])
def test_malformed_type_rejected(type_):
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'publishers': [{'name': '/t', 'type': type_, 'qos': _MIN_QOS}]})


def test_qos_keep_all():
    validate({
        'nodl_version': 2,
        'publishers': [
            {
                'name': '/t',
                'type': 'std_msgs/msg/String',
                'qos': {'history': 'KEEP_ALL', 'reliability': 'BEST_EFFORT'},
            }
        ],
    })


def test_qos_full():
    validate({
        'nodl_version': 2,
        'publishers': [
            {
                'name': '/t',
                'type': 'std_msgs/msg/String',
                'qos': {
                    'history': 'KEEP_LAST',
                    'depth': 10,
                    'reliability': 'RELIABLE',
                    'durability': 'TRANSIENT_LOCAL',
                    'deadline_ns': 100_000_000,
                    'lifespan_ns': 200_000_000,
                    'liveliness': 'AUTOMATIC',
                    'liveliness_lease_duration_ns': 1_000_000_000,
                },
            }
        ],
    })


def test_qos_best_available():
    validate({
        'nodl_version': 2,
        'publishers': [
            {
                'name': '/t',
                'type': 'std_msgs/msg/String',
                'qos': {'history': 'KEEP_LAST', 'depth': 5, 'reliability': 'BEST_AVAILABLE'},
            }
        ],
    })


def test_subscriptions():
    validate({
        'nodl_version': 2,
        'subscriptions': [{'name': '/input', 'type': 'sensor_msgs/msg/Image', 'qos': _MIN_QOS}],
    })


def test_service_servers_and_clients():
    validate({
        'nodl_version': 2,
        'service_servers': [{'name': '/set_bool', 'type': 'std_srvs/srv/SetBool'}],
        'service_clients': [{'name': '/remote', 'type': 'std_srvs/srv/Trigger'}],
    })


def test_service_with_qos():
    validate({
        'nodl_version': 2,
        'service_servers': [{'name': '/set_bool', 'type': 'std_srvs/srv/SetBool', 'qos': _MIN_QOS}],
    })


def test_action_servers_and_clients():
    validate({
        'nodl_version': 2,
        'action_servers': [{'name': '/navigate', 'type': 'nav2_msgs/action/NavigateToPose'}],
        'action_clients': [{'name': '/spin', 'type': 'nav2_msgs/action/Spin'}],
    })


def test_complete_document():
    validate({
        'nodl_version': 2,
        'description': 'A mobile base controller node',
        'parameters': {
            'max_vel': {'type': 'double', 'default_value': 1.0, 'description': 'Max velocity'},
            'name': {'type': 'string', 'read_only': True},
        },
        'publishers': [
            {'name': '/cmd_vel', 'type': 'geometry_msgs/msg/Twist', 'qos': _KEEP_LAST_QOS},
        ],
        'subscriptions': [
            {
                'name': '/odom',
                'type': 'nav_msgs/msg/Odometry',
                'qos': {'history': 'KEEP_LAST', 'depth': 1, 'reliability': 'BEST_EFFORT', 'durability': 'VOLATILE'},
            },
        ],
        'service_servers': [{'name': '/reset', 'type': 'std_srvs/srv/Trigger'}],
        'service_clients': [{'name': '/set_mode', 'type': 'std_srvs/srv/SetBool'}],
        'action_servers': [{'name': '/navigate', 'type': 'nav2_msgs/action/NavigateToPose'}],
        'action_clients': [{'name': '/spin', 'type': 'nav2_msgs/action/Spin'}],
    })


# ---------------------------------------------------------------------------
# Invalid documents
# ---------------------------------------------------------------------------


def test_unknown_top_level_key_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'unknown_key': 'value'})


def test_wrong_nodl_version_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 1})


def test_string_nodl_version_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': '2'})


def test_fragments_no_longer_allowed():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'fragments': [{'ref': 'nodl://pkg/x'}]})


def test_base_no_longer_allowed():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'base': 'lifecycle_node'})


# ---------------------------------------------------------------------------
# include (composition references) -- schema shape only; resolution is covered
# in test_composition.py
# ---------------------------------------------------------------------------


def test_include_nodl_uri_accepted():
    validate({'nodl_version': 2, 'include': [{'ref': 'nodl://sensor_common/imu_driver'}]})


def test_include_empty_list_accepted():
    validate({'nodl_version': 2, 'include': []})


@pytest.mark.parametrize(
    'ref',
    [
        'test://in_memory/doc',  # what a test resolver registers
        'file://shared/telemetry.nodl.yaml',
        'https://example.com/shared/telemetry.nodl.yaml',
    ],
)
def test_include_other_scheme_accepted(ref):
    # Resolvers are registered at runtime, so the schema cannot know which schemes work. It
    # checks the shape; an unhandled scheme is a resolution error (see test_composition.py).
    validate({'nodl_version': 2, 'include': [{'ref': ref}]})


@pytest.mark.parametrize(
    'ref',
    [
        'nodl://pkg',  # missing name
        'nodl://pkg/nested/name',  # a registered name has no path separators
    ],
)
def test_include_scheme_specific_shape_is_not_the_schemas_business(ref):
    # Whether a nodl:// body names a real document is AmentIndexResolver's check, not the
    # schema's, since the schema has no way to make that check for an arbitrary scheme.
    validate({'nodl_version': 2, 'include': [{'ref': ref}]})


@pytest.mark.parametrize(
    'ref',
    [
        '/absolute/telemetry.nodl.yaml',  # cannot mean the same thing on two machines
        'common/telemetry.nodl.yaml',  # a bare path names no resolver
        './telemetry.nodl.yaml',
        'nodl:///name',  # empty authority
        'nodl://',
        '://pkg/name',  # no scheme
        'nodl:/pkg/name',  # not a URI
        'has space://pkg/name',
        '',
    ],
)
def test_include_non_uri_ref_rejected(ref):
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'include': [{'ref': ref}]})


def test_include_missing_ref_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'include': [{}]})


def test_include_extra_key_rejected():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'include': [{'ref': 'nodl://pkg/x', 'when': 'always'}]})


def test_include_bare_string_rejected():
    # An entry is an object, so there is somewhere to put a second key later.
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'include': ['nodl://pkg/x']})


def test_invalid_parameter_type():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'parameters': {'p': {'type': 'float'}}})


def test_parameter_missing_type():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'parameters': {'p': {'description': 'no type field'}}})


def test_invalid_type_format_double_slash():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'publishers': [{'name': '/t', 'type': 'std_msgs//String', 'qos': _MIN_QOS}]})


def test_qos_missing_reliability():
    with pytest.raises(ValidationError):
        validate({
            'nodl_version': 2,
            'publishers': [
                {
                    'name': '/t',
                    'type': 'std_msgs/msg/String',
                    'qos': {'history': 'KEEP_LAST', 'depth': 10},
                }
            ],
        })


def test_qos_missing_history():
    with pytest.raises(ValidationError):
        validate({
            'nodl_version': 2,
            'publishers': [
                {
                    'name': '/t',
                    'type': 'std_msgs/msg/String',
                    'qos': {'reliability': 'RELIABLE'},
                }
            ],
        })


def test_qos_invalid_reliability_value():
    with pytest.raises(ValidationError):
        validate({
            'nodl_version': 2,
            'publishers': [
                {
                    'name': '/t',
                    'type': 'std_msgs/msg/String',
                    'qos': {'history': 'KEEP_LAST', 'depth': 10, 'reliability': 'MEDIUM_EFFORT'},
                }
            ],
        })


def test_keep_last_without_depth_rejected():
    with pytest.raises(ValidationError):
        validate({
            'nodl_version': 2,
            'publishers': [
                {
                    'name': '/t',
                    'type': 'std_msgs/msg/String',
                    'qos': {'history': 'KEEP_LAST', 'reliability': 'RELIABLE'},
                }
            ],
        })


def test_publisher_missing_name():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'publishers': [{'type': 'std_msgs/msg/String', 'qos': _MIN_QOS}]})


def test_publisher_missing_qos():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'publishers': [{'name': '/t', 'type': 'std_msgs/msg/String'}]})


def test_service_missing_type():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'service_servers': [{'name': '/s'}]})


def test_action_missing_name():
    with pytest.raises(ValidationError):
        validate({'nodl_version': 2, 'action_servers': [{'type': 'nav2_msgs/action/NavigateToPose'}]})


# ---------------------------------------------------------------------------
# parse & load
# ---------------------------------------------------------------------------


def test_load_nodl_from_yaml_string():
    yaml_text = (
        'nodl_version: 2\n'
        'publishers:\n'
        '  - name: /t\n'
        '    type: std_msgs/msg/String\n'
        '    qos:\n'
        '      history: SYSTEM_DEFAULT\n'
        '      reliability: SYSTEM_DEFAULT\n'
    )
    doc = parse_nodl(yaml_text)
    assert isinstance(doc, NodlDocument)
    assert doc.publishers
    assert doc.publishers[0].name == '/t'


def test_load_nodl_from_json_string():
    data = {
        'nodl_version': 2,
        'publishers': [{'name': '/t', 'type': 'std_msgs/msg/String', 'qos': _MIN_QOS}],
    }
    doc = parse_nodl(json.dumps(data))
    assert doc.publishers
    assert doc.publishers[0].name == '/t'


def test_load_nodl_from_file_like():
    f = io.StringIO('nodl_version: 2\nparameters:\n  p:\n    type: string\n')
    doc = parse_nodl(f)
    assert doc.parameters
    assert 'p' in doc.parameters


def test_parse_nodl_preserves_parameter_numeric_value_types():
    doc = parse_nodl(
        """
        nodl_version: 2
        parameters:
          integer_bounds:
            type: int
            default_value: 3
            validation:
              bounds<>: [0, 10]
          floating_bounds:
            type: double
            default_value: 3.5
            validation:
              bounds<>: [0.0, 10.0]
          mixed_bounds:
            type: double
            default_value: 3.5
            validation:
              bounds<>: [0, 10.0]
          integer_threshold:
            type: int
            default_value: 3
            validation:
              gt<>: 0
          integer_samples:
            type: int_array
            default_value: [1, 2, 3]
            validation:
              element_bounds<>: [0, 10]
        """
    )

    assert doc.parameters is not None
    parameters = {
        name: json.loads(definition.json(by_alias=True, exclude_none=True))
        for name, definition in doc.parameters.items()
    }

    assert type(parameters['integer_bounds']['default_value']) is int
    assert [type(value) for value in parameters['integer_bounds']['validation']['bounds<>']] == [int, int]
    assert type(parameters['floating_bounds']['default_value']) is float
    assert [type(value) for value in parameters['floating_bounds']['validation']['bounds<>']] == [float, float]
    assert [type(value) for value in parameters['mixed_bounds']['validation']['bounds<>']] == [int, float]
    assert type(parameters['integer_threshold']['validation']['gt<>']) is int
    assert all(type(value) is int for value in parameters['integer_samples']['default_value'])
    assert [type(value) for value in parameters['integer_samples']['validation']['element_bounds<>']] == [int, int]


def test_parse_nodl_keeps_custom_validators():
    doc = parse_nodl(
        """
        nodl_version: 2
        parameters:
          gain:
            type: double
            default_value: 1.0
            validation:
              bounds<>: [0.0, 10.0]
              my_ns::positive: []
        """
    )

    assert doc.parameters is not None
    validation = json.loads(doc.parameters['gain'].json(by_alias=True, exclude_none=True))['validation']
    assert validation == {'bounds<>': [0.0, 10.0], 'my_ns::positive': []}


@pytest.mark.parametrize('name', ['positive', 'my_ns::', 'bound<>'])
def test_validation_model_rejects_names_that_are_neither_built_in_nor_custom_validators(name):
    with pytest.raises(ValueError, match='unknown validators'):
        Validation.parse_obj({name: []})


def test_load_nodl_invalid_raises():
    with pytest.raises(ValidationError):
        parse_nodl('nodl_version: 2\nparameters:\n  p:\n    type: bad_type\n')


# ---------------------------------------------------------------------------
# dump_nodl
# ---------------------------------------------------------------------------


def test_dump_nodl_yaml_from_dict():
    result = dump_nodl({'nodl_version': 2})
    assert 'nodl_version' in result and '2' in result


def test_dump_nodl_yaml_from_document():
    doc = NodlDocument(nodl_version=2)
    result = dump_nodl(doc)
    assert 'nodl_version' in result and '2' in result


def test_dump_nodl_json():
    parsed = json.loads(dump_nodl({'nodl_version': 2}, format='json'))
    assert parsed['nodl_version'] == 2


def test_dump_nodl_json_from_document():
    doc = NodlDocument(nodl_version=2)
    parsed = json.loads(dump_nodl(doc, format='json'))
    assert parsed['nodl_version'] == 2
