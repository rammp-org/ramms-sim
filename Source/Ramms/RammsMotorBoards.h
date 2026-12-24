// Copyright (c) 2026 RAMMP. MIT License.
//
// The robot's motor boards on RTPS: RAMMP's PACE RACER boards as a drive mode, so the MIB (or a host app standing in
// for it: rammp-drive's drive_node) drives the simulated chair through the same topics as the real one.

#pragma once

#include "Components/ActorComponent.h"
#include "CoreMinimal.h"
#include "RammpMessages.h"
#include "RammsControlContributor.h"
#include "RammsDriveMode.h"
#include "RammsRobotStop.h"
#include "Templates/PimplPtr.h"
#include "RammsMotorBoards.generated.h"

class URammsDriveModeSelector;
class URammsRobotBaseComponent;

/** One PACE RACER board: which RAMMP axis it is, and the robot motor it drives. */
USTRUCT(BlueprintType)
struct RAMMS_API FRammsMotorBoard
{
	GENERATED_BODY()

	/** The board's axis: its topics are rammp/mib/motor_command/<axis> and rammp/<axis>/motor_state. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board")
	ERammpAxisId Axis = ERammpAxisId::DRIVE_LEFT;

	/** The robot base's motor (registry id) the board drives. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board")
	FName MotorId;

	/** The board's sense is the motor's negated. A board's positive is counter-clockwise looking at the wheel face from
	 *  outside the chair, so driving forward the left wheel turns positive and the right one negative (the MIB negates
	 *  the mirrored side); RAMMP Gen1's motors here both turn positive driving forward, so the right board is mirrored. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board")
	bool bMirrored = false;

	/** The board's profile ceilings (rammp-rtps docs/RACER-MOTOR-API.md, Limits and profiles): a command's limits are
	 *  clamped to them, and a limit of 0 asks for them. 0: none (the motor's own range). The speed is the real chair's
	 *  hub20 profile's; its torque (34 N*m) is not the default, because the MuJoCo Gen1 needs about 50 N*m to break
	 *  into a turn in place (make_rammp_gen1_pawn.py, DIFF_INTEGRAL_HEADROOM_NM) and under 34 stands still: set 34 to
	 *  drive it at the real board's ceiling. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board", meta = (ClampMin = "0.0", Units = "NewtonMeters"))
	float TorqueCeilingNm = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board", meta = (ClampMin = "0.0"))
	float VelocityCeilingRadPerSec = 18.8f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Board", meta = (ClampMin = "0.0"))
	float AccelCeilingRadPerSec2 = 0.0f;
};

/**
 * The robot's drive wheels as the real chair has them: each driven by a PACE RACER board that takes MotorCommands and
 * reports MotorStates over RTPS, so the MIB's drive logic, the MIB itself or a host app that stands in for it
 * (rammp-drive's drive_node) drives the simulated chair unchanged.
 *
 * Each board is rammp-drive's pace_racer_sim::BoardEmulator (the ThirdParty/rammp-drive submodule): the board's state
 * machine, the limits clamped to its profile, the 200 ms command watchdog (a safe stop, then held under
 * FAULT(WATCHDOG)), latched faults cleared by a new clear_fault_req_id, ESTOP. Its speed loop is the robot base's
 * velocity servo at the physics rate (SetMotorVelocityServo), on the setpoint the board ramps at the command's
 * accel_limit; a hold is a position loop on that servo, under the board's reduced torque cap; Hi-Z lets the wheel go.
 *
 * A drive mode ("motor_boards") on the robot's URammsDriveModeSelector: the boards drive the wheels only while it is
 * the active mode. A board asked to arm (requested_state ARMED, after anything else) selects it, as the MIB taking
 * the chair; selecting another mode by hand takes the wheels back, until the boards are next asked to arm. While
 * another mode has the wheels the boards still answer (their state machines run, their states report the wheels as
 * they are) but drive nothing; given the wheels back, a board that holds holds them where they are then. The boards run
 * on the robot's simulated clock: a paused simulation trips no watchdog, and a reset one starts them again.
 *
 * The RTPS side is the robot's interface (URammsRobotRtpsWorldSubsystem's base profile): URammsMotorCommandBinding
 * and URammsMotorStateBinding per board, which find this component on the robot. Without RTPS's native library the
 * boards are not built and the mode drives nothing.
 */
UCLASS(ClassGroup = (Ramms), meta = (BlueprintSpawnableComponent))
class RAMMS_API URammsMotorBoardsDriveMode : public UActorComponent,
											 public IRammsDriveMode,
											 public IRammsControlContributor,
											 public IRammsStopParticipant
{
	GENERATED_BODY()

public:
	URammsMotorBoardsDriveMode();
	virtual ~URammsMotorBoardsDriveMode() override;

	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;
	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

	/** The boards. Default: RAMMP Gen1's two drive boards on drive_l and drive_r. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards")
	TArray<FRammsMotorBoard> Boards;

	/** A board asked to arm selects this mode (the MIB taking the chair). Off: it is selected by hand only. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards")
	bool bSelectWhenArmed = true;

	/** The boards' speed loop (FRammsVelocityGains): N*m per rad/s, N*m per rad, and the integral's cap (N*m). Kp 0:
	 *  the robot's differential drive's (URammsDifferentialDriveController's PID_Kp, PID_Ki and its integral's cap),
	 *  else the base's defaults. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards|Speed Loop", meta = (ClampMin = "0.0"))
	float SpeedKp = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards|Speed Loop", meta = (ClampMin = "0.0"))
	float SpeedKi = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards|Speed Loop", meta = (ClampMin = "0.0"))
	float SpeedMaxIntegralNm = 0.0f;

	/** A hold's (and POSITION's) position loop: rad/s asked per rad off the target. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards", meta = (ClampMin = "0.0"))
	float HoldGain = 8.0f;

	/** The boards' own tick (simulated seconds): a frame is run in steps no longer than this. The real board's is 10 ms. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Motor Boards", meta = (ClampMin = "0.001"))
	float BoardTickSeconds = 0.01f;

	/** Whether a board for Axis is on this robot (and was built). */
	bool HasBoard(ERammpAxisId Axis) const;

	/** A MotorCommand for the board on Axis, as it arrives. */
	void ReceiveCommand(ERammpAxisId Axis, const FRammpMotorCommand& Command);

	/** The MotorState the board on Axis reports now. False: no such board. */
	bool MakeState(ERammpAxisId Axis, FRammpMotorState& Out);

	/** The commands' endpoints stopped (RTPS stopped, or play ends): with this mode active, the robot goes back to the
	 *  selector's initial mode, so the simulator's own drive has the wheels again. */
	void CommandsStopped();

	/** The board on Axis: its state now. */
	UFUNCTION(BlueprintPure, Category = "Ramms|Motor Boards")
	ERammpBoardState GetBoardState(ERammpAxisId Axis) const;

	// --- IRammsDriveMode --------------------------------------------------------------------------------------------
	virtual FName GetDriveModeId() const override { return ModeId(); }
	virtual FText GetDriveModeDisplayName() const override;
	virtual bool  IsDriveModeActive() const override { return bDriveModeActive; }
	virtual void  SetDriveModeActive(bool bActive) override;

	static FName ModeId() { return FName(TEXT("motor_boards")); }

	// --- IRammsControlContributor -----------------------------------------------------------------------------------
	/** No controls: the boards are driven over RTPS. */
	virtual void DescribeControls(FRammsControlSurface& OutSurface) const override {}
	virtual bool ApplyControl(FName Id, float Value) override { return false; }
	/** The boards' motors while the mode is active, so the surface does not offer them as raw motors meanwhile. */
	virtual void GetClaimedMotorIds(TArray<FName>& OutIds) const override;

	// --- IRammsStopParticipant --------------------------------------------------------------------------------------
	virtual void OnRobotStopped(ERammsStopCause Cause) override;
	/** The boards lost power with the robot: they start again (DISARMED, their uptime from zero). */
	virtual void OnRobotPowerRestored() override;

private:
	struct FRuntime;

	/** The robot's simulated clock (the base's), else the game's. */
	double Now() const;

	/** Let go of the boards' motors (no command, no torque). */
	void ReleaseMotors();

	TWeakObjectPtr<URammsRobotBaseComponent> Base;
	TWeakObjectPtr<URammsDriveModeSelector>	 Selector;
	TPimplPtr<FRuntime>						 Runtime;
	bool									 bDriveModeActive = false;
};
