# Calling services without blocking

A callback must not block waiting for something that another callback of the same executor produces, such as the reply to a service call.
This page covers the most common case, a callback that needs the answer of another service, such as a service handler that asks a backend.
It shows how a generated node does it, and what a lifecycle node does with a request that is still waiting when the node deactivates.
The example is a backend node that adds two integers, and a lifecycle frontend node that serves the same service by asking the backend.
A timer of the frontend also calls the backend and logs the result.
Both are built and run in CI.

## Why a callback must not wait

An executor runs a callback to completion on one of its threads.
Many results arrive as other callbacks of the same executor: the reply to a service call, the response and result of an action goal, a message on a subscription, or a future that a timer completes.
A callback that blocks until such a result arrives deadlocks on a single-threaded executor, because the only thread is the one that is blocked.
On a multi-threaded executor it works only while another thread is free and the callback group of the delivering callback lets it run, so it depends on the thread count and the group layout, and fails under load.
A callback that does not block instead returns control to the executor, which runs other callbacks, including the one that delivers the result, and finishes the work later.
Waiting on something outside the executor, such as a file or a worker thread, does not deadlock this way, but it still keeps the thread from running other callbacks.

## Lifecycle nodes

A lifecycle node destroys its service servers when it deactivates, and a handler that is still waiting then has no service to answer through.
These rules hold for a generated lifecycle node:

- A request that is pending when the node deactivates gets no response, and its caller sees a timeout.
- The node logs one warning for that request, naming the service, when its handler answers or gives up, and keeps running.
- `handle_deactivate` runs while the service still exists, so a node that tracks its pending requests can answer them there.
- A client stays usable for a call made while the node was active, so a backend reply that arrives after deactivation still reaches its callback.
- After reactivation the service answers new requests as before.

## Callers use a timeout

A request that the node drops on deactivation is never answered, and neither is one to a backend that is down.
A caller therefore never waits for a reply without a timeout, and treats a timeout as a failed call.

## Interface

The backend serves `/backend/add_two_ints`:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/nodl/backend.nodl.yaml
:language: yaml
```

The frontend serves `~/add_two_ints` and has a client of the backend service:

::::{tabs}
:::{group-tab} C++

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/nodl/frontend.nodl.yaml
:language: yaml
```

The C++ executables are `backend_cpp` and `frontend_cpp`, which run the nodes `backend` and `frontend`, so the frontend serves `/frontend/add_two_ints`.
`codegen.cpp.deferred_service_servers` lists the service servers whose handler answers later.
The generated handler of a listed service receives a `nodl_runtime_cpp::Responder` instead of a response, and an unlisted service keeps the `(request, response)` signature.
:::
:::{group-tab} Python

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/nodl/frontend.nodl.yaml
:language: yaml
```

The Python executables are `backend_py` and `frontend_py`, so the frontend serves `/frontend_py/add_two_ints`.
The `codegen.python.callback_groups` block puts the service and the client in one reentrant group, which the handler needs, as explained below.
:::
::::

## Implementation

::::{tabs}
:::{group-tab} C++
Start the call to the backend and return, and send the response from the callback of the call.
The `Responder` carries the request to answer, and the client callback keeps a copy of it:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/cpp/frontend.hpp
:language: cpp
:start-at: // The callback returns at once
:end-before: private:
```

A timer or a subscription callback chains a call the same way, and handles the reply in the callback of the call:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/cpp/frontend.hpp
:language: cpp
:start-at: // A timer chains a call
:end-before: nodl_runtime_cpp::Managed<rclcpp::TimerBase>
```

A `Responder` is a copyable handle, and its copies share one state:

- `send_response` sends once across all copies, from any thread. A second call throws `std::logic_error`.
- It holds the service weakly, so it does not keep a deactivated service alive.
  A response sent after the service is gone is dropped with a warning, such as `Dropped the response of service '/frontend/add_two_ints', the service no longer exists`.
- When the last copy is destroyed without a response, it logs a warning that names the service, such as `Dropped the request of service '/frontend/add_two_ints', no response was sent`.
- A send can block the calling thread until the caller's reader matches, up to about 100 ms with Cyclone DDS and `max_blocking_time` with Fast DDS.

The client of a lifecycle node is a `Gated` member, and `cli_<name>_.get()` is null while the node is inactive.
A handler that finds it null returns, and the `Responder` it drops logs `Dropped the request of service '/frontend/add_two_ints', no response was sent` instead of the warning above.
:::
:::{group-tab} Python
Define the service handler as `async def` and `await` the future that `call_async` returns.
The executor runs other callbacks while the handler is suspended, and sends the response when the handler returns:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/python/frontend.py
:language: python
:start-at: async def on_add_two_ints
:end-before: def handle_activate
```

A callback that is not a coroutine, such as a timer callback, chains the rest of its work onto the future with `add_done_callback`:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/python/frontend.py
:language: python
:start-at: def on_timer(self)
:end-at: The backend added
```

The handler holds its callback group from the moment it starts until it returns, including while it waits.
A client in the same mutually exclusive group, which includes the default group, never receives its reply, and the handler waits forever.
Put the service and every client its handler awaits in one reentrant group, as in the interface above, or in groups that do not contain each other's entities.
A synchronous handler has no such constraint, because it never waits.

An `async def` handler of a lifecycle node can answer after the node deactivates.
The runtime drops that response and logs the warning described above, so the node keeps spinning.
:::
::::

## Example

The package registers the nodes and tests that run the frontend on a single-threaded executor:
they check that the handler and the timer get the backend's answer.
The package README lists the commands.
