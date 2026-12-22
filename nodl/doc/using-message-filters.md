# Using message filters with generated C++ subscriptions

Keep the subscriptions in the NoDL description and connect them to `message_filters` in the handwritten subclass.
For example, use `ExactTime` to process an occupancy grid and a point cloud when their `header.stamp` values match.

Declare both subscriptions in the `.nodl.yaml` file, with QoS compatible with the publishers:

```yaml
nodl_version: 2

include:
  - ref: nodl://nodl_common_interfaces/node

subscriptions:
  - name: input_occupancy_grid_map
    type: nav_msgs/msg/OccupancyGrid
    qos:
      history: KEEP_LAST
      depth: 5
      reliability: RELIABLE
  - name: input_pointcloud
    type: sensor_msgs/msg/PointCloud2
    qos:
      history: KEEP_LAST
      depth: 5
      reliability: BEST_EFFORT
```

Generate `grid_cloud_base` with `nodl_generate_cpp`, replacing `my_package` in the include below with your package name.
Add `message_filters` as a package dependency and link it to the handwritten node target.
In the subclass, give each subscription a `PassThrough` filter and connect both filters to the synchronizer.

```cpp
#include "my_package/grid_cloud_base.hpp"
#include "message_filters/pass_through.hpp"
#include "message_filters/sync_policies/exact_time.hpp"
#include "message_filters/synchronizer.hpp"

class GridCloud : public GridCloudBase
{
  using OccupancyGrid = nav_msgs::msg::OccupancyGrid;
  using PointCloud2 = sensor_msgs::msg::PointCloud2;
  using Policy = message_filters::sync_policies::ExactTime<OccupancyGrid, PointCloud2>;

public:
  explicit GridCloud(const rclcpp::NodeOptions & options)
  : GridCloudBase(options)
  {
    sync.registerCallback(&GridCloud::sync_callback, this);
  }

private:
  void on_input_occupancy_grid_map(OccupancyGrid::ConstSharedPtr msg) override
  {
    grid_input.add(msg);
  }

  void on_input_pointcloud(PointCloud2::ConstSharedPtr msg) override
  {
    cloud_input.add(msg);
  }

  void sync_callback(const OccupancyGrid::ConstSharedPtr &, const PointCloud2::ConstSharedPtr &)
  {
    // Process the matched grid and point cloud here.
  }

  message_filters::PassThrough<OccupancyGrid> grid_input;
  message_filters::PassThrough<PointCloud2> cloud_input;
  message_filters::Synchronizer<Policy> sync{Policy(5), grid_input, cloud_input};
};
```

The executor uses each subscription's callback group to determine when its callback can run.
The callback forwards the message to its filter with `add()`.
When the timestamps match, the synchronizer invokes `sync_callback` inside the subscription callback that completes the pair.
