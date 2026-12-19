// Vendored from rammp-drive (components/pace_racer_sim/include/pace_racer_sim/board_emulator.hpp,
// rammp-drive c1110bb): keep it in step with that file, which has the tests. To move to a
// fetched copy (RammsRtps ThirdParty) once rammp-drive is published.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>

#include "messages/motor_message.hpp"

namespace rammp::sim {

/**
 * @brief A PACE RACER motor board's behaviour on the network, without its motor:
 *        the state machine, limits, watchdog and faults of
 *        rammp-rtps docs/RACER-MOTOR-API.md, for a simulator to put in front of
 *        a simulated wheel.
 *
 * The simulator owns the wheel. Each board tick (the board's is 10 ms) it asks
 * update() what to drive the wheel with (a Drive: Hi-Z, a velocity, a hold, a
 * torque or a position) and gives it the wheel's measured angle and speed;
 * on_command() takes each MotorCommand as it arrives; state() builds the
 * MotorState to publish (20 Hz).
 *
 * Plain C++20 on rammp-rtps's motor_message.hpp only, so it builds in Unreal
 * (RAMMS), on a PC and on an ESP32 alike. Not thread-safe: call it from one
 * thread, or under the caller's lock.
 */
class BoardEmulator {
public:
  /// @brief The board's profile: its compile-time ceilings (0 = none).
  struct Config {
    rammp::AxisId axis{rammp::AxisId::DRIVE_LEFT};
    float torque_ceiling_nm{34.0f};    ///< hub20: 22 A x 1.56 N.m/A
    float vel_ceiling_radps{18.8f};    ///< hub20: 180 rpm
    float accel_ceiling_radps2{0.0f};  ///< hub20: none
    float safe_stop_accel_radps2{20.944f}; ///< 200 rpm/s when the command's accel_limit is 0
    float hold_enter_radps{0.2094f};   ///< SAFE_STOPPING -> HOLDING below 2 rpm
    float hold_torque_fraction{0.5f};  ///< HOLD's reduced torque cap, of the limit in force
    double watchdog_s{0.2};            ///< no command this long: the safe-stop path
    float kt_nm_per_a{1.56f};          ///< for iq from torque
    float vbus_v{24.0f};               ///< reported bus voltage (vbus_measured = 0)
    uint32_t fw_version{(0u << 24) | (1u << 16) | 0u}; ///< reported firmware, 0.1.0
  };

  /// @brief What to drive the wheel with, this tick.
  struct Drive {
    enum class Kind : uint8_t {
      HI_Z,     ///< bridge off: the wheel is free
      VELOCITY, ///< track `velocity` (already ramped), torque under `torque_limit`
      HOLD,     ///< hold `position`, torque under `torque_limit`
      TORQUE,   ///< apply `torque`
      POSITION, ///< track `position`, speed under `vel_limit`
    };
    Kind kind{Kind::HI_Z};
    float velocity{0.0f};     ///< rad/s (VELOCITY)
    float position{0.0f};     ///< rad (HOLD, POSITION)
    float torque{0.0f};       ///< N.m (TORQUE)
    float torque_limit{0.0f}; ///< N.m, the cap in force (0 = none)
    float vel_limit{0.0f};    ///< rad/s, the cap in force (0 = none)
  };

  explicit BoardEmulator(const Config &config)
      : config_(config) {}

  /// @brief The configuration.
  const Config &config() const { return config_; }

  /**
   * @brief Take a MotorCommand for this axis.
   * @param c The command.
   * @param now_s When it arrived (the simulator's clock, seconds).
   */
  void on_command(const rammp::MotorCommand &c, double now_s) {
    command_ = c;
    last_command_s_ = now_s;
    // A NEW clear counter clears a latched fault into DISARMED, and is acked
    // either way; the board starts at ack 0, so a first command's counter is new.
    if (c.clear_fault_req_id != clear_fault_ack_) {
      clear_fault_ack_ = c.clear_fault_req_id;
      if (state_ == rammp::BoardState::FAULT) {
        enter(rammp::BoardState::DISARMED);
        fault_ = rammp::FaultCode::NONE;
      }
    }
  }

  /**
   * @brief Latch a fault (a simulated over-current, a blocked wheel...). The
   *        board coasts until it is cleared; WATCHDOG holds instead.
   */
  void inject_fault(rammp::FaultCode fault) {
    if (fault == rammp::FaultCode::NONE) {
      return;
    }
    hold_while_faulted_ = fault == rammp::FaultCode::WATCHDOG;
    fault_ = fault;
    enter(rammp::BoardState::FAULT);
  }

  /**
   * @brief One board tick: converge to the requested state, run the mode.
   * @param now_s Now (the simulator's clock).
   * @param dt Seconds since the last tick.
   * @param position The wheel's angle, rad (multiturn, from this board's boot).
   * @param velocity The wheel's speed, rad/s.
   * @return What to drive the wheel with until the next tick.
   */
  Drive update(double now_s, float dt, float position, float velocity) {
    using RS = rammp::RequestedState;
    using BS = rammp::BoardState;
    uptime_s_ += std::max(0.0, static_cast<double>(dt));
    const bool commanded = command_.has_value();
    const bool silent = !commanded || now_s - last_command_s_ > config_.watchdog_s;
    const RS request = commanded ? command_->requested_state : RS::DISARMED;

    // ESTOP: Hi-Z now and while requested; only a DISARMED request releases it.
    if (commanded && !silent && request == RS::ESTOP) {
      estop_ = true;
    }
    if (estop_) {
      if (commanded && !silent && request == RS::DISARMED) {
        estop_ = false;
      }
      if (state_ != BS::FAULT) {
        enter(BS::DISARMED);
      }
      return hi_z();
    }

    switch (state_) {
    case BS::DISARMED:
      if (!silent && request == RS::ARMED) {
        arm(velocity, position);
      }
      break;
    case BS::ARMED:
      if (silent) {
        start_safe_stop(velocity, true);
      } else if (request == RS::DISARMED) {
        enter(BS::DISARMED);
      } else if (request == RS::SAFE_STOP) {
        start_safe_stop(velocity, false);
      }
      break;
    case BS::SAFE_STOPPING:
      if (!silent && request == RS::DISARMED) {
        enter(BS::DISARMED);
      } else if (silent) {
        watchdog_stop_ = true;
      }
      break;
    case BS::HOLDING:
      if (silent) {
        hold_while_faulted_ = true;
        fault_ = rammp::FaultCode::WATCHDOG;
        enter(BS::FAULT);
      } else if (request == RS::DISARMED) {
        enter(BS::DISARMED);
      } else if (request == RS::ARMED) {
        arm(velocity, position);
      }
      break;
    case BS::FAULT:
      break;
    }

    limits_ = effective_limits();
    switch (state_) {
    case BS::DISARMED:
      return hi_z();
    case BS::FAULT:
      return hold_while_faulted_ ? hold() : hi_z();
    case BS::HOLDING:
      return hold();
    case BS::SAFE_STOPPING: {
      const float accel = limits_.accel > 0.0f ? limits_.accel : config_.safe_stop_accel_radps2;
      ramp_ = toward(ramp_, 0.0f, accel * dt);
      if (ramp_ == 0.0f && std::abs(velocity) < config_.hold_enter_radps) {
        hold_position_ = position;
        if (watchdog_stop_) {
          hold_while_faulted_ = true;
          fault_ = rammp::FaultCode::WATCHDOG;
          enter(BS::FAULT);
        } else {
          enter(BS::HOLDING);
        }
        return hold();
      }
      return {Drive::Kind::VELOCITY, ramp_, 0.0f, 0.0f, limits_.torque, limits_.vel};
    }
    case BS::ARMED:
      return run_mode(dt, position, velocity);
    }
    return hi_z();
  }

  /**
   * @brief The MotorState to publish now.
   * @param now_s Now (the simulator's clock).
   * @param position The wheel's angle, rad.
   * @param velocity The wheel's speed, rad/s.
   * @param torque The torque the wheel's motor is producing, N.m.
   */
  rammp::MotorState state(double now_s, float position, float velocity, float torque) {
    rammp::MotorState s{};
    s.api_version = RAMMP_MOTOR_API_VERSION;
    s.axis_id = config_.axis;
    s.seq = ++state_seq_;
    s.last_cmd_seq = command_ ? command_->seq : 0;
    s.state = state_;
    s.mode = state_ == rammp::BoardState::ARMED && command_ ? command_->mode
                                                            : rammp::ControlMode::COAST;
    s.fault_code = state_ == rammp::BoardState::FAULT ? fault_ : rammp::FaultCode::NONE;
    s.clear_fault_ack = clear_fault_ack_;
    s.vbus_measured = 0;
    s.tuning_ack = 0;
    const double age_ms = command_ ? (now_s - last_command_s_) * 1000.0 : 65535.0;
    s.cmd_age_ms = static_cast<uint16_t>(std::clamp(age_ms, 0.0, 65535.0));
    s.drv_status = 0;
    s.uptime_ms = static_cast<uint32_t>(static_cast<uint64_t>(uptime_s_ * 1000.0) & 0xffffffffu);
    s.fw_version = config_.fw_version;
    s.position = position;
    s.velocity = velocity;
    s.torque_est = torque;
    s.iq = config_.kt_nm_per_a > 0.0f ? torque / config_.kt_nm_per_a : 0.0f;
    s.id = 0.0f;
    s.vbus = config_.vbus_v;
    s.ibus_est = 0.0f;
    s.torque_limit_eff = limits_.torque;
    s.vel_limit_eff = limits_.vel;
    s.accel_limit_eff = limits_.accel;
    s.temps = {30.0f, 30.0f, 30.0f, 30.0f};
    return s;
  }

  /// @brief The board's state.
  rammp::BoardState board_state() const { return state_; }

  /// @brief The latched fault (NONE unless in FAULT).
  rammp::FaultCode fault() const {
    return state_ == rammp::BoardState::FAULT ? fault_ : rammp::FaultCode::NONE;
  }

  /// @brief Restart the board: DISARMED, uptime 0, nothing received.
  void reboot() { *this = BoardEmulator(config_); }

protected:
  struct Limits {
    float torque{0.0f};
    float vel{0.0f};
    float accel{0.0f};
  };

  static float clamp_limit(float requested, float ceiling) {
    requested = std::isfinite(requested) ? std::abs(requested) : 0.0f;
    if (requested == 0.0f) {
      return ceiling;
    }
    return ceiling > 0.0f ? std::min(requested, ceiling) : requested;
  }

  Limits effective_limits() const {
    if (!command_) {
      return {config_.torque_ceiling_nm, config_.vel_ceiling_radps, config_.accel_ceiling_radps2};
    }
    return {clamp_limit(command_->torque_limit, config_.torque_ceiling_nm),
            clamp_limit(command_->vel_limit, config_.vel_ceiling_radps),
            clamp_limit(command_->accel_limit, config_.accel_ceiling_radps2)};
  }

  static float toward(float from, float to, float step) {
    if (!(step > 0.0f)) {
      return to;
    }
    return from + std::clamp(to - from, -step, step);
  }

  static float clamp_abs(float v, float limit) {
    if (!std::isfinite(v)) {
      return 0.0f;
    }
    return limit > 0.0f ? std::clamp(v, -limit, limit) : v;
  }

  void enter(rammp::BoardState s) {
    state_ = s;
    if (s != rammp::BoardState::SAFE_STOPPING) {
      watchdog_stop_ = false;
    }
    if (s != rammp::BoardState::FAULT) {
      hold_while_faulted_ = false;
    }
  }

  void arm(float velocity, float position) {
    enter(rammp::BoardState::ARMED);
    ramp_ = velocity; // bumpless: the ramp starts where the wheel is
    hold_position_ = position;
    mode_ = std::nullopt;
  }

  void start_safe_stop(float velocity, bool watchdog) {
    enter(rammp::BoardState::SAFE_STOPPING);
    watchdog_stop_ = watchdog;
    if (!(mode_ == rammp::ControlMode::VELOCITY)) {
      ramp_ = velocity;
    }
  }

  Drive hi_z() const { return {}; }

  Drive hold() const {
    return {Drive::Kind::HOLD, 0.0f, hold_position_, 0.0f,
            limits_.torque * config_.hold_torque_fraction, limits_.vel};
  }

  Drive run_mode(float dt, float position, float velocity) {
    const rammp::ControlMode mode = command_->mode;
    if (mode != mode_) {
      // a mode change takes effect at once, the controllers reset
      ramp_ = velocity;
      hold_position_ = position;
      mode_ = mode;
    }
    switch (mode) {
    case rammp::ControlMode::VELOCITY: {
      const float target = clamp_abs(command_->velocity, limits_.vel);
      ramp_ = limits_.accel > 0.0f ? toward(ramp_, target, limits_.accel * dt) : target;
      return {Drive::Kind::VELOCITY, ramp_, 0.0f, 0.0f, limits_.torque, limits_.vel};
    }
    case rammp::ControlMode::TORQUE:
      return {Drive::Kind::TORQUE, 0.0f, 0.0f, clamp_abs(command_->torque, limits_.torque),
              limits_.torque, limits_.vel};
    case rammp::ControlMode::POSITION:
      return {Drive::Kind::POSITION, 0.0f,
              std::isfinite(command_->position) ? command_->position : position, 0.0f,
              limits_.torque, limits_.vel};
    case rammp::ControlMode::HOLD:
      return hold();
    case rammp::ControlMode::COAST:
    default:
      return hi_z();
    }
  }

  Config config_;
  rammp::BoardState state_{rammp::BoardState::DISARMED};
  rammp::FaultCode fault_{rammp::FaultCode::NONE};
  std::optional<rammp::MotorCommand> command_;
  std::optional<rammp::ControlMode> mode_;
  double last_command_s_{0.0};
  double uptime_s_{0.0};
  uint8_t clear_fault_ack_{0};
  uint8_t state_seq_{0};
  bool estop_{false};
  bool watchdog_stop_{false};
  bool hold_while_faulted_{false};
  float ramp_{0.0f};
  float hold_position_{0.0f};
  Limits limits_{};
};

/**
 * @brief A simple wheel for the emulator to drive, where there is no physics
 *        engine (a PC bench, tests): a speed loop with a time constant, a stiff
 *        hold, and rolling resistance when free.
 */
struct SimpleWheel {
  float time_constant_s{0.08f}; ///< the speed loop's response
  float coast_decay_per_s{1.5f}; ///< free wheel: speed falls by this fraction per second
  float position{0.0f};          ///< rad
  float velocity{0.0f};          ///< rad/s
  float torque{0.0f};            ///< N.m, a rough figure for the report

  /// @brief Advance by dt under the board's drive.
  void step(const BoardEmulator::Drive &d, float dt) {
    using K = BoardEmulator::Drive::Kind;
    float target = velocity;
    switch (d.kind) {
    case K::VELOCITY:
      target = d.velocity;
      break;
    case K::HOLD:
    case K::POSITION:
      target = std::clamp((d.position - position) * 10.0f, -std::max(d.vel_limit, 1.0f),
                          std::max(d.vel_limit, 1.0f));
      break;
    case K::TORQUE:
      target = velocity + d.torque * dt; // unit inertia
      break;
    case K::HI_Z:
      velocity *= std::max(0.0f, 1.0f - coast_decay_per_s * dt);
      torque = 0.0f;
      position += velocity * dt;
      return;
    }
    const float a = time_constant_s > 0.0f ? std::min(1.0f, dt / time_constant_s) : 1.0f;
    const float dv = (target - velocity) * a;
    torque = dt > 0.0f ? dv / dt : 0.0f;
    velocity += dv;
    position += velocity * dt;
  }
};

} // namespace rammp::sim
