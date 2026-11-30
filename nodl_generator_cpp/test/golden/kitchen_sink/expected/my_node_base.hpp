// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#pragma once

#include <memory>
#include <mutex>

#include <example_interfaces/action/fibonacci.hpp>
#include <geometry_msgs/msg/twist.hpp>
#include <nav2_msgs/action/navigate_to_pose.hpp>
#include <rclcpp/rclcpp.hpp>
#include <rclcpp_action/rclcpp_action.hpp>
#include <std_msgs/msg/string.hpp>
#include <std_srvs/srv/set_bool.hpp>
#include <std_srvs/srv/trigger.hpp>
#include "my_node_base_parameters.hpp"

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

  // --- Subscription callbacks ---
  virtual void on_cmd_vel(geometry_msgs::msg::Twist::ConstSharedPtr msg) = 0;

  // --- Service server callbacks ---
  virtual void on_trigger(std_srvs::srv::Trigger::Request::SharedPtr request, std_srvs::srv::Trigger::Response::SharedPtr response) = 0;

  // --- Action server callbacks ---
  virtual rclcpp_action::GoalResponse on_fibonacci_goal(const rclcpp_action::GoalUUID & uuid, std::shared_ptr<const example_interfaces::action::Fibonacci::Goal> goal) = 0;
  virtual rclcpp_action::CancelResponse on_fibonacci_cancel(std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) = 0;
  /// @brief Called when a goal is accepted.  Do not block in this callback;
  /// doing so prevents cancel requests from being processed.  Detach a thread
  /// for long-running work, e.g.:
  ///   std::thread{[goal_handle]() { /* execute */ }}.detach();
  virtual void on_fibonacci_accepted(std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) = 0;

  // --- Service clients ---
  rclcpp::Client<std_srvs::srv::SetBool>::SharedPtr cli_set_bool_;

  // --- Action clients ---
  rclcpp_action::Client<nav2_msgs::action::NavigateToPose>::SharedPtr action_cli_navigate_;

private:

  // --- Parameter snapshot ---
  mutable std::mutex params_mutex_;
  std::shared_ptr<const my_node_base::Params> params_;

  // --- Subscriptions ---
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr sub_cmd_vel_;

  // --- Service servers ---
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr srv_trigger_;

  // --- Action servers ---
  rclcpp_action::Server<example_interfaces::action::Fibonacci>::SharedPtr action_srv_fibonacci_;
};
