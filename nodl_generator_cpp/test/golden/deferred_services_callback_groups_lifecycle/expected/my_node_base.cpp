// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_node_base.hpp"
#include <rclcpp/version.h>

MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: nodl_runtime_cpp::LifecycleNode("my_node", options)
, nodl_callback_group_replies_(this->create_callback_group(rclcpp::CallbackGroupType::Reentrant))
, srv_slow_(*this, [this] {
    return this->create_service<std_srvs::srv::Trigger>(
      "slow",
      [this](
        std::shared_ptr<rclcpp::Service<std_srvs::srv::Trigger>> service,
        std::shared_ptr<rmw_request_id_t> header,
        std_srvs::srv::Trigger::Request::SharedPtr req) {
        this->on_slow(
          req,
          nodl_runtime_cpp::Responder<std_srvs::srv::Trigger>(service, *header, this->get_logger(), this->closed_after_now()));
      },
#if RCLCPP_VERSION_GTE(28, 0, 0)
      rclcpp::ServicesQoS(),
#else
      rmw_qos_profile_services_default,
#endif
      nodl_callback_group_replies_);
  })
{}
