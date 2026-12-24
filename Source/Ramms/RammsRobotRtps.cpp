// Copyright (c) 2026 RAMMP. MIT License.

#include "RammsRobotRtps.h"

#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Ramms.h"
#include "RammpMessages.h"
#include "RammsRobotBaseComponent.h"
#include "RammsRobotRtpsBindings.h"
#include "RammsRtpsInterfaceComponent.h"
#include "RammsRtpsInterfaceProfile.h"
#include "RammsRtpsSubsystem.h"
#include "UObject/Package.h"

// --- Settings --------------------------------------------------------------------------------------------------------

bool URammsRobotRtpsSettings::ShouldStartRtps()
{
	const TCHAR* CommandLine = FCommandLine::Get();
	if (FParse::Param(CommandLine, TEXT("NoRammsRtps")))
	{
		return false;
	}
	return FParse::Param(CommandLine, TEXT("RammsRtps")) || GetDefault<URammsRobotRtpsSettings>()->bStartRtps;
}

// --- Starting it -----------------------------------------------------------------------------------------------------

void URammsRobotRtpsSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	URammsRtpsSubsystem* Rtps = Collection.InitializeDependency<URammsRtpsSubsystem>();
	if (!Rtps)
	{
		return;
	}
	if (!URammsRobotRtpsSettings::ShouldStartRtps())
	{
		UE_LOG(LogRamms, Log, TEXT("RTPS: off (Project Settings > Game > RAMMS Robot RTPS, or -RammsRtps)"));
		return;
	}
	// The plugin's options: its project settings (domain 46 unless set), with -RammsRtpsDomain= and the like applied. A
	// refusal is in the log already, and in the plugin's status.
	Rtps->Start(URammsRtpsSubsystem::GetDefaultOptions());
}

// --- The possessed robot's interface ---------------------------------------------------------------------------------

bool URammsRobotRtpsWorldSubsystem::DoesSupportWorldType(const EWorldType::Type WorldType) const
{
	return WorldType == EWorldType::Game || WorldType == EWorldType::PIE;
}

TStatId URammsRobotRtpsWorldSubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(URammsRobotRtpsWorldSubsystem, STATGROUP_Tickables);
}

void URammsRobotRtpsWorldSubsystem::Tick(float DeltaTime)
{
	UWorld*					   World = GetWorld();
	const URammsRtpsSubsystem* Rtps = URammsRtpsSubsystem::Get(World);
	if (!Rtps || !Rtps->IsRunning())
	{
		// Not now (the interface added earlier stays: it drops its endpoints while RTPS is stopped, and makes them again
		// when it starts).
		return;
	}
	if (!GetDefault<URammsRobotRtpsSettings>()->bPublishBaseTopics)
	{
		// Turned off (during play too): the interface added here goes, and is added again if it is turned back on.
		if (URammsRtpsInterfaceComponent* Previous = Added.Get())
		{
			Previous->DestroyComponent();
		}
		Added.Reset();
		Robot.Reset();
		return;
	}

	APlayerController* Controller = World->GetFirstPlayerController();
	APawn*			   Pawn = Controller ? Controller->GetPawn() : nullptr;
	if (Pawn == Robot.Get())
	{
		return;
	}

	// Possession changed: the robot given up stops (only what this subsystem added goes; one placed by hand pauses).
	if (URammsRtpsInterfaceComponent* Previous = Added.Get())
	{
		Previous->DestroyComponent();
	}
	Added.Reset();
	Robot = Pawn;

	if (!Pawn || !Pawn->FindComponentByClass<URammsRobotBaseComponent>())
	{
		return; // not a robot
	}
	// One placed by hand with a Profile runs that. One with no Profile runs nothing (the plugin's rule), so the robot gets
	// this one as well, as such a robot did before the plugin left the choice to RAMMS.
	TInlineComponentArray<URammsRtpsInterfaceComponent*> Placed(Pawn);
	for (const URammsRtpsInterfaceComponent* Interface : Placed)
	{
		if (Interface && Interface->Profile)
		{
			return;
		}
	}
	// Empty: the RAMMP base. Set but not loaded (a missing asset, or one not cooked): no interface rather than the base
	// one, which would publish topics nobody asked for.
	const TSoftObjectPtr<URammsRtpsInterfaceProfile>& Wanted = GetDefault<URammsRobotRtpsSettings>()->RobotProfile;
	URammsRtpsInterfaceProfile*						  Profile = Wanted.IsNull() ? GetBaseProfile() : Wanted.LoadSynchronous();
	if (!Profile)
	{
		UE_LOG(LogRamms, Error, TEXT("The Robot Profile %s did not load: %s gets no RTPS interface (Project Settings > Game > RAMMS Robot RTPS)"),
			*Wanted.ToString(), *Pawn->GetName());
		return;
	}
	// A unique name: the one added the last time this robot was possessed may still be waiting for the garbage
	// collector under the plain name, and NewObject would rebuild that object in place.
	const FName					  Name = MakeUniqueObjectName(Pawn, URammsRtpsInterfaceComponent::StaticClass(), TEXT("RammsRtpsInterface"));
	URammsRtpsInterfaceComponent* Component = NewObject<URammsRtpsInterfaceComponent>(Pawn, Name, RF_Transient);
	Component->Profile = Profile;
	Component->RegisterComponent();
	Added = Component;
	UE_LOG(LogRamms, Log, TEXT("Gave %s its RTPS interface (%s)"), *Pawn->GetName(), *Profile->GetName());
}

FTransform URammsRobotRtpsWorldSubsystem::GetOdomOrigin(const USceneComponent* Body)
{
	if (const FTransform* Origin = OdomOrigins.Find(Body))
	{
		return *Origin;
	}
	const FTransform Origin = OdomOriginAt(Body);
	OdomOrigins.Add(Body, Origin);
	return Origin;
}

FTransform URammsRobotRtpsWorldSubsystem::OdomOriginAt(const USceneComponent* Body)
{
	const FTransform Pose = Body ? Body->GetComponentTransform() : FTransform::Identity;
	return FTransform(FRotator(0.0, Pose.Rotator().Yaw, 0.0).Quaternion(), Pose.GetLocation());
}

void URammsRobotRtpsWorldSubsystem::Deinitialize()
{
	Added.Reset();
	Robot.Reset();
	OdomOrigins.Reset();
	Super::Deinitialize();
}

URammsRtpsInterfaceProfile* URammsRobotRtpsWorldSubsystem::GetBaseProfile()
{
	// Rooted for the process (a static strong pointer would be released after the object system has shut down).
	static TWeakObjectPtr<URammsRtpsInterfaceProfile> Profile;
	if (!Profile.IsValid())
	{
		URammsRtpsInterfaceProfile* Made = NewObject<URammsRtpsInterfaceProfile>(GetTransientPackage(), TEXT("RammsBaseRtpsProfile"), RF_Transient);
		auto						Add = [Made](UScriptStruct* Type, TSubclassOf<URammsRtpsBinding> Binding) {
			   FRammsRtpsProfileEndpoint& Endpoint = Made->Endpoints.AddDefaulted_GetRef();
			   Endpoint.Kind = ERammsRtpsEndpointKind::Publish;
			   Endpoint.MessageType = Type; // the topic: the type's default (rt/base/odom, rt/tf, rt/base/imu)
			   Endpoint.RateHz = 50.0f;		// the real MIB's
			   Endpoint.Binding = NewObject<URammsRtpsBinding>(Made, Binding);
		};
		Add(FRammpOdometry::StaticStruct(), URammsBaseOdometryBinding::StaticClass());
		Add(FRammpTFMessage::StaticStruct(), URammsBaseTfBinding::StaticClass());
		Add(FRammpImu::StaticStruct(), URammsBaseImuBinding::StaticClass());
		// The motor boards (a robot with URammsMotorBoardsDriveMode; on others these endpoints stay off): each board's
		// command in and state out, best effort both ways as on the chair, the state at the real board's 20 Hz.
		auto AddBoard = [Made](ERammpAxisId Axis, const TCHAR* Segment) {
			FRammsRtpsProfileEndpoint& Command = Made->Endpoints.AddDefaulted_GetRef();
			Command.Kind = ERammsRtpsEndpointKind::Subscribe;
			Command.Topic = FString::Printf(TEXT("rammp/mib/motor_command/%s"), Segment);
			Command.MessageType = FRammpMotorCommand::StaticStruct();
			Command.Reliability = ERammsRtpsReliability::BestEffort;
			Command.Delivery = ERammsRtpsDelivery::EverySample;
			URammsMotorCommandBinding* CommandBinding = NewObject<URammsMotorCommandBinding>(Made);
			CommandBinding->Axis = Axis;
			Command.Binding = CommandBinding;

			FRammsRtpsProfileEndpoint& State = Made->Endpoints.AddDefaulted_GetRef();
			State.Kind = ERammsRtpsEndpointKind::Publish;
			State.Topic = FString::Printf(TEXT("rammp/%s/motor_state"), Segment);
			State.MessageType = FRammpMotorState::StaticStruct();
			State.Reliability = ERammsRtpsReliability::BestEffort;
			State.RateHz = 20.0f;
			URammsMotorStateBinding* StateBinding = NewObject<URammsMotorStateBinding>(Made);
			StateBinding->Axis = Axis;
			State.Binding = StateBinding;
		};
		AddBoard(ERammpAxisId::DRIVE_LEFT, TEXT("drive_left"));
		AddBoard(ERammpAxisId::DRIVE_RIGHT, TEXT("drive_right"));
		Made->AddToRoot();
		Profile = Made;
	}
	return Profile.Get();
}
