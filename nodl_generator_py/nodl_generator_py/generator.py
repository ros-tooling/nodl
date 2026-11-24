# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Generate a standalone ``rclpy`` base module from a NoDL document."""

from __future__ import annotations

import importlib.resources
import json
import keyword
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import jinja2
import yaml
from jsonschema import ValidationError

from nodl_generator_common.callback_groups import group_assignments, validate_callback_groups
from nodl_generator_common.naming import to_member_name, validate_generated_names
from nodl_generator_common.parameters import nest_dotted_parameters
from nodl_generator_common.plan import CodegenError, CodegenPlanner, CodegenSchema, Walk, plan
from nodl_generator_py.models import CallbackGroup, CodegenPython, Role
from nodl_schema.loader import IncludedDocument
from nodl_schema.models import NodlDocument


@dataclass(frozen=True)
class PythonGeneration:
    """Generated Python content and its complete NoDL source set."""

    module: str
    parameters_yaml: str | None
    sources: list[Path]


_DEFAULT_BASE = CodegenPython.parse_obj({'role': Role.BASE_CLASS, 'module': 'rclpy.node', 'class': 'Node'})


def _snake_to_pascal(name: str) -> str:
    return ''.join(part.capitalize() for part in name.split('_') if part)


def _target_to_node_name(target_name: str) -> str:
    return target_name.removesuffix('_base')


def _split_ros_type(ros_type: str, expected_kind: str) -> tuple[str, str, str]:
    """Split ``package[/kind]/TypeName`` into its Python import components."""
    parts = ros_type.split('/')
    if len(parts) == 3:
        if parts[1] != expected_kind:
            raise ValueError(f'{ros_type!r} is a {parts[1]} type, expected {expected_kind}')
        return parts[0], parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], expected_kind, parts[1]
    raise ValueError(f'malformed ROS type: {ros_type!r}')


def _ros_type_to_import(ros_type: str, expected_kind: str) -> str:
    package, kind, _ = _split_ros_type(ros_type, expected_kind)
    return f'import {package}.{kind}'


def _ros_type_to_py(ros_type: str, expected_kind: str) -> str:
    return '.'.join(_split_ros_type(ros_type, expected_kind))


_HISTORY = {
    'KEEP_LAST': 'rclpy.qos.HistoryPolicy.KEEP_LAST',
    'KEEP_ALL': 'rclpy.qos.HistoryPolicy.KEEP_ALL',
    'SYSTEM_DEFAULT': 'rclpy.qos.HistoryPolicy.SYSTEM_DEFAULT',
}
_RELIABILITY = {
    'RELIABLE': 'rclpy.qos.ReliabilityPolicy.RELIABLE',
    'BEST_EFFORT': 'rclpy.qos.ReliabilityPolicy.BEST_EFFORT',
    'SYSTEM_DEFAULT': 'rclpy.qos.ReliabilityPolicy.SYSTEM_DEFAULT',
    'BEST_AVAILABLE': 'rclpy.qos.ReliabilityPolicy.BEST_AVAILABLE',
}
_DURABILITY = {
    'TRANSIENT_LOCAL': 'rclpy.qos.DurabilityPolicy.TRANSIENT_LOCAL',
    'VOLATILE': 'rclpy.qos.DurabilityPolicy.VOLATILE',
    'SYSTEM_DEFAULT': 'rclpy.qos.DurabilityPolicy.SYSTEM_DEFAULT',
    'BEST_AVAILABLE': 'rclpy.qos.DurabilityPolicy.BEST_AVAILABLE',
}
_LIVELINESS = {
    'AUTOMATIC': 'rclpy.qos.LivelinessPolicy.AUTOMATIC',
    'MANUAL_BY_TOPIC': 'rclpy.qos.LivelinessPolicy.MANUAL_BY_TOPIC',
    'SYSTEM_DEFAULT': 'rclpy.qos.LivelinessPolicy.SYSTEM_DEFAULT',
    'BEST_AVAILABLE': 'rclpy.qos.LivelinessPolicy.BEST_AVAILABLE',
}


def _enum_value(value):
    return value.value if hasattr(value, 'value') else value


def _qos_to_py(qos) -> str:
    """Render a NoDL QoS profile as an ``rclpy.qos.QoSProfile`` expression."""
    args = [
        f'history={_HISTORY[_enum_value(qos.history)]}',
        f'depth={int(qos.depth) if qos.depth is not None else 10}',
        f'reliability={_RELIABILITY[_enum_value(qos.reliability)]}',
    ]
    for field, values in (('durability', _DURABILITY), ('liveliness', _LIVELINESS)):
        value = getattr(qos, field)
        if value is not None:
            args.append(f'{field}={values[_enum_value(value)]}')
    for field in ('deadline_ns', 'lifespan_ns', 'liveliness_lease_duration_ns'):
        value = getattr(qos, field)
        if value is not None and value > 0:
            args.append(f'{field.removesuffix("_ns")}=Duration(nanoseconds={value})')
    arguments = '\n'.join(f'    {argument},' for argument in args)
    return f'rclpy.qos.QoSProfile(\n{arguments}\n)'


def _endpoints(
    items,
    imports: set[str],
    kind: str,
    member_prefix: str,
    callback_prefix: str | None = None,
    callback_groups: dict[str, str] | None = None,
) -> list[dict]:
    result = []
    for endpoint in items or []:
        imports.add(_ros_type_to_import(endpoint.type, kind))
        identifier = to_member_name(endpoint.name, endpoint.alias)
        item = {
            'identifier': identifier,
            'name': endpoint.name,
            'py_type': _ros_type_to_py(endpoint.type, kind),
            'member_name': f'{member_prefix}{identifier}',
        }
        if callback_prefix:
            item['callback_name'] = f'{callback_prefix}{identifier}'
        if callback_groups and endpoint.name in callback_groups:
            item['callback_group'] = callback_groups[endpoint.name]
        if getattr(endpoint, 'qos', None) is not None:
            item['qos_py'] = _qos_to_py(endpoint.qos)
        result.append(item)
    return result


def generate_parameter_yaml(doc: NodlDocument, target_name: str) -> str | None:
    """Render the input consumed by ``generate_parameter_library_py``."""
    if not doc.parameters:
        return None
    parameters = nest_dotted_parameters({
        name: json.loads(definition.json(by_alias=True, exclude_none=True))
        for name, definition in doc.parameters.items()
    })
    return yaml.safe_dump({_target_to_node_name(target_name): parameters}, default_flow_style=False, sort_keys=False)


def _parse_codegen_python(config: dict) -> CodegenPython:
    """Parse schema-valid ``codegen.python`` metadata, rejecting Python keywords as names."""
    names = config['module'].split('.') if 'module' in config else []
    names += [config[field] for field in ('class', 'publisher_method') if field in config]
    invalid = next((name for name in names if keyword.iskeyword(name)), None)
    if invalid is not None:
        raise ValidationError(f'{invalid!r} is a Python keyword, not a valid codegen.python name')
    return CodegenPython.parse_obj(config)


CODEGEN_PY_SCHEMA = CodegenSchema(
    key='python',
    schema=Path(__file__).parent / 'schemas' / 'codegen_python.schema.yaml',
    parse=_parse_codegen_python,
)


_GROUP_CLASSES = {
    'MUTUALLY_EXCLUSIVE': 'MutuallyExclusiveCallbackGroup',
    'REENTRANT': 'ReentrantCallbackGroup',
}


def _group_member(name: str) -> str:
    return f'_nodl_callback_group_{name}'


def _plain_callback_groups(groups: dict[str, CallbackGroup]) -> dict[str, dict[str, list[str]]]:
    """Reduce callback group models to the group name, category and endpoint names the shared helpers take."""
    return {name: group.dict(exclude={'type'}, exclude_none=True) for name, group in groups.items()}


class PythonPlanner(CodegenPlanner[CodegenPython]):
    """Find the base class and callback groups, and generate every included document without ``codegen.python``.

    The root may have role ``NODE``, whose ``callback_groups`` set :attr:`callback_groups`.
    The walk stops at an included document with ``codegen.python``, since it already has an implementation.
    ``BASE_CLASS`` contributes its class, and ``NO_GENERATE`` contributes nothing.
    :meth:`finalize` sets :attr:`base_class` to the single base class,
    or keeps the implicit ``rclpy.node.Node`` base if there is none.
    """

    def __init__(self) -> None:
        self.base_classes: list[CodegenPython] = []
        self.base_class: CodegenPython = _DEFAULT_BASE
        self.callback_groups: dict[str, CallbackGroup] = {}
        self._errors: list[str] = []

    def root(self, config: Optional[CodegenPython]) -> None:
        if config is None:
            return
        if config.role is not Role.NODE:
            raise CodegenError(
                f'The root document has codegen.python role {config.role.value}, '
                'which describes an included provider, not the node being generated. '
                'The root may carry only role NODE. '
                'Move the provider metadata to an included document or omit codegen.python on the root.'
            )
        self.callback_groups = config.callback_groups or {}

    def visit(self, included: IncludedDocument, config: Optional[CodegenPython]) -> Walk:
        if config is None:
            return Walk.CONTINUE
        if config.role is Role.BASE_CLASS:
            self.base_classes.append(config)
        elif config.role is Role.NODE:
            self._errors.append(
                'codegen.python role NODE is only valid on the root document being generated, '
                f'but {included.ref} ({included.path}) declares it.'
            )
        return Walk.STOP

    def finalize(self) -> None:
        """Set :attr:`base_class` to the single base class, if there is one.

        Raises :class:`CodegenError` if a document has a role that is invalid where it is,
        or if multiple base classes are found.
        """
        if self._errors:
            raise CodegenError('\n'.join(self._errors))
        if len(self.base_classes) > 1:
            classes = ', '.join(base.class_ for base in self.base_classes if base.class_ is not None)
            raise CodegenError(
                f'Multiple conflicting Python base class providers found: {classes}. '
                'A generated node can only inherit from one base class.'
            )
        if self.base_classes:
            self.base_class = self.base_classes[0]


def _render_python(
    doc: NodlDocument,
    target_name: str,
    base: CodegenPython = _DEFAULT_BASE,
    callback_groups: dict[str, CallbackGroup] | None = None,
) -> str:
    """Render an already resolved document of only the entities to generate."""
    if doc.include:
        raise NotImplementedError('_render_python requires a resolved, flat NoDL document')
    if not target_name.isidentifier() or keyword.iskeyword(target_name):
        raise ValueError(f'target name must be a valid Python identifier: {target_name!r}')

    imports = {f'from {base.module} import {base.class_}'}
    groups = dict(sorted((callback_groups or {}).items()))
    assignments = {
        category: {endpoint: _group_member(name) for endpoint, name in endpoints.items()}
        for category, endpoints in group_assignments(_plain_callback_groups(groups)).items()
    }
    publishers = _endpoints(doc.publishers, imports, 'msg', 'pub_')
    subscriptions = _endpoints(
        doc.subscriptions, imports, 'msg', 'sub_', 'on_', callback_groups=assignments.get('subscriptions')
    )
    service_servers = _endpoints(
        doc.service_servers, imports, 'srv', 'srv_', 'on_', callback_groups=assignments.get('service_servers')
    )
    service_clients = _endpoints(
        doc.service_clients, imports, 'srv', 'cli_', callback_groups=assignments.get('service_clients')
    )
    action_servers = _endpoints(
        doc.action_servers,
        imports,
        'action',
        'action_srv_',
        'execute_',
        callback_groups=assignments.get('action_servers'),
    )
    action_clients = _endpoints(
        doc.action_clients, imports, 'action', 'action_cli_', callback_groups=assignments.get('action_clients')
    )
    group_classes = {_GROUP_CLASSES[group.type.value] for group in groups.values()}
    imports.update(f'from rclpy.callback_groups import {group_class}' for group_class in group_classes)
    names = [
        item['member_name']
        for items in (publishers, subscriptions, service_servers, service_clients, action_servers, action_clients)
        for item in items
    ]
    names.extend(item['callback_name'] for items in (subscriptions, service_servers, action_servers) for item in items)
    names.extend(f'on_{item["identifier"]}{suffix}' for item in action_servers for suffix in ('_goal', '_cancel'))
    validate_generated_names(names)
    if subscriptions or service_servers or action_servers:
        imports.add('import abc')
    if base.lifecycle and (subscriptions or service_servers):
        imports.add('from nodl_runtime_py.managed import Managed')
    if base.lifecycle and service_servers:
        imports.add('from nodl_runtime_py._service import destroy_service')
    if base.lifecycle and (service_clients or action_clients):
        imports.add('from nodl_runtime_py.gated import Gated')
    if action_servers or action_clients:
        imports.add('import rclpy.action')
    qos_endpoints = (
        (doc.publishers or []) + (doc.subscriptions or []) + (doc.service_servers or []) + (doc.service_clients or [])
    )
    qos_profiles = [endpoint.qos for endpoint in qos_endpoints if endpoint.qos is not None]
    if qos_profiles:
        imports.add('import rclpy.qos')
    if any(
        (qos.deadline_ns or 0) > 0 or (qos.lifespan_ns or 0) > 0 or (qos.liveliness_lease_duration_ns or 0) > 0
        for qos in qos_profiles
    ):
        imports.add('from rclpy.duration import Duration')

    template = (
        importlib.resources.files('nodl_generator_py').joinpath('templates/node.py.jinja2').read_text(encoding='utf-8')
    )
    environment = jinja2.Environment(trim_blocks=True, lstrip_blocks=True)
    return environment.from_string(template).render(
        class_name=_snake_to_pascal(target_name),
        base_class=base.class_,
        publisher_method=base.publisher_method,
        lifecycle=bool(base.lifecycle),
        node_name=_target_to_node_name(target_name),
        callback_groups=[
            {'member_name': _group_member(name), 'group_class': _GROUP_CLASSES[group.type.value]}
            for name, group in groups.items()
        ],
        imports=sorted(imports, key=lambda value: (value.startswith('from '), value)),
        params_module=f'{target_name}_parameters' if doc.parameters else None,
        publishers=publishers,
        subscriptions=subscriptions,
        service_servers=service_servers,
        service_clients=service_clients,
        action_servers=action_servers,
        action_clients=action_clients,
    )


def generate_python(source: Path, target_name: str) -> PythonGeneration:
    """Resolve includes and generate Python content from a NoDL source file."""
    planner = PythonPlanner()
    planned = plan(source, CODEGEN_PY_SCHEMA, planner)
    validate_callback_groups(_plain_callback_groups(planner.callback_groups), planned.doc)
    return PythonGeneration(
        module=_render_python(planned.doc, target_name, planner.base_class, planner.callback_groups),
        parameters_yaml=generate_parameter_yaml(planned.doc, target_name),
        sources=planned.sources,
    )


def write_generation(generation: PythonGeneration, output_dir: Path, target_name: str) -> Path:
    """Write the generated module, and its parameter module when it has parameters, into ``output_dir``.

    :return: Path of the generated module.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / f'{target_name}.py'
    output.write_text(generation.module, encoding='utf-8')
    if generation.parameters_yaml is not None:
        from generate_parameter_library_py.generate_python_module import run

        parameters_input = output_dir / f'{target_name}_parameters.yaml'
        parameters_input.write_text(generation.parameters_yaml, encoding='utf-8')
        run(str(output_dir / f'{target_name}_parameters.py'), str(parameters_input), validation_module='')
    return output


def format_cmake_deps(target_name: str, sources: list[Path]) -> str:
    """Render the transitive NoDL source list consumed by CMake."""
    lines = [
        '# Auto-generated by nodl_generator_py --cmake-deps',
        '# Do not edit.',
        f'set({target_name}_NODL_SOURCES',
        *(f'  {source}' for source in sources),
        ')',
    ]
    return '\n'.join(lines) + '\n'
