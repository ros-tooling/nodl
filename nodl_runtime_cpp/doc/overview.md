# nodl_runtime_cpp

`nodl_runtime_cpp` is a header-only package providing shared utilities for C++ nodes, especially those that `nodl_generator_cpp` generates.

It currently provides a wrapper class for `rclcpp_lifecycle::LifecycleNode` to enable a reusable pattern for consistently managing the state and behavior of endpoint entities,
and a `Responder` that answers a service request after its callback returns.

```xml
<depend>nodl_runtime_cpp</depend>
```

```cmake
find_package(nodl_runtime_cpp REQUIRED)
target_link_libraries(my_node nodl_runtime_cpp::nodl_runtime_cpp)
```

## Lifecycle node

`nodl_runtime_cpp::LifecycleNode` derives `rclcpp_lifecycle::LifecycleNode` to provide a more opinionated and automated default behavior.
It implements and marks as `final` the standard lifecycle methods (`on_configure`, `on_activate`, `on_deactivate`, `on_cleanup`, `on_shutdown` and `on_error`) to manage the node's endpoints in a standard way.
It provides new optional hooks for node authors to add custom behavior on each transition: `handle_configure`, `handle_activate`, `handle_deactivate`, `handle_cleanup`, `handle_shutdown` and `handle_error`.
Each hook takes the previous state and returns a `CallbackReturn` -- the default implementations just return `SUCCESS`.
An authored subclass defines the hook that matches the transition instead of an `on_*` method.
To move a handwritten lifecycle node to this class, see [Migrating a handwritten lifecycle node](https://nodl.readthedocs.io/en/latest/migrating-lifecycle-nodes.html).

### Endpoints created on activation

While the node is not active it serves no incoming traffic.
Incoming endpoints, which a peer initiates (subscriptions and service servers), therefore exist only while the node is active.
A `nodl_runtime_cpp::Managed<EntityT>` member holds such an endpoint.
The node creates it when it activates and destroys it when it deactivates.
Declare it as a member of the node and construct it in the member initializer list with the node and a function that returns the endpoint:

```{literalinclude} examples/lifecycle_node.cpp
:language: cpp
:dedent: 2
:start-at: nodl_runtime_cpp::Managed<
:end-at: }};
```

A default member initializer, as above, keeps the declaration and the creation together.
A mixin that adds endpoints takes the node in its constructor and initializes its `Managed` members the same way.
`explicit operator bool` is true while the endpoint exists.
`nodl_runtime_cpp::Managed` is not `rclcpp_lifecycle::ManagedEntityInterface`, which `rclcpp_lifecycle` uses for its own entities.

Each `Managed` member registers an activation slot, a pair of functions that create and destroy one endpoint.
`add_activation_slot(create, destroy)` is the underlying primitive, for an endpoint that `Managed` does not fit.
Slots follow these rules:

- Slots are created in declaration order, which is registration order, and destroyed in reverse order.
  Reordering `Managed` members changes the order of creation.
  Members of a base class register before members of a subclass.
- `destroy` runs on deactivation, shutdown and error from the active state, and when `handle_activate` fails or a later slot throws.
- A `create` that throws destroys the slots created before it, and the activation ends in ERROR.
- Registering a slot or constructing a `Managed` while the node is activating or active throws `std::logic_error`, including from a `create`.
- Destroying a `Managed` while the node is not active unregisters its slot.
- Destroying a `Managed` while the node is activating or active and owned by a `std::shared_ptr` that is not being released is an error: it logs an error, destroys the endpoint and unregisters the slot.
- Destroying a node while it is active is not an error. It destroys its members, and no `destroy` runs.
- The error is detected only for a node owned by a `std::shared_ptr`, as a node created with `std::make_shared` or by a component container is. A node on the stack is always treated as being destroyed.
- Create and destroy `Managed` objects from the thread that requests the transitions.
- Destroying the slots wakes the executor that spins the node, so the executor releases the endpoints it still holds.

A subscription or service server exists only while the node is active, so use it only where the node is active:
callbacks in the default callback group, timers that `handle_activate` creates, and the hooks.
That holds when transitions are requested through the lifecycle services, which an executor serializes with the default callback group.
A transition that another thread requests by calling `activate()` or `deactivate()` directly is not serialized with the callbacks, and the endpoint is destroyed while a callback may use it.

Creating endpoints on activation has these costs:

- A message published while the node is inactive is not received by a volatile subscription.
- Discovery of the new endpoint starts at activation, so a publisher or a service client may take a moment to match it.
- A service request sent while the node is inactive is not served, and the service is not discoverable.
- Activation fails if an endpoint cannot be created.

### Outgoing entities handed out while active

A `nodl_runtime_cpp::Gated<EntityT>` member holds an entity that the node uses to initiate traffic, such as a service client or an action client.
The entity exists for the lifetime of the node, and `get()` returns it only while the node is active.
Declare it as a member and construct it in the member initializer list with the node and the entity:

```{literalinclude} examples/lifecycle_node.cpp
:language: cpp
:dedent: 2
:start-at: nodl_runtime_cpp::Gated<
:end-at: ("notify")};
```

Check the result of `get()` at each use:

```{literalinclude} examples/lifecycle_node.cpp
:language: cpp
:dedent: 4
:start-at: if (auto client = cli_notify_.get())
:end-at: }
```

`get()` follows these rules:

- It returns null until the node activates, and again after it deactivates, shuts down or fails to activate.
- It returns the entity in `handle_activate` and in `handle_deactivate`, and everywhere between them.
- It is lock-free and safe to call from any thread.
- A pointer obtained while the node is active stays usable after it deactivates, as a `LifecyclePublisher` pointer does.
- A response, feedback or result for a call made while the node was active can arrive after it deactivates, and runs its callback.

`Gated` registers an activation slot like `Managed`, and `Gated` and `Managed` members register in declaration order together.
Destroying a `Gated` unregisters its slot in any state and logs no error, a pointer obtained earlier stays usable.
Constructing a `Gated` while the node is activating or active throws `std::logic_error`.

Together with `Managed`, this gives the rule for a lifecycle node: while it is not active, it sends no outgoing traffic and serves no incoming traffic.
Publishers are created in the constructor as `rclcpp_lifecycle::LifecyclePublisher`, which blocks publishing while the node is inactive.

An entity that exists while the node is inactive is discovered and matched from construction, so `wait_for_service` in `handle_activate` usually returns at once.

### State transitions

| Transition | Order |
|---|---|
| configure | hook only |
| activate | standard activation, create the slots, then hook. A result other than SUCCESS destroys the slots and runs the standard deactivation, and an exception destroys the slots |
| deactivate | hook, then if the hook returned SUCCESS destroy the slots and run the standard deactivation |
| cleanup | hook only |
| shutdown from active | `handle_deactivate`, destroy the slots, standard deactivation, then `handle_shutdown` |
| error from active | `handle_deactivate`, destroy the slots, standard deactivation, then `handle_error` |
| shutdown or error from unconfigured or inactive | hook only |

Some behavior specifics:

- On shutdown and error from the active state `handle_deactivate` runs first, so custom logic such as stopping timers and threads runs on every path that leaves the active state.
- A shutdown cannot be vetoed, so a result other than SUCCESS (including exceptions) from `handle_deactivate` on these paths is logged and ignored, and the shutdown or error hook runs regardless.
- An error that `handle_deactivate` caused by throwing does not run it again.
- A failed or throwing `handle_activate` does not run `handle_deactivate`.
- `handle_activate` can rely on the slots having been created, and a failing hook leaves the node inactive with the slots destroyed.
- A failing `handle_deactivate` leaves the node active and keeps the slots.
- Create timers and start threads last in `handle_activate`, so that a failing hook leaves none of them firing on missing endpoints.
- A hook that throws is turned into ERROR by `rclcpp_lifecycle`, which runs `on_error`.
- When `handle_error` returns SUCCESS, the node ends unconfigured.

### Example

This example shows a hand-written (non-generated) node using `nodl_runtime_cpp::LifecycleNode` to illustrate using the lifecycle hooks to add custom behavior on state transitions.
It holds a `Managed` subscription, greets from `handle_activate` and from a timer that it creates there, and stops the timer in `handle_deactivate`.
An authored implementation of a generated node derives from the same class and defines the same hooks.

```{literalinclude} examples/lifecycle_node.cpp
:language: cpp
:start-at: /// Example of a non-generated
:end-before: int main
```

### Background

`rclcpp_lifecycle::LifecycleNode` activates its lifecycle publishers and other managed entities in its default `on_activate`, and deactivates them in `on_deactivate`.
A subclass that overrides those callbacks without calling the base class leaves them inactive.
Sealing the transition callbacks and offering hooks instead makes that standard behavior impossible to skip.

A subscription that exists while the node is inactive receives messages, and a `transient_local` subscription also receives the latched messages published before the node was configured.
Those messages run the callbacks of a node that is not active, even though a lifecycle node is expected to do no work until it activates.
Creating the subscription on activation delivers them after the node is active, and leaves them unconsumed until then.
It also removes the subscription from the graph while the node is inactive.

## Responder

A `nodl_runtime_cpp::Responder<ServiceT>` is a copyable handle that sends the response to one service request, from any thread and after the service callback returned.
It lets a service handler start a call to another service and return, so no executor thread waits for the reply.
`nodl_generator_cpp` passes one to the handler of each service listed in `codegen.cpp.deferred_service_servers`.
The guide [Calling services without blocking](https://nodl.readthedocs.io/en/latest/calling-services-without-blocking.html) shows it in a node.

```cpp
#include "nodl_runtime_cpp/responder.hpp"
```

A node that creates the service itself builds the handle in the `(service, request_header, request)` form of the rclcpp service callback:

```cpp
create_service<Srv>(
  "name",
  [this](std::shared_ptr<rclcpp::Service<Srv>> service, std::shared_ptr<rmw_request_id_t> header, Srv::Request::SharedPtr request) {
    nodl_runtime_cpp::Responder<Srv> responder(service, *header, get_logger());
    // Keep a copy of `responder` in the callback of a client call, and send the response there.
  });
```

A `Responder` follows these rules:

- Copies share one state, so a copy can go into a client callback, which rclcpp stores in a `std::function`.
- `send_response(response)` sends once across all copies and is safe from any thread.
  A second call throws `std::logic_error`.
- It holds the service weakly, so it never keeps a deactivated service alive.
  A `send_response` after the service is gone drops the response and logs a warning that names the service.
- When the last copy is destroyed without a response, it logs a warning that names the service.
- `send_response` can block the calling thread until the reader of the caller is matched, up to about 100 ms with Cyclone DDS and `max_blocking_time` with Fast DDS.
  Send from a callback group that tolerates a short stall.

A lifecycle node that creates the service itself closes its handles with `closed_after_now()` of `nodl_runtime_cpp::LifecycleNode`:

```cpp
Responder<Srv>(service, *header, get_logger(), closed_after_now());
```

A closed handle drops its response with the same warning as a handle whose service is gone, even while the executor still holds the service.
`nodl_generator_cpp` passes it for every deferred service of a lifecycle node.
A response that races a `deactivate()` on another thread may still be sent, which is safe because the handle keeps the service alive during the send.

The warnings read `Dropped the response of service '<resolved name>', the service no longer exists` and `Dropped the request of service '<resolved name>', no response was sent`.
For a lifecycle node, a deferred service follows these rules:

- A request that is pending when the node deactivates gets no response, and its caller sees a timeout.
- The node logs one warning for that request, naming the service, when its handler answers or gives up, and keeps running.
- `handle_deactivate` runs while the service still exists, so a node that tracks its pending requests can answer them there.
- A client stays usable for a call made while the node was active, so a backend reply that arrives after deactivation still reaches its callback.
- After reactivation the service answers new requests as before.
