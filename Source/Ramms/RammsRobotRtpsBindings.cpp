// Copyright (c) 2026 RAMMP. MIT License.

#include "RammsRobotRtpsBindings.h"

#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Ramms.h"
#include "RammpMessages.h"
#include "RammsIMUSensorComponent.h"
#include "RammsImuMath.h"
#include "RammsMotorBoards.h"
#include "RammsRobotBaseComponent.h"
#include "RammsRobotRtps.h"
#include "RammsRtpsRosLibrary.h"

// --- Base body -------------------------------------------------------------------------------------------------------

bool URammsBaseBodyBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	if (!Robot)
	{
		Why = TEXT("no robot");
		return false;
	}
	USceneComponent* Found = nullptr;
	if (!BaseBodyName.IsNone())
	{
		TInlineComponentArray<USceneComponent*> Scene(Robot);
		for (USceneComponent* Candidate : Scene)
		{
			if (Candidate && Candidate->GetFName() == BaseBodyName)
			{
				Found = Candidate;
				break;
			}
		}
	}
	Body = Found ? Found : Robot->GetRootComponent();
	RobotBase = Robot->FindComponentByClass<URammsRobotBaseComponent>();
	if (!Body.IsValid())
	{
		Why = TEXT("the robot has no base body");
		return false;
	}
	if (!Found && !BaseBodyName.IsNone())
	{
		UE_LOG(LogRamms, Log, TEXT("%s: %s has no component named %s: base_link is the actor's root (%s)"), *GetClass()->GetName(), *Robot->GetName(),
			*BaseBodyName.ToString(), *Body->GetName());
	}
	OdomOrigin.Reset();
	return true;
}

bool URammsBaseBodyBinding::PoseInOdom(FTransform& Out)
{
	const USceneComponent* Base = Body.Get();
	if (!Base)
	{
		return false;
	}
	if (!OdomOrigin.IsSet())
	{
		UWorld*						   World = Base->GetWorld();
		URammsRobotRtpsWorldSubsystem* Worlds = World ? World->GetSubsystem<URammsRobotRtpsWorldSubsystem>() : nullptr;
		OdomOrigin = Worlds ? Worlds->GetOdomOrigin(Base) : URammsRobotRtpsWorldSubsystem::OdomOriginAt(Base);
	}
	Out = Base->GetComponentTransform().GetRelativeTransform(OdomOrigin.GetValue());
	return true;
}

double URammsBaseBodyBinding::PoseTime() const
{
	if (const URammsRobotBaseComponent* Base = RobotBase.Get())
	{
		const double T = Base->GetTransformTime();
		if (T >= 0.0)
		{
			return T;
		}
	}
	const UWorld* World = Body.IsValid() ? Body->GetWorld() : nullptr;
	return World ? World->GetTimeSeconds() : 0.0;
}

// --- Odometry --------------------------------------------------------------------------------------------------------

bool URammsBaseOdometryBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	Restart();
	return ExpectMessageType(FRammpOdometry::StaticStruct(), Why) && Super::Bind_Implementation(Robot, Why);
}

void URammsBaseOdometryBinding::Resumed_Implementation()
{
	Restart(); // no twist differenced across the pause, and none from before it
}

void URammsBaseOdometryBinding::Restart()
{
	bHavePrevious = false;
	LinearBody = FVector::ZeroVector;
	AngularBody = FVector::ZeroVector;
}

bool URammsBaseOdometryBinding::Fill_Implementation(FInstancedStruct& Message)
{
	FRammpOdometry*		   Odom = Message.GetMutablePtr<FRammpOdometry>();
	const USceneComponent* Base = Body.Get();
	FTransform			   InOdom;
	if (!Odom || !Base || !PoseInOdom(InOdom))
	{
		return false;
	}
	const FTransform Pose = Base->GetComponentTransform();
	const double	 Time = PoseTime();
	// A pause (not possessed) restarts the differencing through Resumed; a slow rate or a hitch is differenced across, as
	// the average over the interval. A clock that went back (the physics was reset) restarts it.
	if (bHavePrevious && Time < PreviousTime)
	{
		Restart();
	}
	if (bHavePrevious && Time > PreviousTime)
	{
		const double  Dt = Time - PreviousTime;
		const FVector LinearWorld = (Pose.GetLocation() - PreviousPose.GetLocation()) / Dt;
		const FVector AngularWorld = RammsImuMath::AngularVelocityBetween(PreviousPose.GetRotation(), Pose.GetRotation(), Dt);
		LinearBody = Pose.GetRotation().UnrotateVector(LinearWorld);
		AngularBody = Pose.GetRotation().UnrotateVector(AngularWorld);
	}
	if (!bHavePrevious || Time > PreviousTime)
	{
		PreviousPose = Pose;
		PreviousTime = Time;
		bHavePrevious = true;
	}

	Odom->header = URammsRtpsRosLibrary::MakeHeader(OdomFrame);
	Odom->child_frame_id = BaseFrame;
	Odom->pose.pose.position = URammsRtpsRosLibrary::ToRosPosition(InOdom.GetLocation());
	Odom->pose.pose.orientation = URammsRtpsRosLibrary::ToRosQuaternion(InOdom.GetRotation());
	Odom->twist.twist.linear = URammsRtpsRosLibrary::ToRosVector(LinearBody, 0.01);
	Odom->twist.twist.angular = URammsRtpsRosLibrary::ToRosAngularVelocity(AngularBody);
	return true;
}

// --- TF --------------------------------------------------------------------------------------------------------------

bool URammsBaseTfBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	return ExpectMessageType(FRammpTFMessage::StaticStruct(), Why) && Super::Bind_Implementation(Robot, Why);
}

bool URammsBaseTfBinding::Fill_Implementation(FInstancedStruct& Message)
{
	FRammpTFMessage* Tf = Message.GetMutablePtr<FRammpTFMessage>();
	FTransform		 InOdom;
	if (!Tf || !PoseInOdom(InOdom))
	{
		return false;
	}
	FRammpTransformStamped& OdomToBase = Tf->transforms.AddDefaulted_GetRef();
	OdomToBase.header = URammsRtpsRosLibrary::MakeHeader(OdomFrame);
	OdomToBase.child_frame_id = BaseFrame;
	OdomToBase.transform.translation = URammsRtpsRosLibrary::ToRosPosition(InOdom.GetLocation());
	OdomToBase.transform.rotation = URammsRtpsRosLibrary::ToRosQuaternion(InOdom.GetRotation());
	return true;
}

// --- IMU -------------------------------------------------------------------------------------------------------------

bool URammsBaseImuBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	if (!ExpectMessageType(FRammpImu::StaticStruct(), Why))
	{
		return false;
	}
	Imu.Reset();
	LastTimestamp = -1.0f;
	if (Robot)
	{
		TInlineComponentArray<URammsIMUSensorComponent*> Imus(Robot);
		for (URammsIMUSensorComponent* Candidate : Imus)
		{
			if (ImuComponentName.IsNone() || Candidate->GetFName() == ImuComponentName)
			{
				Imu = Candidate;
				break;
			}
		}
	}
	if (!Imu.IsValid())
	{
		Why = ImuComponentName.IsNone() ? TEXT("the robot has no IMU sensor component") : FString::Printf(TEXT("the robot has no IMU named %s"), *ImuComponentName.ToString());
		return false;
	}
	return true;
}

bool URammsBaseImuBinding::Fill_Implementation(FInstancedStruct& Message)
{
	FRammpImu*						Msg = Message.GetMutablePtr<FRammpImu>();
	const URammsIMUSensorComponent* Sensor = Imu.Get();
	if (!Msg || !Sensor)
	{
		return false;
	}
	const FIMUSensorData Data = Sensor->GetIMUData();
	if (Data.Timestamp == LastTimestamp)
	{
		return false; // no new measurement since the last sample
	}
	LastTimestamp = Data.Timestamp;
	Msg->header = URammsRtpsRosLibrary::MakeHeader(Frame);
	Msg->orientation = URammsRtpsRosLibrary::ToRosQuaternion(Data.Orientation);
	Msg->angular_velocity = URammsRtpsRosLibrary::ToRosAngularVelocity(Data.AngularVelocity * (UE_DOUBLE_PI / 180.0)); // deg/s -> rad/s
	Msg->linear_acceleration = URammsRtpsRosLibrary::ToRosVector(Data.LinearAcceleration, 0.01);					   // cm/s^2 -> m/s^2
	// Covariances all zero: not known (sensor_msgs/Imu).
	return true;
}

// --- Motor boards ----------------------------------------------------------------------------------------------------

bool URammsMotorBoardBinding::BindBoard(AActor* Robot, const UScriptStruct* Expected, FString& Why)
{
	if (!ExpectMessageType(Expected, Why))
	{
		return false;
	}
	URammsMotorBoardsDriveMode* Found = Robot ? Robot->FindComponentByClass<URammsMotorBoardsDriveMode>() : nullptr;
	if (!Found)
	{
		Why = TEXT("the robot has no motor boards (URammsMotorBoardsDriveMode)");
		return false;
	}
	if (!Found->HasBoard(Axis))
	{
		const UEnum* Enum = StaticEnum<ERammpAxisId>();
		Why = FString::Printf(TEXT("the robot's motor boards have no %s board"),
			Enum ? *Enum->GetNameStringByValue(static_cast<int64>(Axis)) : TEXT("such"));
		return false;
	}
	Boards = Found;
	return true;
}

bool URammsMotorCommandBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	return BindBoard(Robot, FRammpMotorCommand::StaticStruct(), Why);
}

void URammsMotorCommandBinding::Consume_Implementation(const FInstancedStruct& Message)
{
	const FRammpMotorCommand* Command = Message.GetPtr<FRammpMotorCommand>();
	if (URammsMotorBoardsDriveMode* Target = Boards.Get(); Target && Command)
	{
		Target->ReceiveCommand(Axis, *Command);
	}
}

void URammsMotorCommandBinding::Unbind_Implementation()
{
	if (URammsMotorBoardsDriveMode* Target = Boards.Get())
	{
		Target->CommandsStopped();
	}
	Boards.Reset();
}

bool URammsMotorStateBinding::Bind_Implementation(AActor* Robot, FString& Why)
{
	return BindBoard(Robot, FRammpMotorState::StaticStruct(), Why);
}

bool URammsMotorStateBinding::Fill_Implementation(FInstancedStruct& Message)
{
	FRammpMotorState*			Msg = Message.GetMutablePtr<FRammpMotorState>();
	URammsMotorBoardsDriveMode* Source = Boards.Get();
	return Msg && Source && Source->MakeState(Axis, *Msg);
}
