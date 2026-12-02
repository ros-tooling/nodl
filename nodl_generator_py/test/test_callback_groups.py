# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Callback-group syntax, ownership, rendering, and both generator entry points."""

import ast

import pytest
import yaml
from jsonschema import ValidationError

from nodl_generator_common.plan import CodegenError
from nodl_generator_py.cli import main
from nodl_generator_py.generator import CODEGEN_PY_SCHEMA, generate_python

load = CODEGEN_PY_SCHEMA.load

_QOS = {'history': 'KEEP_LAST', 'depth': 1, 'reliability': 'RELIABLE'}


def _group(**assignments):
    return {'type': 'MUTUALLY_EXCLUSIVE', **assignments}


def _node(**overrides):
    value = {'role': 'NODE', 'callback_groups': {'work': _group(subscriptions=['image'])}}
    value.update(overrides)
    return {'python': value}


def _provider(role, **fields):
    return {'python': {'role': role, **fields}}


_BASE_CLASS = {'role': 'BASE_CLASS', 'module': 'rclpy.node', 'class': 'Node'}


def _write(path, document):
    path.write_text(yaml.safe_dump(document))
    return path


def _source(
    tmp_path,
    groups,
    *,
    lifecycle=False,
    include=None,
    subscriptions=('image',),
    services=('status',),
    clients=(),
    actions=(),
):
    """Write a root document, with an optional provider that is a sibling file."""
    provider = {'nodl_version': 2, 'codegen': {'python': dict(_BASE_CLASS)}}
    if lifecycle:
        provider['codegen']['python'].update({'module': 'nodl_runtime_py.lifecycle', 'class': 'LifecycleNode'})
        provider['codegen']['python']['lifecycle'] = True
    _write(tmp_path / 'provider.nodl.yaml', provider)
    includes = [{'ref': 'local://provider.nodl.yaml'}]
    if include is not None:
        _write(tmp_path / 'included.nodl.yaml', include)
        includes.append({'ref': 'local://included.nodl.yaml'})
    document = {
        'nodl_version': 2,
        'include': includes,
        'codegen': {'python': {'role': 'NODE'}},
        'subscriptions': [{'name': name, 'type': 'std_msgs/msg/Empty', 'qos': _QOS} for name in subscriptions],
        'service_servers': [{'name': name, 'type': 'std_srvs/srv/Trigger'} for name in services],
        'service_clients': [{'name': name, 'type': 'std_srvs/srv/Trigger'} for name in clients],
        'action_servers': [{'name': name, 'type': 'example_interfaces/action/Fibonacci'} for name in actions],
        'action_clients': [{'name': name, 'type': 'example_interfaces/action/Fibonacci'} for name in actions],
    }
    if groups is not None:
        document['codegen']['python']['callback_groups'] = groups
    return _write(tmp_path / 'node.nodl.yaml', document)


@pytest.mark.parametrize('kind', ['MUTUALLY_EXCLUSIVE', 'REENTRANT'])
def test_both_group_types(kind):
    config = load(_node(callback_groups={'work': {'type': kind, 'subscriptions': ['image']}}))
    assert config.callback_groups['work'].type.value == kind


def test_node_role_without_groups():
    config = load(_provider('NODE'))
    assert config.callback_groups is None


@pytest.mark.parametrize('name', ['', '_work', 'Work', 'work-group', '1work', 'work/name'])
def test_invalid_group_identifiers(name):
    with pytest.raises(ValidationError):
        load(_node(callback_groups={name: _group(subscriptions=['image'])}))


@pytest.mark.parametrize(
    'group',
    [
        {},
        {'type': 'REENTRANT'},
        {'type': 'OTHER', 'subscriptions': ['image']},
        _group(subscriptions=[]),
        _group(subscriptions=['image', 'image']),
        _group(service_servers=['status', 'status']),
        _group(service_clients=[]),
        _group(action_servers=[]),
        _group(action_clients=[]),
        _group(service_clients=['client', 'client']),
        _group(action_servers=['action', 'action']),
        _group(action_clients=['action', 'action']),
        _group(publishers=['image']),
        _group(subscriptions=[1]),
        _group(subscriptions=['image'], extra=True),
    ],
)
def test_invalid_group_shapes(group):
    with pytest.raises(ValidationError):
        load(_node(callback_groups={'work': group}))


@pytest.mark.parametrize('category', ['service_clients', 'action_servers', 'action_clients'])
def test_client_and_action_categories(category):
    config = load(_node(callback_groups={'work': _group(**{category: ['endpoint']})}))
    assert getattr(config.callback_groups['work'], category) == ['endpoint']


@pytest.mark.parametrize('field', ['module', 'class', 'publisher_method', 'lifecycle'])
def test_node_rejects_base_class_fields(field):
    with pytest.raises(ValidationError):
        load(_node(**{field: True if 'lifecycle' == field else 'Node'}))


@pytest.mark.parametrize('role', ['BASE_CLASS', 'NO_GENERATE'])
def test_groups_only_on_node_role(role):
    fields = dict(_BASE_CLASS) if 'BASE_CLASS' == role else {'role': role}
    fields['callback_groups'] = {'work': _group(subscriptions=['image'])}
    with pytest.raises(ValidationError):
        load({'python': fields})


@pytest.mark.parametrize('entry', ['generate', 'cmake_deps'])
@pytest.mark.parametrize(
    'groups,detail',
    [
        ({'work': _group(subscriptions=['absent'])}, "subscriptions endpoint 'absent'"),
        ({'work': _group(service_servers=['absent'])}, "service_servers endpoint 'absent'"),
        ({'first': _group(subscriptions=['image']), 'second': _group(subscriptions=['image'])}, 'already assigned'),
        ({'work': _group(service_clients=['absent'])}, "service_clients endpoint 'absent'"),
        ({'work': _group(action_servers=['absent'])}, "action_servers endpoint 'absent'"),
        ({'work': _group(action_clients=['absent'])}, "action_clients endpoint 'absent'"),
        (
            {'first': _group(service_clients=['peer']), 'second': _group(service_clients=['peer'])},
            "service_clients endpoint 'peer' is already assigned",
        ),
        (
            {'first': _group(action_servers=['move']), 'second': _group(action_servers=['move'])},
            "action_servers endpoint 'move' is already assigned",
        ),
        (
            {'first': _group(action_clients=['move']), 'second': _group(action_clients=['move'])},
            "action_clients endpoint 'move' is already assigned",
        ),
    ],
)
def test_assignment_errors(tmp_path, entry, groups, detail):
    source = _source(tmp_path, groups, clients=('peer',), actions=('move',))
    with pytest.raises(CodegenError, match=detail):
        generate_python(source, 'node_base')
    output = tmp_path / 'output'
    mode = ['--cmake-deps'] if 'cmake_deps' == entry else []
    assert main(['--nodl-file', str(source), '--output-dir', str(output), '--target-name', 'node_base', *mode]) == 1
    assert not output.exists()


def test_same_name_in_different_categories(tmp_path):
    groups = {'work': _group(subscriptions=['image']), 'control': _group(service_servers=['image'])}
    source = _source(tmp_path, groups, services=('image',))
    module = generate_python(source, 'node_base').module
    assert 'callback_group=self._nodl_callback_group_work,' in module
    assert 'callback_group=self._nodl_callback_group_control,' in module


@pytest.mark.parametrize('role', ['BASE_CLASS', 'NO_GENERATE'])
def test_endpoints_of_providers_are_not_assignable(tmp_path, role):
    fields = {'nodl_version': 2, 'codegen': {'python': {'role': role}}}
    if 'BASE_CLASS' == role:
        fields['codegen']['python'] = dict(_BASE_CLASS)
    fields['subscriptions'] = [{'name': 'included', 'type': 'std_msgs/msg/Empty', 'qos': _QOS}]
    source = _source(tmp_path, {'work': _group(subscriptions=['included'])}, include=fields)
    if 'BASE_CLASS' == role:
        # Two base classes would conflict, so the provider under test must be the only one.
        (tmp_path / 'provider.nodl.yaml').write_text(yaml.safe_dump({'nodl_version': 2}))
    with pytest.raises(CodegenError, match="subscriptions endpoint 'included' is not generated"):
        generate_python(source, 'node_base')


def test_endpoints_of_generated_includes_are_assignable(tmp_path):
    included = {
        'nodl_version': 2,
        'subscriptions': [{'name': 'included', 'type': 'std_msgs/msg/Empty', 'qos': _QOS}],
    }
    source = _source(tmp_path, {'work': _group(subscriptions=['included'])}, include=included)
    assert 'callback_group=self._nodl_callback_group_work,' in generate_python(source, 'node_base').module


def test_included_node_role_is_rejected(tmp_path):
    included = {'nodl_version': 2, 'codegen': {'python': {'role': 'NODE'}}}
    source = _source(tmp_path, None, include=included)
    with pytest.raises(CodegenError, match='role NODE is only valid on the root'):
        generate_python(source, 'node_base')


@pytest.mark.parametrize('role', ['BASE_CLASS', 'NO_GENERATE'])
def test_root_rejects_provider_roles(tmp_path, role):
    source = _source(tmp_path, None)
    document = yaml.safe_load(source.read_text())
    document['codegen']['python'] = dict(_BASE_CLASS) if 'BASE_CLASS' == role else {'role': role}
    _write(source, document)
    with pytest.raises(CodegenError, match='may carry only role NODE'):
        generate_python(source, 'node_base')


def test_plain_base_renders_groups(tmp_path):
    groups = {
        'serial': {'type': 'MUTUALLY_EXCLUSIVE', 'subscriptions': ['image']},
        'concurrent': {'type': 'REENTRANT', 'service_servers': ['status']},
    }
    module = generate_python(_source(tmp_path, groups), 'node_base').module
    ast.parse(module)
    for expected in (
        'from rclpy.callback_groups import MutuallyExclusiveCallbackGroup',
        'from rclpy.callback_groups import ReentrantCallbackGroup',
        'self._nodl_callback_group_concurrent = ReentrantCallbackGroup()',
        'self._nodl_callback_group_serial = MutuallyExclusiveCallbackGroup()',
        'callback_group=self._nodl_callback_group_serial,',
        'callback_group=self._nodl_callback_group_concurrent,',
    ):
        assert expected in module
    # Groups are sorted by name and created straight after the base class constructor.
    lines = [line.strip() for line in module.splitlines()]
    start = lines.index("super().__init__('node', **kwargs)")
    assert lines[start + 1].startswith('self._nodl_callback_group_concurrent')
    assert lines[start + 2].startswith('self._nodl_callback_group_serial')


def test_only_used_group_classes_are_imported(tmp_path):
    groups = {'work': {'type': 'REENTRANT', 'subscriptions': ['image']}}
    module = generate_python(_source(tmp_path, groups), 'node_base').module
    assert 'MutuallyExclusiveCallbackGroup' not in module
    assert module.count('callback_group=') == 1


def test_lifecycle_base_reads_group_members_in_create_lambdas(tmp_path):
    groups = {'serial': {'type': 'MUTUALLY_EXCLUSIVE', 'subscriptions': ['image'], 'service_servers': ['status']}}
    module = generate_python(_source(tmp_path, groups, lifecycle=True), 'node_base').module
    tree = ast.parse(module)
    lambdas = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Lambda)
        and isinstance(node.body, ast.Call)
        and isinstance(node.body.func, ast.Attribute)
        and node.body.func.attr.startswith('create_')
    ]
    assert len(lambdas) == 2
    for lambda_ in lambdas:
        keywords = {keyword.arg: ast.unparse(keyword.value) for keyword in lambda_.body.keywords}
        assert keywords['callback_group'] == 'self._nodl_callback_group_serial'
    assert module.index('MutuallyExclusiveCallbackGroup()') < module.index('Managed(')


@pytest.mark.parametrize('lifecycle', [False, True])
def test_unassigned_endpoints_use_the_default_group(tmp_path, lifecycle):
    groups = {'serial': {'type': 'MUTUALLY_EXCLUSIVE', 'subscriptions': ['image']}}
    module = generate_python(_source(tmp_path, groups, lifecycle=lifecycle), 'node_base').module
    assert module.count('callback_group=') == 1


@pytest.mark.parametrize('lifecycle', [False, True])
def test_output_without_groups_is_unchanged(tmp_path, lifecycle):
    with_node_role = generate_python(_source(tmp_path, None, lifecycle=lifecycle), 'node_base').module
    document = yaml.safe_load((tmp_path / 'node.nodl.yaml').read_text())
    del document['codegen']
    without_codegen = generate_python(_write(tmp_path / 'node.nodl.yaml', document), 'node_base').module
    assert with_node_role == without_codegen
    assert 'callback_group' not in with_node_role


_ALL_GROUPS = {
    'processing': _group(subscriptions=['image']),
    'control': _group(service_servers=['status']),
    'requests': _group(service_clients=['peer']),
    'serving': _group(action_servers=['move']),
    'calling': _group(action_clients=['move']),
}


@pytest.mark.parametrize('lifecycle', [False, True])
def test_all_categories_pass_their_groups(tmp_path, lifecycle):
    source = _source(tmp_path, _ALL_GROUPS, lifecycle=lifecycle, clients=('peer',), actions=('move',))
    module = generate_python(source, 'node_base').module
    tree = ast.parse(module)
    groups = {}
    for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
        keywords = {keyword.arg: ast.unparse(keyword.value) for keyword in call.keywords}
        if 'callback_group' in keywords:
            groups[ast.unparse(call.func)] = keywords['callback_group']
    assert groups == {
        'self.create_subscription': 'self._nodl_callback_group_processing',
        'self.create_service': 'self._nodl_callback_group_control',
        'self.create_client': 'self._nodl_callback_group_requests',
        'rclpy.action.ActionServer': 'self._nodl_callback_group_serving',
        'rclpy.action.ActionClient': 'self._nodl_callback_group_calling',
    }
    assert module.count('callback_group=') == 5
    # Lifecycle clients are constructed in __init__, so every group exists before the first endpoint.
    assert module.rindex('CallbackGroup()') < module.index('self.create_')


@pytest.mark.parametrize('lifecycle', [False, True])
def test_unassigned_clients_and_actions_use_the_default_group(tmp_path, lifecycle):
    groups = {'serial': _group(subscriptions=['image'])}
    source = _source(tmp_path, groups, lifecycle=lifecycle, clients=('peer',), actions=('move',))
    assert generate_python(source, 'node_base').module.count('callback_group=') == 1


@pytest.mark.parametrize('role', ['BASE_CLASS', 'NO_GENERATE'])
@pytest.mark.parametrize('category', ['service_clients', 'action_servers', 'action_clients'])
def test_provider_owned_client_and_action_endpoints_are_rejected(tmp_path, role, category):
    owned = {
        'name': 'owned',
        'type': 'std_srvs/srv/Trigger' if 'service_clients' == category else 'example_interfaces/action/Fibonacci',
    }
    fields = {'nodl_version': 2, 'codegen': {'python': {'role': role}}, category: [owned]}
    if 'BASE_CLASS' == role:
        fields['codegen']['python'] = dict(_BASE_CLASS)
    source = _source(tmp_path, {'work': _group(**{category: ['owned']})}, include=fields)
    if 'BASE_CLASS' == role:
        (tmp_path / 'provider.nodl.yaml').write_text(yaml.safe_dump({'nodl_version': 2}))
    with pytest.raises(CodegenError, match=f"{category} endpoint 'owned' is not generated"):
        generate_python(source, 'node_base')
