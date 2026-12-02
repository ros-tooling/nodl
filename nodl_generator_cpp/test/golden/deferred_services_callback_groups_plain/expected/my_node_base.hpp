// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#pragma once

#include <memory>

#include <nodl_runtime_cpp/responder.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_srvs/srv/trigger.hpp>

class MyNodeBase : public rclcpp::Node
{
public:
  explicit MyNodeBase(const rclcpp::NodeOptions & options = rclcpp::NodeOptions{});

  virtual ~MyNodeBase() = default;

private:

  // Declared first so the groups exist before any endpoint that uses them and outlive all of them.
  rclcpp::CallbackGroup::SharedPtr nodl_callback_group_replies_;

protected:

  // --- Service server callbacks ---
  virtual void on_slow(std_srvs::srv::Trigger::Request::SharedPtr request, nodl_runtime_cpp::Responder<std_srvs::srv::Trigger> responder) = 0;

private:

  // --- Service servers ---
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr srv_slow_;
};
