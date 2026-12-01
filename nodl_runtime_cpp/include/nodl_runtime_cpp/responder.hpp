// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <atomic>
#include <functional>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>

#include "rclcpp/logger.hpp"
#include "rclcpp/logging.hpp"
#include "rclcpp/service.hpp"
#include "rmw/types.h"

namespace nodl_runtime_cpp
{

/// A copyable handle that sends the response to one service request, from any thread and after the service callback returned.
/**
 * Copies share one state, so a copy can go into a `std::function`, such as the callback of a client call.
 * `send_response` sends once across all copies.
 * The handle holds the service weakly and does not keep it alive.
 * A handle with a `closed` function, such as `LifecycleNode::closed_after_now()`, also drops its response once that function returns true.
 * A response that races a `deactivate()` on another thread may still be sent.
 *
 * \tparam ServiceT Type of the service, such as `example_interfaces::srv::AddTwoInts`.
 */
template <typename ServiceT>
class Responder
{
public:
  using Response = typename ServiceT::Response;

  /// Create the handle for the request that arrived with `header` at `service`.
  /**
   * \param service The service that received the request, which names the service in log messages.
   * \param header The header of the request.
   * \param logger Logger for the warnings of this handle.
   * \param closed Returns true once responses must be dropped, and must be callable from any thread.
   */
  Responder(
    const std::shared_ptr<rclcpp::Service<ServiceT>> & service,
    const rmw_request_id_t & header,
    const rclcpp::Logger & logger,
    std::function<bool()> closed = nullptr)
  : state_(std::make_shared<State>(service, header, logger, std::move(closed)))
  {}

  /// Send the response to the caller of the request.
  /**
   * When the service no longer exists or the handle is closed, the response is dropped and a warning names the service.
   * The send can block the calling thread until the caller's reader matches,
   * up to about 100 ms with Cyclone DDS and `max_blocking_time` with Fast DDS.
   *
   * Safe to call from any thread.
   *
   * \param response The response to send, which is copied because rclcpp takes a mutable reference.
   * \throws std::logic_error When this handle or one of its copies already sent a response.
   */
  void send_response(const Response & response) const
  {
    if (state_->answered.exchange(true)) {
      throw std::logic_error("The request to service '" + state_->service_name + "' was already answered");
    }
    // The strong reference keeps the service alive for the whole send.
    const auto service = (state_->closed && state_->closed()) ? nullptr : state_->service.lock();
    if (service) {
      auto copy = response;
      service->send_response(state_->header, copy);
    } else {
      RCLCPP_WARN(
        state_->logger,
        "Dropped the response of service '%s', the service no longer exists",
        state_->service_name.c_str());
    }
  }

private:
  /// State shared by all copies, whose destruction means the last copy is gone.
  struct State
  {
    State(
      const std::shared_ptr<rclcpp::Service<ServiceT>> & service,
      const rmw_request_id_t & header,
      const rclcpp::Logger & logger,
      std::function<bool()> closed)
    : service(service)
    , service_name(service->get_service_name())
    , header(header)
    , logger(logger)
    , closed(std::move(closed))
    {}

    ~State()
    {
      if (!answered.load()) {
        RCLCPP_WARN(logger, "Dropped the request of service '%s', no response was sent", service_name.c_str());
      }
    }

    const std::weak_ptr<rclcpp::Service<ServiceT>> service;
    const std::string service_name;
    rmw_request_id_t header;
    const rclcpp::Logger logger;
    const std::function<bool()> closed;
    std::atomic<bool> answered{false};
  };

  std::shared_ptr<State> state_;
};

}  // namespace nodl_runtime_cpp
