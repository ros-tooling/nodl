// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#pragma once

#include <memory>
#include <mutex>

#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/string.hpp>
#include "my_node_base_parameters.hpp"

namespace my_pkg::nodes
{
class MyNodeBase : public rclcpp::Node
{
public:
  explicit MyNodeBase(const rclcpp::NodeOptions & options = rclcpp::NodeOptions{});

  virtual ~MyNodeBase() = default;

protected:

  // --- Parameters ---
  my_node_base::ParamListener param_listener_;

  /// @brief The current parameter values, as an immutable snapshot.
  ///
  /// Every parameter update publishes a new snapshot, and a snapshot taken earlier never changes.
  /// Safe to call from any callback group and any executor thread.
  /// Bind the result once, `const auto p = params();`, to read several fields from one version.
  /// @return The latest snapshot, never null.
  std::shared_ptr<const my_node_base::Params> params() const
  {
    const std::lock_guard<std::mutex> lock(params_mutex_);
    return params_;
  }

  /// @brief Called after a parameter update, with the new values.
  ///
  /// The default does nothing, and it is not called for the initial values.
  /// It runs for a change to any parameter of the node, on the thread that set it, and holds no lock.
  /// It cannot reject the change, so validate in the parameter's NoDL `validation`.
  /// Do not set parameters from it.
  /// An exception propagates to the caller that set the parameter.
  /// `params` is valid for the call, so copy it or call `params()` to keep the values.
  /// @param params The values after the update.
  virtual void handle_parameter_update(const my_node_base::Params & params)
  {
    (void)params;
  }

  // --- Publishers ---
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr pub_status_;

private:

  // --- Parameter snapshot ---
  mutable std::mutex params_mutex_;
  std::shared_ptr<const my_node_base::Params> params_;
};

}  // namespace my_pkg::nodes
