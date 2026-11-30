// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_node_base.hpp"

namespace my_pkg::nodes
{
MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: rclcpp::Node("my_node", options)
, param_listener_(this->get_node_parameters_interface(), this->get_logger())
{
  params_ = std::make_shared<const my_node_base::Params>(param_listener_.get_params());
  param_listener_.setUserCallback(
    [this](const my_node_base::Params & updated) {
      auto next = std::make_shared<const my_node_base::Params>(updated);
      {
        const std::lock_guard<std::mutex> lock(params_mutex_);
        params_.swap(next);
      }
      this->handle_parameter_update(updated);
    });

  // Create publishers
  pub_status_ = this->create_publisher<std_msgs::msg::String>("status", rclcpp::QoS(10).reliable());
}

}  // namespace my_pkg::nodes
