// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_node_base.hpp"
#include <rclcpp/version.h>

MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: nodl_runtime_cpp::LifecycleNode("my_node", options)
, nodl_callback_group_clients_(this->create_callback_group(rclcpp::CallbackGroupType::MutuallyExclusive))
, nodl_callback_group_servers_(this->create_callback_group(rclcpp::CallbackGroupType::Reentrant))
, cli_set_bool_(*this, this->create_client<std_srvs::srv::SetBool>("set_bool",
#if RCLCPP_VERSION_GTE(28, 0, 0)
    rclcpp::ServicesQoS(),
#else
    rmw_qos_profile_services_default,
#endif
    nodl_callback_group_clients_))
, cli_unassigned_client_(*this, this->create_client<std_srvs::srv::Trigger>("unassigned_client"))
, action_cli_navigate_(*this, rclcpp_action::create_client<nav2_msgs::action::NavigateToPose>(this, "navigate", nodl_callback_group_clients_))
, sub_work_(*this, [this] {
    rclcpp::SubscriptionOptions subscription_options;
    subscription_options.callback_group = nodl_callback_group_servers_;
    return this->create_subscription<std_msgs::msg::Empty>(
      "work",
      rclcpp::QoS(10).reliable(),
      [this](std_msgs::msg::Empty::ConstSharedPtr msg) {
        this->on_work(msg);
      }, subscription_options);
  })
, sub_unassigned_(*this, [this] {
    return this->create_subscription<std_msgs::msg::Empty>(
      "unassigned",
      rclcpp::QoS(10).reliable(),
      [this](std_msgs::msg::Empty::ConstSharedPtr msg) {
        this->on_unassigned(msg);
      });
  })
, srv_status_(*this, [this] {
    return this->create_service<std_srvs::srv::Trigger>(
      "status",
      [this](std_srvs::srv::Trigger::Request::SharedPtr req, std_srvs::srv::Trigger::Response::SharedPtr res) {
        this->on_status(req, res);
      },
#if RCLCPP_VERSION_GTE(28, 0, 0)
      rclcpp::ServicesQoS(),
#else
      rmw_qos_profile_services_default,
#endif
      nodl_callback_group_servers_);
  })
{

  // Create action servers
  action_srv_fibonacci_ = rclcpp_action::create_server<example_interfaces::action::Fibonacci>(
    this,
    "fibonacci",
    [this](const rclcpp_action::GoalUUID & uuid, std::shared_ptr<const example_interfaces::action::Fibonacci::Goal> goal) {
      return this->on_fibonacci_goal(uuid, goal);
    },
    [this](std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) {
      return this->on_fibonacci_cancel(goal_handle);
    },
    [this](std::shared_ptr<rclcpp_action::ServerGoalHandle<example_interfaces::action::Fibonacci>> goal_handle) {
      this->on_fibonacci_accepted(goal_handle);
    },
    rcl_action_server_get_default_options(),
    nodl_callback_group_servers_);
}
