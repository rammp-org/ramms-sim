// Copyright (c) 2026 RAMMP. MIT License.
//
// What the simulator does with RTPS. The RammsRtps plugin only provides the means to join an RTPS network; RAMMS
// decides: it starts the participant when play begins if asked to (URammsRobotRtpsSettings, -RammsRtps), and gives the
// possessed robot its RTPS interface, the real robot's base topics by default.

#pragma once

#include "CoreMinimal.h"
#include "Engine/DeveloperSettings.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "Subsystems/WorldSubsystem.h"
#include "RammsRobotRtps.generated.h"

class APawn;
class URammsRtpsInterfaceComponent;
class URammsRtpsInterfaceProfile;

/**
 * The simulator's use of RTPS (Project Settings > Game > RAMMS Robot RTPS; saved to DefaultGame.ini). The network
 * itself (the domain, 46 by default, and the interface) is the plugin's: Project Settings > Plugins > RAMMS RTPS.
 * Blueprint- and Python-visible (unreal.get_default_object(unreal.RammsRobotRtpsSettings)); a change takes effect at
 * the next play.
 */
UCLASS(Config = Game, DefaultConfig, BlueprintType, meta = (DisplayName = "RAMMS Robot RTPS"))
class RAMMS_API URammsRobotRtpsSettings : public UDeveloperSettings
{
	GENERATED_BODY()

public:
	virtual FName GetCategoryName() const override { return TEXT("Game"); }

	/** Join the RTPS network when play begins. Off by default: it announces the simulator on the network. -RammsRtps on
	 *  the command line turns it on, -NoRammsRtps off. */
	UPROPERTY(Config, EditAnywhere, BlueprintReadWrite, Category = "RTPS")
	bool bStartRtps = false;

	/** Give the possessed robot its RTPS interface (Robot Profile): by default its base topics (rt/base/odom, rt/tf,
	 *  rt/base/imu), as the real robot's MIB publishes them, and on a robot with motor boards (URammsMotorBoardsDriveMode)
	 *  their command and state topics, as the real boards take and send them. An RTPS Interface component placed on a
	 *  robot by hand is not governed by this setting. */
	UPROPERTY(Config, EditAnywhere, BlueprintReadWrite, Category = "Robot")
	bool bPublishBaseTopics = true;

	/** The possessed robot's RTPS interface. Empty: the RAMMP base (odometry, TF, IMU at 50 Hz; the drive boards'
	 *  rammp/mib/motor_command/drive_left|right in and rammp/drive_left|right/motor_state out at 20 Hz). A robot with an
	 *  RTPS Interface component of its own keeps that one. */
	UPROPERTY(Config, EditAnywhere, BlueprintReadWrite, Category = "Robot")
	TSoftObjectPtr<URammsRtpsInterfaceProfile> RobotProfile;

	/** Whether play starts RTPS: Start RTPS, unless the command line says -RammsRtps (on) or -NoRammsRtps (off). */
	static bool ShouldStartRtps();
};

/** Starts the game instance's RTPS participant (the plugin's URammsRtpsSubsystem) when play begins, if the project is
 *  set to (URammsRobotRtpsSettings::ShouldStartRtps), on the plugin's default options. */
UCLASS()
class RAMMS_API URammsRobotRtpsSubsystem : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
};

/**
 * Gives the possessed robot its RTPS interface: while RTPS runs and URammsRobotRtpsSettings::bPublishBaseTopics, the
 * first local player's pawn, when it is a robot (it has a URammsRobotBaseComponent), gets a URammsRtpsInterfaceComponent
 * running the Robot Profile (the RAMMP base unless set) unless it already has one with a Profile. A pawn given up (the
 * robot picker) loses the one added here, and one placed by hand pauses (URammsRtpsInterfaceComponent::
 * bOnlyWhilePossessed), so one robot plays the robot at a time, as one MIB does.
 */
UCLASS()
class RAMMS_API URammsRobotRtpsWorldSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual bool	DoesSupportWorldType(const EWorldType::Type WorldType) const override;
	virtual TStatId GetStatId() const override;
	virtual void	Tick(float DeltaTime) override;
	virtual void	Deinitialize() override;

	/** The odom frame's origin for a robot's base body: where it was the first time a binding asked in this world (its
	 *  heading only, gravity-aligned). Kept here, not on the interface, so a robot possessed again, or RTPS started
	 *  again (new bindings), carries on from the same odom frame, as the real robot's odometry does. */
	FTransform GetOdomOrigin(const USceneComponent* Body);

	/** An odom origin at Body's pose now: its heading only, gravity-aligned. */
	static FTransform OdomOriginAt(const USceneComponent* Body);

	/** The RAMMP base's profile: rt/base/odom, rt/tf and rt/base/imu at 50 Hz from the robot's base body and IMU, as the
	 *  real MIB publishes them, and the drive boards' MotorCommand in and MotorState out (URammsMotorCommandBinding,
	 *  URammsMotorStateBinding: off on a robot without motor boards). Made once, kept for the process (transient, never
	 *  saved). */
	static URammsRtpsInterfaceProfile* GetBaseProfile();

private:
	TWeakObjectPtr<APawn>									Robot;
	TWeakObjectPtr<URammsRtpsInterfaceComponent>			Added;
	TMap<TWeakObjectPtr<const USceneComponent>, FTransform> OdomOrigins;
};
