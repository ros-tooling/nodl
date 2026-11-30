// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_node_base.hpp"

MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: nodl_runtime_cpp::LifecycleNode("my_node", options)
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
      const auto state = this->get_current_state().id();
      if (lifecycle_msgs::msg::State::PRIMARY_STATE_INACTIVE != state &&
        lifecycle_msgs::msg::State::PRIMARY_STATE_ACTIVE != state)
      {
        return;
      }
      this->handle_parameter_update(updated);
    });
}
