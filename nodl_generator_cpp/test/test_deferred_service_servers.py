# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""``codegen.cpp.deferred_service_servers`` syntax and validation, through both generator entry points."""

import pytest
import yaml
from jsonschema import ValidationError

from nodl_generator_common.plan import CodegenError
from nodl_generator_cpp.cli import main
from nodl_generator_cpp.generate import CODEGEN_CPP_SCHEMA, cmake_deps, generate_cpp


def _source(tmp_path, deferred, *, services=('status',), clients=('status',)):
    document = {
        'nodl_version': 2,
        'include': [{'ref': 'test://rclcpp_node'}],
        'codegen': {'cpp': {'role': 'NODE', 'deferred_service_servers': deferred}},
        'service_servers': [{'name': name, 'type': 'std_srvs/srv/Trigger'} for name in services],
        'service_clients': [{'name': name, 'type': 'std_srvs/srv/Trigger'} for name in clients],
    }
    path = tmp_path / 'node.nodl.yaml'
    path.write_text(yaml.safe_dump(document))
    return path


def test_names_parse_in_order():
    config = CODEGEN_CPP_SCHEMA.load({'cpp': {'role': 'NODE', 'deferred_service_servers': ['b', 'a']}})
    assert config.deferred_service_servers == ['b', 'a']


@pytest.mark.parametrize('names', [['a', 'a'], 'a', [1], {'a': True}])
def test_invalid_shapes(names):
    with pytest.raises(ValidationError):
        CODEGEN_CPP_SCHEMA.load({'cpp': {'role': 'NODE', 'deferred_service_servers': names}})


@pytest.mark.parametrize('role', ['BASE_CLASS', 'NO_GENERATE'])
def test_only_on_root_node(role):
    config = {'role': role, 'deferred_service_servers': ['status']}
    if role == 'BASE_CLASS':
        config.update({'class': 'rclcpp::Node', 'header': 'rclcpp/rclcpp.hpp'})
    with pytest.raises(ValidationError, match='deferred_service_servers'):
        CODEGEN_CPP_SCHEMA.load({'cpp': config})


@pytest.mark.parametrize('entry', [generate_cpp, cmake_deps])
@pytest.mark.parametrize('name', ['absent', '/status', '~/status'])
def test_unknown_name_is_an_error(fake_resolver, tmp_path, entry, name):
    source = _source(tmp_path, [name])
    with pytest.raises(CodegenError, match=f"deferred_service_servers: '{name}' is not a service server"):
        entry(source, 'node_base')


def test_a_service_client_is_not_a_service_server(fake_resolver, tmp_path):
    source = _source(tmp_path, ['peer'], clients=('peer',))
    with pytest.raises(CodegenError, match="'peer' is not a service server"):
        generate_cpp(source, 'node_base')


def test_cli_does_not_write_on_unknown_name(fake_resolver, tmp_path, capsys):
    source = _source(tmp_path, ['absent'])
    output = tmp_path / 'output'
    assert main(['--nodl-file', str(source), '--output-dir', str(output), '--target-name', 'node_base']) == 1
    assert not output.exists()
    assert "deferred_service_servers: 'absent'" in capsys.readouterr().err


def test_dependencies_include_the_runtime_only_when_a_service_is_deferred(fake_resolver, tmp_path):
    assert 'nodl_runtime_cpp' in cmake_deps(_source(tmp_path, ['status']), 'node_base').ros_deps
    assert 'nodl_runtime_cpp' not in cmake_deps(_source(tmp_path, []), 'node_base').ros_deps


def test_an_unlisted_service_keeps_the_response_signature(fake_resolver, tmp_path):
    source = _source(tmp_path, ['slow'], services=('slow', 'fast'), clients=())
    header = next(f.content for f in generate_cpp(source, 'node_base') if f.filename.endswith('.hpp'))
    assert 'on_slow(std_srvs::srv::Trigger::Request::SharedPtr request, nodl_runtime_cpp::Responder<' in header
    assert (
        'on_fast(std_srvs::srv::Trigger::Request::SharedPtr request, std_srvs::srv::Trigger::Response::SharedPtr'
        in header
    )
