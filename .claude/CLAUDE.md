# Design Philosophy

## Composability

Build atomic tools and functions that are useful on their own, not shaped around the one caller you happen to have.
Define a component's interface in terms of its own domain (references in, references out; bytes in, bytes out),
never in terms of the context that calls it today.
A good smell test: it is usable and testable from a shell or a REPL with no knowledge of the larger system.
Push context-specific assembly (which files, which mappings, what environment) out to the edges (the caller, the build glue) and keep the core general.
Pass data explicitly as arguments or streams rather than reading ambient state or files by convention.
This is the Unix philosophy: small pieces doing one thing, joined by simple explicit interfaces instead of shared assumptions.
Prefer separation of concerns over convenience coupling, even when the coupling would save a few lines now.

## Declarative and Functional by default

Prefer declarative or functional code - side effects are hard to reason about - whereas clear intent, interfaces, and output are not.

# Style

For text: attempt one sentence per line, in docstrings, comments, and documentation.
Where sentences are too long, try to break on clauses (commas, usually) rather than a fixed width.

Trust `pre-commit` autoformatters to maintain line length, import order, and other basic style rules, do not spend any effort on it.

# Atomic diffs

After prototyping a feature, break it up into independent parts that can be reviewed and merged on their own.
Aim for small, clear PRs.

# Delivery

Keep changes concise and easy to review.
Add focused tests for new behavior.
Add or update documentation and examples for user-facing features.
Treat tutorial commands and code as tested product interfaces.
Back runnable examples and intentional failure cases with executable fixtures.
Reuse tested source in documentation where practical.
Prefer existing project patterns over new abstractions unless the new abstraction enables a concrete reuse case.

# Package descriptions

A package's `package.xml` `<description>` is the one place to write its description.
The docs package list is generated from it at build time, and the README links to that list rather than repeating it.

# Adding a package

A new package directory is picked up by colcon, but these files list packages by hand.
- `release-please-config.json`: add its `package.xml` to `extra-files`, for every package including tests and tutorials. `tools/check_release_versions.py` fails CI when one is missing. See [RELEASING.md](RELEASING.md).
- `.github/workflows/test.yml`: add the directory to the brace list in the path filter, and the package name to `package-name` for any package whose tests CI should run. A package that is only built as a dependency still needs the filter entry.
- `nodl/doc/package_docs.py` `PACKAGES` and the toctree in `nodl/doc/packages.md`: add a documented package (one with `doc/overview.md`) to both. Test fixtures, tutorials and the `nodl` metapackage are not listed.
- `rosdoc2.yaml` in the package directory: add one for a documented package. `.github/workflows/rosdoc2.yml` finds it by that file and needs no edit.
- `nodl/package.xml`: add an `exec_depend` only if the metapackage should pull the package in.
- `nodl/rosdoc2/index.rst`: add a row to the package table.

The docs package list and the README take the description from `package.xml`, so write it there only.
