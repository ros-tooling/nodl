#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Regenerate pydantic models from JSON schemas.

Covers nodl_schema (nodl.schema.yaml + parameter.schema.yaml),
nodl_generator_cpp (codegen_cpp.schema.yaml), and
nodl_generator_py (codegen_python.schema.yaml).
The pre-commit hook and CI both invoke this script.

Requires (pinned to match polymath_code_standard so the generated file is a
fixed point for the polymath-python pre-commit hook):
- datamodel-code-generator==0.25.9 (last version with pydantic v1 output)
- ruff==0.11.5
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

# nodl_schema
NODL_SCHEMA = REPO_ROOT / 'nodl_schema' / 'nodl_schema' / 'schemas' / 'nodl.schema.yaml'
NODL_OUTPUT = REPO_ROOT / 'nodl_schema' / 'nodl_schema' / 'models.py'
PARAMETER_SCHEMA = REPO_ROOT / 'nodl_schema' / 'nodl_schema' / 'schemas' / 'parameter.schema.yaml'

# nodl_generator_cpp
CODEGEN_CPP_SCHEMA = REPO_ROOT / 'nodl_generator_cpp' / 'nodl_generator_cpp' / 'schemas' / 'codegen_cpp.schema.yaml'
CODEGEN_CPP_OUTPUT = REPO_ROOT / 'nodl_generator_cpp' / 'nodl_generator_cpp' / 'models.py'

# nodl_generator_py
CODEGEN_PYTHON_SCHEMA = REPO_ROOT / 'nodl_generator_py' / 'nodl_generator_py' / 'schemas' / 'codegen_python.schema.yaml'
CODEGEN_PYTHON_OUTPUT = REPO_ROOT / 'nodl_generator_py' / 'nodl_generator_py' / 'models.py'

# Mirrors polymath_code_standard/config/ruff.toml so the generated file passes
# the polymath-python hook without needing to be excluded. Keep in sync if
# polymath's config changes.
_RUFF_CONFIG_ARGS = [
    '--config',
    'line-length=120',
    '--config',
    'indent-width=4',
    '--config',
    'format.preview=true',
    '--config',
    'format.quote-style="single"',
    '--config',
    'format.indent-style="space"',
    '--config',
    'format.skip-magic-trailing-comma=false',
    '--config',
    'format.line-ending="lf"',
    '--config',
    'lint.select=["E4","E7","E9","F","I"]',
    '--config',
    'lint.fixable=["ALL"]',
]


def _copyright_header() -> str:
    return (
        f'# SPDX-FileCopyrightText: {datetime.date.today().year} '
        'Open Source Robotics Foundation, Inc.\n'
        '# SPDX-License-Identifier: Apache-2.0\n'
    )


_PYDANTIC_IMPORT_LINE = re.compile(r'^from pydantic import (.+)$', re.MULTILINE)


def _rewrite_pydantic_import(source: str) -> str:
    """Redirect ``from pydantic import ...`` through the ``pydantic.v1`` shim
    when available, so the v1-style generated code works on pydantic v2 too.

    On pydantic v1 the ``pydantic.v1`` submodule does not exist, so the import
    falls through to the top-level ``pydantic`` module. On pydantic v2 the
    ``pydantic.v1`` submodule is the v1 compatibility shim and exposes
    BaseModel/Extra/constr with v1 semantics.
    """

    def replace(match: re.Match) -> str:
        names = match.group(1)
        return f"""try:
    from pydantic.v1 import {names}
except ImportError:
    from pydantic import {names}"""

    return _PYDANTIC_IMPORT_LINE.sub(replace, source, count=1)


def _strip_orphan_root_classes(source: str) -> str:
    """Delete BaseModel classes whose only field is ``__root__`` and that are
    never referenced elsewhere in the file.

    --collapse-root-models inlines all uses of root types, but the generator
    still emits the original class definition. Those orphan classes use the
    ``__root__`` field syntax, which pydantic v2 rejects with a TypeError.
    Stripping them keeps the output usable on both v1 (humble/jazzy)
    and v2 (lyrical+).
    """
    class_pattern = re.compile(
        r'^class (\w+)\(BaseModel\):\n((?:    .*\n|\n)+?)(?=^class |\Z)',
        re.MULTILINE,
    )
    while True:
        removed = False
        for match in class_pattern.finditer(source):
            name, body = match.group(1), match.group(2)
            if '__root__:' not in body:
                continue
            # Reference check: name used anywhere outside its own definition.
            elsewhere = source[: match.start()] + source[match.end() :]
            if re.search(rf'\b{re.escape(name)}\b', elsewhere):
                continue
            source = source[: match.start()] + source[match.end() :]
            removed = True
            break
        if not removed:
            return source


def _allow_custom_validators(source: str) -> str:
    """Let ``Validation`` hold the custom validators that the schema allows with ``patternProperties``.

    datamodel-codegen ignores ``patternProperties`` next to ``properties``,
    so with ``additionalProperties: false`` the model forbids every custom validator.
    Allow extra fields on ``Validation`` instead, and reject the names that no pattern matches, as the schema does.
    """
    schema = yaml.safe_load(PARAMETER_SCHEMA.read_text(encoding='utf-8'))
    patterns = tuple(schema['definitions']['validation']['patternProperties'])
    start = source.index('\nclass Validation(BaseModel):\n')
    forbid = '    class Config:\n        extra = Extra.forbid\n'
    at = source.index(forbid, start)
    assert at < source.index('\nclass ', start + 1), 'Validation has no Config forbidding extra fields'
    allow = (
        '    class Config:\n'
        '        extra = Extra.allow\n'
        '\n'
        '    @root_validator(pre=True)\n'
        '    def _reject_unknown_validators(cls, values: dict[str, Any]) -> dict[str, Any]:\n'
        f'        patterns = {patterns!r}\n'
        '        known = {field.alias for field in cls.__fields__.values()}\n'
        '        unknown = sorted(\n'
        '            name for name in values if name not in known and not any(re.search(p, name) for p in patterns)\n'
        '        )\n'
        '        if unknown:\n'
        "            raise ValueError(f'unknown validators {unknown}, custom validators need a namespace-qualified name')\n"
        '        return values\n'
    )
    source = source[:at] + allow + source[at + len(forbid) :]
    source = source.replace('\nfrom enum import Enum\n', '\nimport re\nfrom enum import Enum\n', 1)
    return _PYDANTIC_IMPORT_LINE.sub(
        lambda match: f'from pydantic import {match.group(1)}, root_validator', source, count=1
    )


def _generate(
    schema: Path,
    output: Path,
    class_name: str,
    *,
    strict_types: tuple[str, ...] = (),
    postprocess: Callable[[str], str] | None = None,
) -> int:
    """Run datamodel-codegen for a single schema → models file."""
    cmd = [
        'datamodel-codegen',
        '--input',
        str(schema),
        '--input-file-type',
        'jsonschema',
        '--output',
        str(output),
        '--output-model-type',
        'pydantic.BaseModel',
        '--target-python-version',
        '3.10',
        '--use-schema-description',
        '--use-standard-collections',
        '--collapse-root-models',
        '--class-name',
        class_name,
        '--disable-timestamp',
    ]
    if strict_types:
        cmd.extend(['--strict-types', *strict_types])
    result = subprocess.run(cmd)
    if result.returncode != 0:
        return result.returncode
    text = output.read_text(encoding='utf-8')
    text = _strip_orphan_root_classes(text)
    if postprocess is not None:
        text = postprocess(text)
    text = _rewrite_pydantic_import(text)
    output.write_text(_copyright_header() + text)
    subprocess.run(['ruff', 'format', *_RUFF_CONFIG_ARGS, str(output)], check=True)
    subprocess.run(['ruff', 'check', '--fix', *_RUFF_CONFIG_ARGS, str(output)], check=False)
    return 0


def main() -> int:
    # The loader normalizes nested parameter declarations before constructing NodlDocument.
    # Generate the model for that flat representation, reusing the schema's leaf definition.
    schema = yaml.safe_load(NODL_SCHEMA.read_text(encoding='utf-8'))
    entry = schema['definitions'].pop('parameter_entry')
    schema['properties']['parameters']['additionalProperties'] = entry['then']
    with TemporaryDirectory() as tmp_dir:
        model_schema = Path(tmp_dir) / NODL_SCHEMA.name
        model_schema.write_text(yaml.safe_dump(schema, sort_keys=False), encoding='utf-8')
        shutil.copyfile(PARAMETER_SCHEMA, model_schema.parent / PARAMETER_SCHEMA.name)
        rc = _generate(
            model_schema,
            NODL_OUTPUT,
            'NodlDocument',
            strict_types=('int', 'float'),
            postprocess=_allow_custom_validators,
        )
    if rc != 0:
        return rc
    rc = _generate(CODEGEN_CPP_SCHEMA, CODEGEN_CPP_OUTPUT, 'CodegenCpp')
    if rc != 0:
        return rc
    return _generate(CODEGEN_PYTHON_SCHEMA, CODEGEN_PYTHON_OUTPUT, 'CodegenPython')


if __name__ == '__main__':
    sys.exit(main())
