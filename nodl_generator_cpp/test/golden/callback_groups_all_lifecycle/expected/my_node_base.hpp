// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#pragma once

#include <memory>

#include <example_interfaces/action/fibonacci.hpp>
#include <nav2_msgs/action/navigate_to_pose.hpp>
#include <nodl_runtime_cpp/gated.hpp>
#include <nodl_runtime_cpp/lifecycle_node.hpp>
#include <nodl_runtime_cpp/managed.hpp>
#include <rclcpp_action/rclcpp_action.hpp>
#include <std_msgs/msg/empty.hpp>
#include <std_srvs/srv/set_bool.hpp>
#include <std_srvs/srv/trigger.hpp>

class MyNodeBase : public nodl_runtime_cpp::LifecycleNode
{
public:
  explicit MyNodeBase(const rclcpp::NodeOptions & options = rclcpp::NodeOptions{});

  virtual ~MyNodeBase() = default;

private:

  // Declared first so the groups exist before any endpoint that uses them and outlive all of them.
  rclcpp::CallbackGroup::SharedPtr nodl_callback_group_clients_;
  rclcpp::CallbackGroup::SharedPtr nodl_callback_group_servers_;

protected:

  // --- Subscription callbacks ---
  virtual void on_work(std_msgs::msg::Empty::ConstSharedPtr msg) = 0;
  virtual void on_unassigned(std_msgs::msg::Empty::ConstSharedPtr msg) = 0;

  // --- Service server callbacks ---
  virtual void on_status(std_srvs::srv::Trigger::Request::SharedPtr request, std_srvs::srv::Trigger::Response::SharedPtr response) = 0;

  // --- Action server callbacks ---
  virtual rclcpp_action::GoalResponse on_fibonacci_goal(const rclcpp_action::GoalUUID & uuid, std::shared_ptr<const example_interfaces::action::Fibonacci::Goal> goal) = 0;
  virtual rclcpp_action::CancelResponse on_fibonacci_cancel(std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) = 0;
  /// @brief Called when a goal is accepted.  Do not block in this callback;
  /// doing so prevents cancel requests from being processed.  Detach a thread
  /// for long-running work, e.g.:
  ///   std::thread{[goal_handle]() { /* execute */ }}.detach();
  virtual void on_fibonacci_accepted(std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) = 0;

  // --- Service clients ---
  nodl_runtime_cpp::Gated<rclcpp::Client<std_srvs::srv::SetBool>> cli_set_bool_;
  nodl_runtime_cpp::Gated<rclcpp::Client<std_srvs::srv::Trigger>> cli_unassigned_client_;

  // --- Action clients ---
  nodl_runtime_cpp::Gated<rclcpp_action::Client<nav2_msgs::action::NavigateToPose>> action_cli_navigate_;

private:

  // --- Subscriptions ---
  nodl_runtime_cpp::Managed<rclcpp::Subscription<std_msgs::msg::Empty>> sub_work_;
  nodl_runtime_cpp::Managed<rclcpp::Subscription<std_msgs::msg::Empty>> sub_unassigned_;

  // --- Service servers ---
  nodl_runtime_cpp::Managed<rclcpp::Service<std_srvs::srv::Trigger>> srv_status_;

  // --- Action servers ---
  rclcpp_action::Server<example_interfaces::action::Fibonacci>::SharedPtr action_srv_fibonacci_;
};
