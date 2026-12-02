# nodl_tutorial_services_without_blocking

Generated nodes that call a service from inside a service handler and a timer without blocking an executor thread.
The guide [Calling services without blocking](../../../nodl/doc/calling-services-without-blocking.md) walks through them.

| Executable | Node | What it does |
|---|---|---|
| `backend_py` | `backend_py` | Serves `/backend/add_two_ints`. |
| `frontend_py` | `frontend_py` | A lifecycle node that serves `~/add_two_ints` by awaiting the backend, and calls the backend from a timer. |

Build and test with `colcon build --packages-up-to nodl_tutorial_services_without_blocking`, then `colcon test --packages-select nodl_tutorial_services_without_blocking`.
Run the nodes with `ros2 run nodl_tutorial_services_without_blocking backend_py` and `frontend_py`, then call `ros2 service call /frontend_py/add_two_ints example_interfaces/srv/AddTwoInts '{a: 2, b: 3}'`.
