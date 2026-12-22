# NoDL Schema reference

The following reference is generated from {repo}`nodl_schema/nodl_schema/schemas/nodl.schema.yaml`, which is the canonical source.

## Schema Version

The NoDL schema is [JSON Schema Draft 7](https://json-schema.org/draft-07).
This was chosen chosen to trivially support all live ROS 2 distributions - the key limitation being the system packages available on Ubuntu 22.04 Jammy with ROS 2 Humble.
After Humble EOL in May 2027, we will consider updating to a newer JSON Schema draft version.

## Node document

```{eval-rst}
.. json:schema:: Nodl
   :title: NoDL document
```

A node document references these shared types (generated from the schema's
`definitions`, see {repo}`nodl/doc/conf.py`):

```{eval-rst}
.. include:: _generated/schemas/nodl_definitions.txt
```

## Parameter schema

Parameters reference the subschema {repo}`nodl_schema/nodl_schema/schemas/parameter.schema.yaml`.
This is a formalization of the implicit schema defined by [`generate_parameter_library`](https://github.com/pickNikRobotics/generate_parameter_library) - NoDL builds on that work rather than reinventing the wheel.
The ``byte_array`` parameter type represents a sequence of byte integers from ``0`` through ``255``.

### Parameter names and namespaces

Use nested groups or dotted names to declare parameters.
These declarations produce the ROS parameters `colour.r` and `colour.g`.

```yaml
parameters:
  colour:
    r:
      type: double
  colour.g:
    type: double
```

The loader flattens groups to dotted names before creating the typed model.
Declaring a parameter twice, such as `colour.r` in both forms, is an error.
Parameters may share a namespace, but a parameter cannot also be that namespace.
For example, declaring both `colour` and `colour.r` is invalid, including when the declarations come from different included documents.

### Mapped parameters

Use `generate_parameter_library`'s `__map_<keys>` syntax to repeat fields for each name in a top-level `string_array`.

```yaml
parameters:
  joints:
    type: string_array
    read_only: true
    validation:
      unique<>: []
  gains:
    __map_joints:
      p: {type: double}
      d: {type: double, default_value: 0.0}
```

With `joints: [shoulder, elbow]` in the ROS parameter file, the generated listener declares
`gains.shoulder.p`, `gains.shoulder.d`, `gains.elbow.p` and `gains.elbow.d` at initialization.
Supply both `p` values.
Each `d` defaults to `0.0`.
Here `read_only` fixes the list at startup and `unique<>` rejects duplicate names.

The C++ and Python generators check the key reference after resolving includes.
Use one map per group, without fixed siblings or nested maps.
Keep the key array name unambiguous in enclosing groups.
The dotted spelling `gains.__map_joints.p` works too.

### Parameter types, defaults, and validators

Validation also enforces rules that JSON Schema cannot express.
A `default_value` must match the parameter `type`, and a fixed-size type's default may not exceed its size.
An `int` default or validator argument is accepted for a `double` parameter, but not the reverse.
A `none` parameter takes no default and no built-in validators.

Each built-in validator must apply to the parameter `type`:

| Validators | Applies to |
| --- | --- |
| `bounds`, `lt`, `gt`, `lt_eq`, `gt_eq` | `int`, `double` |
| `one_of` | any scalar type |
| `fixed_size`, `size_gt`, `size_lt`, `not_empty` | `string` types and all array types |
| `unique`, `subset_of` | all array types |
| `element_bounds`, `lower_element_bounds`, `upper_element_bounds` | numeric array types |

Values passed to a validator (bounds, `one_of` options, `subset_of` members) must match the parameter's element type,
and a lower bound may not exceed its upper bound.
Custom, namespace-qualified validators are not checked.

```{eval-rst}
.. include:: _generated/schemas/parameter_definitions.txt
```
