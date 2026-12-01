// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_node_base.hpp"

MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: nodl_runtime_cpp::LifecycleNode("my_node", options)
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
      });
  })
, srv_fast_(*this, [this] {
    return this->create_service<std_srvs::srv::Trigger>(
      "fast",
      [this](std_srvs::srv::Trigger::Request::SharedPtr req, std_srvs::srv::Trigger::Response::SharedPtr res) {
        this->on_fast(req, res);
      });
  })
{}
