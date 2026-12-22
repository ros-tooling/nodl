# Synchronizing subscriptions with message filters

Messages from different topics can arrive at different times.
Use `message_filters` to match them by timestamp and process them together in one callback.

This example pairs a point cloud with an occupancy grid from the same sensor scan.
Declare both subscriptions in NoDL:

```yaml
nodl_version: 2

include:
  - ref: nodl://nodl_common_interfaces/node

subscriptions:
  - name: input_occupancy_grid_map
    type: nav_msgs/msg/OccupancyGrid
    qos: {history: KEEP_LAST, depth: 5, reliability: RELIABLE}
  - name: input_pointcloud
    type: sensor_msgs/msg/PointCloud2
    qos: {history: KEEP_LAST, depth: 5, reliability: BEST_EFFORT}
```

Generate `grid_cloud_base` in `my_package` with `nodl_generate_cpp` and link the C++ node against `message_filters`.
In the handwritten subclass, forward each message to a `PassThrough` filter:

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

Each subscription's callback group controls when the executor can run its callback.
When the `header.stamp` values match, the `ExactTime` synchronizer calls `sync_callback` inside the subscription callback that completes the pair.
