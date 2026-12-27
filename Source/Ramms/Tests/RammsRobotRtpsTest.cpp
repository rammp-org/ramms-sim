// Copyright (c) 2026 RAMMP. MIT License.
//
// The simulator's RTPS robot interface, without a participant:
// - Ramms.RobotRtps.BaseProfile: the RAMMP base profile is the real MIB's topics and types at its 50 Hz.
// - Ramms.RobotRtps.Bindings: the bindings refuse the wrong message type and a missing robot; the odometry and TF
//   bindings, run on a robot, give its pose in the odom frame in REP-103, and agree; odom is where the robot was at the
//   first sample, not where it was bound.
//
// Run: Session Frontend > Automation, "Ramms.RobotRtps".

#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

	#include "Components/SceneComponent.h"
	#include "GameFramework/Actor.h"
	#include "Misc/DateTime.h"
	#include "RammpMessages.h"
	#include "RammsRobotRtps.h"
	#include "RammsRobotRtpsBindings.h"
	#include "RammsRtpsBlueprintLibrary.h"
	#include "RammsRtpsInterfaceComponent.h"
	#include "RammsRtpsInterfaceProfile.h"
	#include "UObject/Package.h"

namespace RammsRobotRtpsTest
{
	bool Near(const FVector& A, const FVector& B, double Tolerance = 1e-6)
	{
		return A.Equals(B, Tolerance);
	}

	/** Same rotation: q and -q are. */
	bool SameRotation(const FQuat& A, const FQuat& B, double Tolerance = 1e-6)
	{
		return A.Equals(B, Tolerance) || A.Equals(-B, Tolerance);
	}
} // namespace RammsRobotRtpsTest

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsRobotRtpsBaseProfileTest, "Ramms.RobotRtps.BaseProfile", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FRammsRobotRtpsBaseProfileTest::RunTest(const FString& Parameters)
{
	// The real MIB's three topics, at its 50 Hz; then its two motor boards' command and state.
	const URammsRtpsInterfaceProfile* Profile = URammsRobotRtpsWorldSubsystem::GetBaseProfile();
	if (!TestNotNull(TEXT("the base profile"), Profile) || !TestEqual(TEXT("three endpoints, and two of each motor board"), Profile->Endpoints.Num(), 7))
	{
		return false;
	}
	TestTrue(TEXT("it is the same object each time"), Profile == URammsRobotRtpsWorldSubsystem::GetBaseProfile());
	struct FExpected
	{
		UScriptStruct* Type;
		const TCHAR*   Topic;
		const TCHAR*   TypeName;
		UClass*		   Binding;
	};
	const FExpected Expected[] = {
		{ FRammpOdometry::StaticStruct(), TEXT("rt/base/odom"), TEXT("nav_msgs::msg::dds_::Odometry_"), URammsBaseOdometryBinding::StaticClass() },
		{ FRammpTFMessage::StaticStruct(), TEXT("rt/tf"), TEXT("tf2_msgs::msg::dds_::TFMessage_"), URammsBaseTfBinding::StaticClass() },
		{ FRammpImu::StaticStruct(), TEXT("rt/base/imu"), TEXT("sensor_msgs::msg::dds_::Imu_"), URammsBaseImuBinding::StaticClass() },
	};
	for (int32 Index = 0; Index < 3; ++Index)
	{
		const FRammsRtpsProfileEndpoint& Endpoint = Profile->Endpoints[Index];
		const FExpected&				 Want = Expected[Index];
		const FString					 What = Want.Topic;
		TestTrue(What + TEXT(": enabled publisher"), Endpoint.bEnabled && Endpoint.Kind == ERammsRtpsEndpointKind::Publish);
		TestEqual(What + TEXT(": 50 Hz"), Endpoint.RateHz, 50.0f);
		TestTrue(What + TEXT(": message type"), Endpoint.MessageType == Want.Type);
		TestTrue(What + TEXT(": binding"), Endpoint.Binding && Endpoint.Binding->GetClass() == Want.Binding);
		TestTrue(What + TEXT(": reliable"), Endpoint.Reliability == ERammsRtpsReliability::Reliable);
		// No topic or type name of its own: the message type's, as the interface component resolves them.
		TestTrue(What + TEXT(": the type's own topic and type name"), Endpoint.Topic.IsEmpty() && Endpoint.TypeName.IsEmpty());
		const FString Topic = URammsRtpsBlueprintLibrary::GetMessageDefaultTopic(Endpoint.MessageType);
		TestEqual(What + TEXT(": topic"), Topic, FString(Want.Topic));
		TestEqual(What + TEXT(": type name"), URammsRtpsBlueprintLibrary::GetMessageTypeName(Endpoint.MessageType, Topic), FString(Want.TypeName));
	}
	const TCHAR* Boards[] = { TEXT("drive_left"), TEXT("drive_right") };
	for (int32 Board = 0; Board < 2; ++Board)
	{
		const FRammsRtpsProfileEndpoint& Command = Profile->Endpoints[3 + 2 * Board];
		const FRammsRtpsProfileEndpoint& State = Profile->Endpoints[4 + 2 * Board];
		const FString					 What = Boards[Board];
		TestTrue(What + TEXT(": its command comes in"), Command.bEnabled && Command.Kind == ERammsRtpsEndpointKind::Subscribe && Command.MessageType == FRammpMotorCommand::StaticStruct());
		TestEqual(What + TEXT(": the command's topic"), Command.Topic, FString::Printf(TEXT("rammp/mib/motor_command/%s"), Boards[Board]));
		TestTrue(What + TEXT(": its state goes out"), State.bEnabled && State.Kind == ERammsRtpsEndpointKind::Publish && State.MessageType == FRammpMotorState::StaticStruct());
		TestEqual(What + TEXT(": the state's topic"), State.Topic, FString::Printf(TEXT("rammp/%s/motor_state"), Boards[Board]));
		TestEqual(What + TEXT(": the state at the real board's 20 Hz"), State.RateHz, 20.0f);
	}
	return !HasAnyErrors();
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsRobotRtpsBindingsTest, "Ramms.RobotRtps.Bindings", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FRammsRobotRtpsBindingsTest::RunTest(const FString& Parameters)
{
	using namespace RammsRobotRtpsTest;
	const URammsRtpsInterfaceProfile* Profile = URammsRobotRtpsWorldSubsystem::GetBaseProfile();
	if (!TestNotNull(TEXT("the base profile"), Profile) || !TestTrue(TEXT("its first three endpoints"), Profile->Endpoints.Num() >= 3))
	{
		return false;
	}

	// A binding refuses another message type, and a robot it cannot use, with a reason.
	URammsRtpsInterfaceComponent* Loose = NewObject<URammsRtpsInterfaceComponent>(GetTransientPackage());
	FString						  Why;
	URammsRtpsBinding*			  WrongType = DuplicateObject<URammsRtpsBinding>(Profile->Endpoints[0].Binding, Loose);
	WrongType->MessageType = FRammpImu::StaticStruct();
	TestFalse(TEXT("odometry refuses an Imu message"), WrongType->Bind(nullptr, Why));
	TestTrue(FString::Printf(TEXT("and says why (%s)"), *Why), Why.Contains(TEXT("Odometry")));
	URammsRtpsBinding* NoRobot = DuplicateObject<URammsRtpsBinding>(Profile->Endpoints[0].Binding, Loose);
	NoRobot->MessageType = FRammpOdometry::StaticStruct();
	Why.Reset();
	TestFalse(TEXT("odometry refuses no robot"), NoRobot->Bind(nullptr, Why));
	TestFalse(TEXT("and says why"), Why.IsEmpty());

	// The odometry and TF bindings on a robot: its "chassis" is base_link, odom is where it was at the first sample
	// (heading only). The bindings read only component transforms, so the robot needs no world (making one would flush
	// the editor's async loading into this test's log).
	AActor*			 Robot = NewObject<AActor>(GetTransientPackage(), NAME_None, RF_Transient);
	USceneComponent* Chassis = NewObject<USceneComponent>(Robot, TEXT("chassis"));
	Robot->SetRootComponent(Chassis);
	const FVector  Start(1000.0, 2000.0, 30.0);
	const FRotator StartHeading(0.0, 30.0, 0.0);
	Robot->SetActorLocationAndRotation(FVector(-500.0, 40.0, 80.0), FRotator(0.0, -70.0, 0.0)); // where it is bound

	URammsRtpsInterfaceComponent* Interface = NewObject<URammsRtpsInterfaceComponent>(Robot, TEXT("RammsRtpsInterface"));
	auto						  Copy = [&](int32 Index) {
		 URammsRtpsBinding* Binding = DuplicateObject<URammsRtpsBinding>(Profile->Endpoints[Index].Binding, Interface);
		 Binding->MessageType = Profile->Endpoints[Index].MessageType;
		 return Binding;
	};
	URammsRtpsBinding* Odometry = Copy(0);
	URammsRtpsBinding* Tf = Copy(1);
	URammsRtpsBinding* Imu = Copy(2);
	Why.Reset();
	TestTrue(FString::Printf(TEXT("odometry binds to the robot (%s)"), *Why), Odometry->Bind(Robot, Why));
	TestTrue(FString::Printf(TEXT("TF binds to the robot (%s)"), *Why), Tf->Bind(Robot, Why));
	Why.Reset();
	TestFalse(TEXT("the IMU does not: the robot has none"), Imu->Bind(Robot, Why));
	TestTrue(FString::Printf(TEXT("and says so (%s)"), *Why), Why.Contains(TEXT("IMU")));

	// Moved after it was bound, before its first sample (settled by physics, or driven before it was possessed).
	Robot->SetActorLocationAndRotation(Start, StartHeading);
	FInstancedStruct Message;
	Message.InitializeAs(FRammpOdometry::StaticStruct());
	if (TestTrue(TEXT("odometry fills at the start"), Odometry->Fill(Message)))
	{
		const FRammpOdometry& Odom = Message.Get<FRammpOdometry>();
		TestTrue(TEXT("at the odom origin"), Near(Odom.pose.pose.position, FVector::ZeroVector));
		TestEqual(TEXT("frame_id"), Odom.header.frame_id, FString(TEXT("odom")));
		TestEqual(TEXT("child_frame_id"), Odom.child_frame_id, FString(TEXT("base_link")));
		TestTrue(TEXT("stamped with the wall clock"), FMath::Abs(Odom.header.stamp.sec - FDateTime::UtcNow().ToUnixTimestamp()) <= 2);
	}
	Message.InitializeAs(FRammpTFMessage::StaticStruct());
	if (TestTrue(TEXT("TF fills at the start"), Tf->Fill(Message)) && TestEqual(TEXT("one transform at the start"), Message.Get<FRammpTFMessage>().transforms.Num(), 1))
	{
		TestTrue(TEXT("TF at the odom origin too"), Near(Message.Get<FRammpTFMessage>().transforms[0].transform.translation, FVector::ZeroVector));
	}

	// 100 cm ahead and 50 cm to the right of where it started, turned 90 degrees right: in ROS's odom frame (x ahead,
	// y left, metres) that is (1, -0.5, 0), heading -90 degrees.
	Robot->SetActorLocationAndRotation(Start + StartHeading.RotateVector(FVector(100.0, 50.0, 0.0)), StartHeading + FRotator(0.0, 90.0, 0.0));
	const FQuat RightTurn(FVector::UnitZ(), FMath::DegreesToRadians(-90.0)); // in ROS's right-handed frame
	Message.InitializeAs(FRammpOdometry::StaticStruct());
	if (TestTrue(TEXT("odometry fills after the move"), Odometry->Fill(Message)))
	{
		const FRammpOdometry& Odom = Message.Get<FRammpOdometry>();
		const FVector		  Position = Odom.pose.pose.position;
		const FQuat			  Orientation = Odom.pose.pose.orientation;
		TestTrue(FString::Printf(TEXT("position (1, -0.5, 0) m: %s"), *Position.ToString()), Near(Position, FVector(1.0, -0.5, 0.0)));
		TestTrue(FString::Printf(TEXT("heading -90 degrees: %s"), *Orientation.ToString()), SameRotation(Orientation, RightTurn));
	}
	// TF agrees with odometry: the same odom frame.
	Message.InitializeAs(FRammpTFMessage::StaticStruct());
	if (TestTrue(TEXT("TF fills"), Tf->Fill(Message)) && TestEqual(TEXT("one transform"), Message.Get<FRammpTFMessage>().transforms.Num(), 1))
	{
		const FRammpTransformStamped& T = Message.Get<FRammpTFMessage>().transforms[0];
		TestEqual(TEXT("odom ->"), T.header.frame_id, FString(TEXT("odom")));
		TestEqual(TEXT("-> base_link"), T.child_frame_id, FString(TEXT("base_link")));
		TestTrue(TEXT("the same translation as odometry"), Near(T.transform.translation, FVector(1.0, -0.5, 0.0)));
		TestTrue(TEXT("the same rotation"), SameRotation(T.transform.rotation, RightTurn));
	}
	return !HasAnyErrors();
}

#endif
