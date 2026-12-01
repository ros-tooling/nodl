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

protected:

  // --- Service server callbacks ---
  virtual void on_slow(std_srvs::srv::Trigger::Request::SharedPtr request, nodl_runtime_cpp::Responder<std_srvs::srv::Trigger> responder) = 0;
  virtual void on_fast(std_srvs::srv::Trigger::Request::SharedPtr request, std_srvs::srv::Trigger::Response::SharedPtr response) = 0;

private:

  // --- Service servers ---
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr srv_slow_;
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr srv_fast_;
};
