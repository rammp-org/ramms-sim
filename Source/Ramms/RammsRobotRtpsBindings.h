// Copyright (c) 2026 RAMMP. MIT License.
//
// The RAMMP base's RTPS bindings (RammsRtps interface profiles): odometry, the odom -> base_link transform and the IMU,
// as the real MIB publishes them (REP-103/105 frames and units, wall-clock stamps), and the motor boards' commands and
// states, as the real PACE RACER boards take and send them. URammsRobotRtpsWorldSubsystem runs them on the possessed
// robot (its base profile).

#pragma once

#include "CoreMinimal.h"
#include "RammpMessages.h"
#include "RammsRtpsInterfaceProfile.h"
#include "RammsRobotRtpsBindings.generated.h"

class URammsIMUSensorComponent;
class URammsMotorBoardsDriveMode;
class URammsRobotBaseComponent;

/** A binding that reads the robot's base body: the component that is base_link. */
UCLASS(Abstract)
class RAMMS_API URammsBaseBodyBinding : public URammsRtpsBinding
{
	GENERATED_BODY()

public:
	/** The body that is base_link: the robot's scene component of this name (RAMMP Gen1's MuJoCo chassis), or the
	 *  actor's root when it has none. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	FName BaseBodyName = TEXT("chassis");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	FString OdomFrame = TEXT("odom");

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	FString BaseFrame = TEXT("base_link");

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;

	/** The base body's pose in the odom frame, Unreal units. */
	bool PoseInOdom(FTransform& Out);

	/** The time the base body's pose is from: the robot's physics clock when it has one, else game time. */
	double PoseTime() const;

	TWeakObjectPtr<USceneComponent>			 Body;
	TWeakObjectPtr<URammsRobotBaseComponent> RobotBase;
	/** odom, taken at the first sample (so a robot bound before it is possessed, or before physics has placed it, starts
	 *  its odometry at zero): the world's for this body (URammsRobotRtpsWorldSubsystem::GetOdomOrigin, kept across the
	 *  robot's possessions and RTPS restarts, and shared by its odometry and TF), or without one where it is then (its
	 *  heading only, gravity-aligned). */
	TOptional<FTransform> OdomOrigin;
};

/** nav_msgs/Odometry of the base body: pose in odom, twist in base_link (differenced between samples on the robot's
 *  clock). True motion: no slip or drift model. */
UCLASS(meta = (DisplayName = "Base Odometry"))
class RAMMS_API URammsBaseOdometryBinding : public URammsBaseBodyBinding
{
	GENERATED_BODY()

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;
	virtual bool Fill_Implementation(FInstancedStruct& Message) override;
	virtual void Resumed_Implementation() override;

private:
	/** No pose to difference against, and no twist: the next sample says zero. */
	void Restart();

	bool	   bHavePrevious = false;
	FTransform PreviousPose = FTransform::Identity;
	double	   PreviousTime = 0.0;
	FVector	   LinearBody = FVector::ZeroVector;  // cm/s, Unreal axes
	FVector	   AngularBody = FVector::ZeroVector; // rad/s, Unreal axes
};

/** tf2_msgs/TFMessage with the one transform odom -> base_link. */
UCLASS(meta = (DisplayName = "Base TF (odom -> base_link)"))
class RAMMS_API URammsBaseTfBinding : public URammsBaseBodyBinding
{
	GENERATED_BODY()

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;
	virtual bool Fill_Implementation(FInstancedStruct& Message) override;
};

/** sensor_msgs/Imu from the robot's IMU sensor component, once per new measurement. */
UCLASS(meta = (DisplayName = "Base IMU"))
class RAMMS_API URammsBaseImuBinding : public URammsRtpsBinding
{
	GENERATED_BODY()

public:
	/** The IMU: the robot's URammsIMUSensorComponent of this name, or its first one when None. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	FName ImuComponentName = NAME_None;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	FString Frame = TEXT("base_imu_link");

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;
	virtual bool Fill_Implementation(FInstancedStruct& Message) override;

private:
	TWeakObjectPtr<URammsIMUSensorComponent> Imu;
	float									 LastTimestamp = -1.0f;
};

/** A binding for one of the robot's motor boards (URammsMotorBoardsDriveMode, which the robot must carry): the board
 *  on Axis. */
UCLASS(Abstract)
class RAMMS_API URammsMotorBoardBinding : public URammsRtpsBinding
{
	GENERATED_BODY()

public:
	/** The board's axis (rammp-rtps AxisId): DRIVE_LEFT, DRIVE_RIGHT, ... */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	ERammpAxisId Axis = ERammpAxisId::DRIVE_LEFT;

protected:
	/** Bind's work for both: the message is Expected, and the robot has a board on Axis. */
	bool BindBoard(AActor* Robot, const UScriptStruct* Expected, FString& Why);

	TWeakObjectPtr<URammsMotorBoardsDriveMode> Boards;
};

/** rammp/mib/motor_command/<axis>: the MIB's MotorCommand to the board. */
UCLASS(meta = (DisplayName = "Motor Board Command"))
class RAMMS_API URammsMotorCommandBinding : public URammsMotorBoardBinding
{
	GENERATED_BODY()

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;
	virtual void Consume_Implementation(const FInstancedStruct& Message) override;
	/** The commands stop for good (RTPS stops, or play ends): the robot goes back to its own drive. (Paused, the boards
	 *  do what the real ones do without commands: their watchdog stops and holds the wheels.) */
	virtual void Unbind_Implementation() override;
};

/** rammp/<axis>/motor_state: the board's MotorState (the real board's 20 Hz). */
UCLASS(meta = (DisplayName = "Motor Board State"))
class RAMMS_API URammsMotorStateBinding : public URammsMotorBoardBinding
{
	GENERATED_BODY()

protected:
	virtual bool Bind_Implementation(AActor* Robot, FString& Why) override;
	virtual bool Fill_Implementation(FInstancedStruct& Message) override;
};
