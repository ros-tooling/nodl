# NoDL Concepts

A NoDL document declares a ROS 2 node's public interface.
It can be consumed:

1. at **runtime** by conformance testing and health monitoring
1. at **build time** by code generators
1. at **documentation time** to describe a node for its users

## Node identity

A NoDL document does _not_ declare its own name, package, or namespace.
Those come from the containing ROS package and the file's location within it.
The document describes interfaces, not identity.

## Node interfaces

NoDL defines the interface surface exposed by a ROS 2 node.
Those interfaces are:

- **Parameters** — typed, with optional default value, description, read-only flag, and validation rules.
- **Topic endpoints: Publishers and subscriptions** — name, type, and QoS profile.
- **Service endpoints: servers and clients** — name, type, and QoS profile.
- **Action endpoints: servers and clients** — name and type.

See the [schema reference](schema.md) for field-by-field detail.

## Syntax & Frontend(s)

The schema is JSON Schema.
By default, YAML and JSON files are accepted interchangeably as input; both deserialize to the same document model.
Tools should not assume any particular extension (such as `.nodl.yaml`) or a single frontend.

## Validation

NoDL files are validated both at build time (by the `ament_nodl` CMake macros, before install) and at runtime (by `nodl_schema.load_nodl`).
Authoring errors surface during the build of the package that owns the file, not at runtime, so a misconfigured node never ships.

## Usage models

A NoDL document and a node's code relate in one of two directions, depending on which one is the source of truth.

### Specification to node: code generation

The document is the source of truth, and code generation makes the node's interface exist.

1. Write a NoDL document.
1. Generate the node's interface code with `nodl_generator_cpp` or `nodl_generator_py`, and write the node's behavior against it.

This suits new nodes, and existing nodes migrating to NoDL.

### Node to specification: inspection

The existing node is the source of truth, and the document describes it.

1. Run the node, or read its source.
1. Produce a NoDL document of its interface, for example with `ros2 nodl describe`.

This brings documentation, system analysis and drift detection to nodes that do not generate their interface.

In both directions, conformance checks keep the document and the running node in agreement.
