// Copyright (c) 2026 RAMMP. MIT License.

#include "RammsMotorBoards.h"

#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Ramms.h"
#include "RammsActuationBackend.h"
#include "RammsDifferentialDriveController.h"
#include "RammsDriveModeSelector.h"
#include "RammsMotorSpec.h"
#include "RammsRobotBaseComponent.h"

#if defined(RAMMS_RTPS_WITH_NATIVE) && RAMMS_RTPS_WITH_NATIVE && RAMMS_WITH_PACE_RACER_SIM
	#define RAMMS_WITH_MOTOR_BOARDS 1
	#include "pace_racer_sim/board_emulator.hpp"
#else
	#define RAMMS_WITH_MOTOR_BOARDS 0
#endif

#define LOCTEXT_NAMESPACE "RammsMotorBoards"

struct URammsMotorBoardsDriveMode::FRuntime
{
#if RAMMS_WITH_MOTOR_BOARDS
	/** The board, which can be told that its wheel is turned by something else. The emulator takes the angle it holds
	 *  and the speed it ramps from when it arms or changes mode, as a real board does, whose wheel nobody else drives.
	 *  Here another drive mode or a stop can have the wheel meanwhile, and a board given it back would otherwise turn it
	 *  all the way back to where it last held it. */
	struct FEmulator : rammp::sim::BoardEmulator
	{
		using BoardEmulator::BoardEmulator;
		void FollowWheel(float Position, float Velocity)
		{
			hold_position_ = Position;
			ramp_ = Velocity;
		}
	};
#endif

	struct FBoard
	{
		FRammsMotorBoard Spec;
#if RAMMS_WITH_MOTOR_BOARDS
		FEmulator						 Emulator;
		rammp::sim::BoardEmulator::Drive Drive;

		FBoard(const FRammsMotorBoard& InSpec, const rammp::sim::BoardEmulator::Config& Config)
			: Spec(InSpec), Emulator(Config)
		{
		}
#endif
		/** The wheel as the board sees it (its sense): rad, rad/s, N*m. */
		float Position = 0.0f;
		float Velocity = 0.0f;
		float Torque = 0.0f;
		/** The last command's request, for the arming edge that selects the mode. */
		ERammpRequestedState LastRequest = ERammpRequestedState::DISARMED;
		/** The servo has been given this board's loop since the mode last took the wheels (its integral is its own). */
		bool bServoLive = false;
		/** Let go (Hi-Z) and nothing written since. */
		bool bReleased = false;

		float Sign() const { return Spec.bMirrored ? -1.0f : 1.0f; }
	};

	TArray<FBoard>		Boards;
	FRammsVelocityGains Gains;
	double				LastTime = -1.0;
	bool				bEnded = false;

	FBoard* Find(ERammpAxisId Axis)
	{
		return Boards.FindByPredicate([Axis](const FBoard& B) { return B.Spec.Axis == Axis; });
	}
	const FBoard* Find(ERammpAxisId Axis) const
	{
		return Boards.FindByPredicate([Axis](const FBoard& B) { return B.Spec.Axis == Axis; });
	}

	/** Every board starts again: DISARMED, its uptime from zero, nothing received. */
	void Reboot()
	{
#if RAMMS_WITH_MOTOR_BOARDS
		for (FBoard& Board : Boards)
		{
			Board.Emulator.reboot();
			Board.LastRequest = ERammpRequestedState::DISARMED;
			Board.bServoLive = false;
		}
#endif
	}
};

namespace
{
#if RAMMS_WITH_MOTOR_BOARDS
	rammp::MotorCommand ToNative(const FRammpMotorCommand& C)
	{
		rammp::MotorCommand Out{};
		Out.seq = C.seq;
		Out.requested_state = static_cast<rammp::RequestedState>(C.requested_state);
		Out.mode = static_cast<rammp::ControlMode>(C.mode);
		Out.clear_fault_req_id = C.clear_fault_req_id;
		Out.position = C.position;
		Out.velocity = C.velocity;
		Out.torque = C.torque;
		Out.torque_limit = C.torque_limit;
		Out.vel_limit = C.vel_limit;
		Out.accel_limit = C.accel_limit;
		return Out;
	}

	void FromNative(const rammp::MotorState& S, FRammpMotorState& Out)
	{
		Out.api_version = S.api_version;
		Out.axis_id = static_cast<ERammpAxisId>(S.axis_id);
		Out.seq = S.seq;
		Out.last_cmd_seq = S.last_cmd_seq;
		Out.state = static_cast<ERammpBoardState>(S.state);
		Out.mode = static_cast<ERammpControlMode>(S.mode);
		Out.fault_code = static_cast<ERammpFaultCode>(S.fault_code);
		Out.clear_fault_ack = S.clear_fault_ack;
		Out.vbus_measured = S.vbus_measured;
		Out.tuning_ack = S.tuning_ack;
		Out.cmd_age_ms = S.cmd_age_ms;
		Out.drv_status = S.drv_status;
		Out.uptime_ms = S.uptime_ms;
		Out.fw_version = S.fw_version;
		Out.position = S.position;
		Out.velocity = S.velocity;
		Out.torque_est = S.torque_est;
		Out.iq = S.iq;
		Out.id = S.id;
		Out.vbus = S.vbus;
		Out.ibus_est = S.ibus_est;
		Out.torque_limit_eff = S.torque_limit_eff;
		Out.vel_limit_eff = S.vel_limit_eff;
		Out.accel_limit_eff = S.accel_limit_eff;
		Out.temps.SetNumZeroed(static_cast<int32>(S.temps.size()));
		for (int32 i = 0; i < Out.temps.Num(); ++i)
		{
			Out.temps[i] = S.temps[static_cast<size_t>(i)];
		}
		Out.speed_kp = S.speed_kp;
		Out.speed_ki = S.speed_ki;
		Out.hall_pll_hz = S.hall_pll_hz;
	}

	FString AxisName(ERammpAxisId Axis)
	{
		const UEnum* Enum = StaticEnum<ERammpAxisId>();
		return Enum ? Enum->GetNameStringByValue(static_cast<int64>(Axis)).ToLower() : FString::FromInt(static_cast<int32>(Axis));
	}
#endif
} // namespace

URammsMotorBoardsDriveMode::URammsMotorBoardsDriveMode()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.bStartWithTickEnabled = true;
	PrimaryComponentTick.TickGroup = TG_PrePhysics;

	FRammsMotorBoard Left;
	Left.Axis = ERammpAxisId::DRIVE_LEFT;
	Left.MotorId = FName(TEXT("drive_l"));
	FRammsMotorBoard Right;
	Right.Axis = ERammpAxisId::DRIVE_RIGHT;
	Right.MotorId = FName(TEXT("drive_r"));
	Right.bMirrored = true;
	Boards = { Left, Right };
}

URammsMotorBoardsDriveMode::~URammsMotorBoardsDriveMode() = default;

FText URammsMotorBoardsDriveMode::GetDriveModeDisplayName() const
{
	return LOCTEXT("DriveModeMotorBoards", "Motor boards (RTPS)");
}

double URammsMotorBoardsDriveMode::Now() const
{
	if (const URammsRobotBaseComponent* B = Base.Get())
	{
		const double Sim = B->GetSimulationTime();
		if (Sim >= 0.0)
		{
			return Sim;
		}
	}
	const UWorld* World = GetWorld();
	return World ? World->GetTimeSeconds() : 0.0;
}

void URammsMotorBoardsDriveMode::BeginPlay()
{
	Super::BeginPlay();
	const AActor* Owner = GetOwner();
	Base = Owner ? Owner->FindComponentByClass<URammsRobotBaseComponent>() : nullptr;
	Selector = Owner ? Owner->FindComponentByClass<URammsDriveModeSelector>() : nullptr;
	Runtime = MakePimpl<FRuntime>();

	// The boards' speed loop: its own, else the differential drive's (the wheels' loop as the robot is tuned), else the
	// base's defaults (Kp 0).
	FRammsVelocityGains& Gains = Runtime->Gains;
	if (SpeedKp > 0.0f)
	{
		Gains.Kp = SpeedKp;
		Gains.Ki = SpeedKi;
		Gains.MaxIntegralTorque = SpeedMaxIntegralNm;
	}
	else if (const URammsDifferentialDriveController* Diff = Owner ? Owner->FindComponentByClass<URammsDifferentialDriveController>() : nullptr)
	{
		Gains.Kp = Diff->PID_Kp;
		Gains.Ki = Diff->PID_Ki;
		Gains.MaxIntegralTorque = Diff->PID_Ki * Diff->PID_IntegralMax;
	}

#if RAMMS_WITH_MOTOR_BOARDS
	FString Made;
	for (const FRammsMotorBoard& Spec : Boards)
	{
		if (Spec.Axis == ERammpAxisId::UNASSIGNED || Spec.MotorId.IsNone() || Runtime->Find(Spec.Axis))
		{
			UE_LOG(LogRamms, Warning, TEXT("Motor boards on %s: a board for %s on %s left out (no axis, no motor, or the axis twice)"),
				*GetNameSafe(Owner), *AxisName(Spec.Axis), *Spec.MotorId.ToString());
			continue;
		}
		rammp::sim::BoardEmulator::Config Config;
		Config.axis = static_cast<rammp::AxisId>(Spec.Axis);
		Config.torque_ceiling_nm = Spec.TorqueCeilingNm;
		Config.vel_ceiling_radps = Spec.VelocityCeilingRadPerSec;
		Config.accel_ceiling_radps2 = Spec.AccelCeilingRadPerSec2;
		Runtime->Boards.Emplace(Spec, Config);
		Made += FString::Printf(TEXT("%s%s on %s%s"), Made.IsEmpty() ? TEXT("") : TEXT(", "), *AxisName(Spec.Axis), *Spec.MotorId.ToString(),
			Spec.bMirrored ? TEXT(" (mirrored)") : TEXT(""));
	}
	UE_LOG(LogRamms, Log, TEXT("Motor boards on %s: %s; speed loop Kp %g Ki %g, integral to %g N*m%s"), *GetNameSafe(Owner),
		Made.IsEmpty() ? TEXT("none") : *Made, Gains.Kp, Gains.Ki, Gains.MaxIntegralTorque,
		Selector.IsValid() ? TEXT("") : TEXT("; no drive mode selector, so nothing selects them"));
#else
	UE_LOG(LogRamms, Warning, TEXT("Motor boards on %s: built without RTPS's native library, so there are none"), *GetNameSafe(Owner));
#endif
}

void URammsMotorBoardsDriveMode::EndPlay(const EEndPlayReason::Type EndPlayReason)
{
	if (Runtime)
	{
		Runtime->bEnded = true;
	}
	Super::EndPlay(EndPlayReason);
}

bool URammsMotorBoardsDriveMode::HasBoard(ERammpAxisId Axis) const
{
	return Runtime && Runtime->Find(Axis) != nullptr;
}

ERammpBoardState URammsMotorBoardsDriveMode::GetBoardState(ERammpAxisId Axis) const
{
#if RAMMS_WITH_MOTOR_BOARDS
	if (const FRuntime::FBoard* Board = Runtime ? Runtime->Find(Axis) : nullptr)
	{
		return static_cast<ERammpBoardState>(Board->Emulator.board_state());
	}
#endif
	return ERammpBoardState::DISARMED;
}

void URammsMotorBoardsDriveMode::ReceiveCommand(ERammpAxisId Axis, const FRammpMotorCommand& Command)
{
#if RAMMS_WITH_MOTOR_BOARDS
	FRuntime::FBoard* Board = Runtime ? Runtime->Find(Axis) : nullptr;
	if (!Board || Runtime->bEnded)
	{
		return;
	}
	Board->Emulator.on_command(ToNative(Command), Now());
	const bool bArming = Command.requested_state == ERammpRequestedState::ARMED && Board->LastRequest != ERammpRequestedState::ARMED;
	Board->LastRequest = Command.requested_state;
	if (!bArming || !bSelectWhenArmed || bDriveModeActive)
	{
		return;
	}
	// The MIB takes the chair: the boards have the wheels from here, until another mode is selected by hand.
	URammsDriveModeSelector* ModeSelector = Selector.Get();
	if (!ModeSelector)
	{
		return;
	}
	if (ModeSelector->GetActivatingModeId() == ModeId())
	{
		return; // already on its way in
	}
	const bool bSwitching = ModeSelector->SetActiveMode(ModeId());
	UE_LOG(LogRamms, Log, TEXT("Motor boards on %s: %s asked to arm: %s"), *GetNameSafe(GetOwner()), *AxisName(Axis),
		bSwitching ? TEXT("they take the wheels (drive mode motor_boards)")
				   : TEXT("the drive mode selector refused (the robot stopped?); arm again to retry"));
#endif
}

bool URammsMotorBoardsDriveMode::MakeState(ERammpAxisId Axis, FRammpMotorState& Out)
{
#if RAMMS_WITH_MOTOR_BOARDS
	FRuntime::FBoard* Board = Runtime ? Runtime->Find(Axis) : nullptr;
	if (!Board)
	{
		return false;
	}
	FromNative(Board->Emulator.state(Now(), Board->Position, Board->Velocity, Board->Torque), Out);
	return true;
#else
	return false;
#endif
}

void URammsMotorBoardsDriveMode::CommandsStopped()
{
	URammsDriveModeSelector* ModeSelector = Selector.Get();
	const UWorld*			 World = GetWorld();
	if (!bDriveModeActive || !ModeSelector || !Runtime || Runtime->bEnded || !World || World->bIsTearingDown)
	{
		return;
	}
	const FName Back = ModeSelector->InitialModeId;
	if (Back.IsNone() || Back == ModeId())
	{
		return;
	}
	UE_LOG(LogRamms, Log, TEXT("Motor boards on %s: their commands stopped (RTPS stopped): back to drive mode %s"), *GetNameSafe(GetOwner()),
		*Back.ToString());
	ModeSelector->SetActiveMode(Back);
}

void URammsMotorBoardsDriveMode::SetDriveModeActive(bool bActive)
{
	if (bDriveModeActive == bActive)
	{
		return;
	}
	bDriveModeActive = bActive;
	if (Runtime)
	{
		for (FRuntime::FBoard& Board : Runtime->Boards)
		{
			// Their loops begin afresh: the wheels were another mode's meanwhile.
			Board.bServoLive = false;
			Board.bReleased = false;
		}
	}
	URammsRobotBaseComponent* B = Base.Get();
	if (!B)
	{
		return;
	}
	if (bActive)
	{
		// The boards drive the wheels: no parking brake is left closed on them (the real chair's hold is the board's).
		for (const FRammsMotorBoard& Spec : Boards)
		{
			if (!Spec.MotorId.IsNone() && B->HasMotorBrake(Spec.MotorId))
			{
				B->SetMotorBrake(Spec.MotorId, false);
			}
		}
	}
	else
	{
		ReleaseMotors();
	}
}

void URammsMotorBoardsDriveMode::ReleaseMotors()
{
	URammsRobotBaseComponent* B = Base.Get();
	if (!B)
	{
		return;
	}
	// As a drive mode standing down does: no loop left on the wheels, and no torque (one written last stays in the
	// actuator until something writes over it).
	for (const FRammsMotorBoard& Spec : Boards)
	{
		if (!Spec.MotorId.IsNone() && B->HasMotor(Spec.MotorId))
		{
			B->ClearMotorVelocityCommand(Spec.MotorId);
			B->SetMotorCommand(Spec.MotorId, 0.0f);
		}
	}
}

void URammsMotorBoardsDriveMode::GetClaimedMotorIds(TArray<FName>& OutIds) const
{
	if (!bDriveModeActive)
	{
		return;
	}
	for (const FRammsMotorBoard& Spec : Boards)
	{
		if (!Spec.MotorId.IsNone())
		{
			OutIds.AddUnique(Spec.MotorId);
		}
	}
}

void URammsMotorBoardsDriveMode::OnRobotStopped(ERammsStopCause Cause)
{
	// The base has stopped the motors and refuses writes; whatever runs after the stop begins from rest.
	if (Runtime)
	{
		for (FRuntime::FBoard& Board : Runtime->Boards)
		{
			Board.bServoLive = false;
			Board.bReleased = true;
		}
	}
}

void URammsMotorBoardsDriveMode::OnRobotPowerRestored()
{
	if (Runtime)
	{
		Runtime->Reboot();
	}
}

void URammsMotorBoardsDriveMode::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
#if RAMMS_WITH_MOTOR_BOARDS
	URammsRobotBaseComponent* B = Base.Get();
	if (!B || !Runtime || Runtime->bEnded)
	{
		return;
	}
	// The boards run on the robot's clock, in their own ticks: a frame's worth at a time, at most a quarter second of
	// it (after a hitch they catch up no further), and nothing while the simulation stands still.
	const double T = Now();
	if (T < Runtime->LastTime)
	{
		// The simulation was reset, or put back to an earlier state: the wheels stand where they did then, so no angle a
		// board holds means anything any more, and its last command is from a time still to come. They start again.
		Runtime->Reboot();
		for (FRuntime::FBoard& Board : Runtime->Boards)
		{
			Board.bReleased = false; // (whatever loop was left on the wheel goes too)
		}
	}
	double Step = Runtime->LastTime >= 0.0 ? T - Runtime->LastTime : static_cast<double>(DeltaTime);
	Runtime->LastTime = T;
	if (!(Step > 0.0))
	{
		return;
	}
	Step = FMath::Min(Step, 0.25);
	const int32	 Steps = FMath::Clamp(FMath::CeilToInt32(Step / FMath::Max(BoardTickSeconds, 0.001f)), 1, 250);
	const float	 H = static_cast<float>(Step / Steps);
	const bool	 bDrive = bDriveModeActive && !B->IsStopActive();
	const auto&	 Gains = Runtime->Gains;
	using EKind = rammp::sim::BoardEmulator::Drive::Kind;

	for (FRuntime::FBoard& Board : Runtime->Boards)
	{
		const FName Id = Board.Spec.MotorId;
		if (!B->HasMotor(Id))
		{
			continue;
		}
		const float Sign = Board.Sign();
		Board.Position = Sign * B->GetMotorValue(Id);
		Board.Velocity = Sign * B->GetMotorVelocity(Id);
		FRammsMotorEffort Effort;
		Board.Torque = B->GetMotorEffort(Id, 0.05, Effort) ? Sign * static_cast<float>(Effort.LastNm) : 0.0f;
		for (int32 i = 0; i < Steps; ++i)
		{
			Board.Drive = Board.Emulator.update(T - Step + H * (i + 1), H, Board.Position, Board.Velocity);
		}
		if (!bDrive)
		{
			Board.Emulator.FollowWheel(Board.Position, Board.Velocity);
			continue;
		}

		// The board's speed loop: the base's servo at the physics rate, on the board's (ramped) setpoint, under the
		// torque cap in force. The backend that runs no such loop gets a plain velocity command (the base's own loop).
		const auto Servo = [B, &Board, &Gains, Id, Sign](float Rate, float CapNm) {
			FRammsVelocityServoExtras Extras;
			Extras.bSetIntegral = !Board.bServoLive;
			Extras.Integral = 0.0f;
			Extras.bKeepIntegral = true;
			const float Hi = CapNm > 0.0f ? CapNm : 0.0f; // none when Lo >= Hi
			if (!B->SetMotorVelocityServo(Id, Sign * Rate, Gains, -Hi, Hi, Extras))
			{
				B->SetMotorVelocityCommand(Id, Sign * Rate);
			}
			Board.bServoLive = true;
			Board.bReleased = false;
		};
		const rammp::sim::BoardEmulator::Drive& D = Board.Drive;
		switch (D.kind)
		{
			case EKind::VELOCITY:
				Servo(D.velocity, D.torque_limit);
				break;
			case EKind::HOLD:
			case EKind::POSITION:
			{
				// A position loop on the speed loop: towards the target at HoldGain per rad off, no faster than the board
				// lets the wheel turn.
				const float Most = D.vel_limit > 0.0f ? D.vel_limit : 2.0f;
				Servo(FMath::Clamp(HoldGain * (D.position - Board.Position), -Most, Most), D.torque_limit);
				break;
			}
			case EKind::TORQUE:
				B->ClearMotorVelocityCommand(Id);
				B->SetMotorCommand(Id, Sign * D.torque);
				Board.bServoLive = false;
				Board.bReleased = false;
				break;
			case EKind::HI_Z:
			default:
				if (!Board.bReleased)
				{
					B->ClearMotorVelocityCommand(Id);
					B->SetMotorCommand(Id, 0.0f);
					Board.bServoLive = false;
					Board.bReleased = true;
				}
				break;
		}
	}
#endif
}

#undef LOCTEXT_NAMESPACE
