# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Sphinx configuration for the NoDL project documentation."""

import os
import sys
from pathlib import Path

# Make this directory importable so the local schema_reference helper resolves.
# (sys.path entries must be str, not Path, or the import machinery ignores them.)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cmake_api_docs
import package_docs
import schema_reference

project = 'NoDL'
copyright = '2026, Open Source Robotics Foundation, Inc.'
author = 'NoDL contributors'
html_title = 'NoDL: Node Definition Language'

extensions = [
    'myst_parser',
    'sphinx_tabs.tabs',
    'sphinx_immaterial',
    'sphinx_immaterial.apidoc.json.domain',
    'sphinx.ext.extlinks',
    'sphinx.ext.intersphinx',
    # cmake:command domain for the generated CMake API page (see cmake_api_docs.py), with typed :param: fields
    'sphinxcontrib.moderncmakedomain',
    'cmake_fields',
    # Dogfood our own extension by rendering an example NoDL
    'nodl_docgen',
]

# -- Cross-references between packages and the top-level site ----------------
# Per-package docs reference top-level concepts through the 'nodl' inventory, e.g. {external+nodl:doc}`/concepts`.
# Standalone rosdoc2 builds resolve the same role against this published inventory (see each package's doc/conf.py).
# In this combined build the 'nodl' inventory is this very site, so those links point at the published top-level pages
# rather than the in-build copies. That keeps one link style working in both build contexts; the only cost is that a
# package page in a PR preview links "up" to the published concepts, which are stable.
intersphinx_mapping = {
    'nodl': ('https://nodl.readthedocs.io/en/latest/', None),
}

# -- Schema reference rendering ----------------------------------------------
# schema.md documents the canonical nodl_schema schemas via the sphinx-immaterial JSON domain
# schema_reference.py prepares them
json_schemas = [schema_reference.SCHEMA_GLOB]
json_schema_validate = True

# -- GitHub source links -----------------------------------------------------
if os.environ.get('READTHEDOCS_VERSION_TYPE') == 'external':
    # For PR builds RTD sets it to the PR number, which is not a valid GitHub ref, so we substitute the commit SHA instead.
    _repo_ref = os.environ.get('READTHEDOCS_GIT_COMMIT_HASH', 'main')
else:
    # For branch/tag builds (including local/GitHub Actions), this is the readable ref name.
    _repo_ref = os.environ.get('READTHEDOCS_GIT_IDENTIFIER', 'main')

extlinks = {
    'repo': (f'https://github.com/ros-tooling/nodl/blob/{_repo_ref}/%s', '%s'),
    # Package overviews are staged in _generated/packages/<package>/.
    'guide': ('../../../%s.html', '%s'),
}

myst_enable_extensions = [
    'colon_fence',
    'deflist',
    'fieldlist',
    'tasklist',
]

source_suffix = {
    '.md': 'markdown',
    '.rst': 'restructuredtext',
}

# -- HTML output (sphinx-immaterial) -----------------------------------------
html_theme = 'sphinx_immaterial'
html_static_path = ['_static']
html_css_files = ['custom.css']
# Paths are relative to this dir; Sphinx copies them into _static automatically.
# The logo/favicon are committed assets derived from the full-res nodl_logo.png:
#   convert nodl_logo.png -resize 200x -strip nodl_logo_small.png
#   convert nodl_logo.png -background none -define icon:auto-resize=16,32,48 nodl_favicon.ico
html_logo = 'nodl_logo_small.png'
html_favicon = 'nodl_favicon.ico'
html_theme_options = {
    'icon': {'repo': 'fontawesome/brands/github'},
    'repo_url': 'https://github.com/ros-tooling/nodl',
    'repo_name': 'ros-tooling/nodl',
    'edit_uri': f'blob/{_repo_ref}/nodl/doc',
    'features': [
        'navigation.expand',
        'navigation.top',
        'toc.follow',
        'search.highlight',
        'search.share',
        'content.code.copy',
    ],
    'palette': [
        {
            'media': '(prefers-color-scheme: light)',
            'scheme': 'default',
            'primary': 'blue',
            'accent': 'light-blue',
            'toggle': {
                'icon': 'material/lightbulb-outline',
                'name': 'Switch to dark mode',
            },
        },
        {
            'media': '(prefers-color-scheme: dark)',
            'scheme': 'slate',
            'primary': 'blue',
            'accent': 'light-blue',
            'toggle': {
                'icon': 'material/lightbulb',
                'name': 'Switch to light mode',
            },
        },
    ],
}

exclude_patterns = ['_build', '.venv', '.pytest_cache', 'Thumbs.db', '.DS_Store']

# sphinxcontrib.moderncmakedomain does not implement resolve_any_xref, so MyST warns once per build (myst.domains).
# MyST then falls back to resolve_xref for that domain, which still works, so only the warning is hidden.
suppress_warnings = ['myst.domains']


def setup(app):
    """Prepare the schema reference before the JSON domain reads the schemas, and stage per-package docs and CMake API, and register the package description directive and role."""
    schema_reference.mirror_schemas_for_docs()
    schema_reference.patch_object_value_type()
    package_docs.mirror_package_docs()
    cmake_api_docs.generate_cmake_api_docs()
    app.add_directive('package-list', package_docs.PackageList)
    app.add_role('package-description', package_docs.package_description_role)
