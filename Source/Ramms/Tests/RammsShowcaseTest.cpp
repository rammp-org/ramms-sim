// Copyright (c) 2026 RAMMP. MIT License.
//
// The curb showcase (Source/Ramms/Showcase), without a robot:
// - Ramms.Showcase.ResolveStation: ?Station= wins over ramms.Showcase.Station, which wins over the first station; a
//   request naming no station is skipped with a warning; ids compare as names.
// - Ramms.Showcase.Controls: the controls a robot gets (caption, station, prev / next / go, camera) with the stations
//   and cameras of the world; the camera choice steps round Robot, Auto and each camera; the caption is a prompt on
//   arrival; without the showcase's game mode the station is ramms.Showcase.Station's.
// - Ramms.Showcase.Camera: a station's path progress, a camera's Auto range, the eased dolly.
//
// Run: Session Frontend > Automation, "Ramms.Showcase".

#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS

	#include "Components/SceneComponent.h"
	#include "Engine/Engine.h"
	#include "Engine/World.h"
	#include "GameFramework/Actor.h"
	#include "Misc/ScopeExit.h"
	#include "RammsControlTypes.h"
	#include "Showcase/RammsShowcaseCamera.h"
	#include "Showcase/RammsShowcaseComponent.h"
	#include "Showcase/RammsShowcaseGameMode.h"
	#include "Showcase/RammsShowcaseStation.h"

namespace RammsShowcaseTest
{
	struct FScratchWorld
	{
		UWorld* World = nullptr;

		FScratchWorld()
		{
			World = UWorld::CreateWorld(EWorldType::Game, false);
			FWorldContext& Context = GEngine->CreateNewWorldContext(EWorldType::Game);
			Context.SetCurrentWorld(World);
		}

		~FScratchWorld()
		{
			World->DestroyWorld(false);
			GEngine->DestroyWorldContext(World);
		}

		template <typename T>
		T* Spawn(const FVector& Location, const FRotator& Rotation = FRotator::ZeroRotator)
		{
			FActorSpawnParameters Params;
			Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
			return World->SpawnActor<T>(Location, Rotation, Params);
		}
	};

	ARammsShowcaseStation* AddStation(FScratchWorld& Scratch, const TCHAR* Id, int32 Order, const TCHAR* Title)
	{
		ARammsShowcaseStation* Station = Scratch.Spawn<ARammsShowcaseStation>(FVector(1000.0 * Order, 0, 0));
		Station->StationId = FName(Id);
		Station->Order = Order;
		Station->Title = FText::FromString(Title);
		Station->Caption = FText::FromString(FString::Printf(TEXT("%s: what to watch"), Title));
		return Station;
	}

	const FRammsControlAxis* Find(const FRammsControlSurface& Surface, const TCHAR* Id)
	{
		return Surface.Axes.FindByPredicate([Id](const FRammsControlAxis& Axis) { return Axis.Id == FName(Id); });
	}

	/** Puts ramms.Showcase.Station back when it goes. */
	struct FConsoleStationGuard
	{
		FString Was = ARammsShowcaseGameMode::GetConsoleStation();
		~FConsoleStationGuard() { ARammsShowcaseGameMode::SetConsoleStation(Was); }
	};
} // namespace RammsShowcaseTest

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsShowcaseResolveTest, "Ramms.Showcase.ResolveStation", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FRammsShowcaseResolveTest::RunTest(const FString& Parameters)
{
	const TArray<FName> Ids = { FName(TEXT("S0")), FName(TEXT("S4")), FName(TEXT("S8")) };
	FString				Warning;

	TestEqual(TEXT("the URL's station"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT("S8"), TEXT("S4"), Warning), 2);
	TestTrue(TEXT("no warning for a station there is"), Warning.IsEmpty());
	TestEqual(TEXT("the console's, with no URL option"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT(""), TEXT("S4"), Warning), 1);
	TestEqual(TEXT("ids compare as names"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT(" s8 "), TEXT(""), Warning), 2);
	TestEqual(TEXT("the first, with neither"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT(""), TEXT(""), Warning), 0);
	TestTrue(TEXT("no warning with neither"), Warning.IsEmpty());

	TestEqual(TEXT("an unknown URL station falls to the console's"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT("X9"), TEXT("S4"), Warning), 1);
	TestTrue(TEXT("and says so"), Warning.Contains(TEXT("?Station=X9")));
	TestEqual(TEXT("both unknown: the first"), ARammsShowcaseGameMode::ResolveStationIndex(Ids, TEXT("X9"), TEXT("Y9"), Warning), 0);
	TestTrue(TEXT("both named in the warning"), Warning.Contains(TEXT("X9")) && Warning.Contains(TEXT("Y9")));
	TestEqual(TEXT("no stations: none"), ARammsShowcaseGameMode::ResolveStationIndex({}, TEXT("S0"), TEXT(""), Warning), static_cast<int32>(INDEX_NONE));
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsShowcaseControlsTest, "Ramms.Showcase.Controls", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FRammsShowcaseControlsTest::RunTest(const FString& Parameters)
{
	using namespace RammsShowcaseTest;
	FConsoleStationGuard Guard;
	FScratchWorld		 Scratch;

	// Spawned out of order: they are offered by Order.
	ARammsShowcaseStation* B = AddStation(Scratch, TEXT("S8"), 2, TEXT("8 in curb"));
	ARammsShowcaseStation* A = AddStation(Scratch, TEXT("S0"), 1, TEXT("6 in curb"));
	ARammsShowcaseCamera*  Side = Scratch.Spawn<ARammsShowcaseCamera>(FVector(1500, 400, 100));
	Side->Label = FText::FromString(TEXT("Side"));
	ARammsShowcaseCamera* Dolly = Scratch.Spawn<ARammsShowcaseCamera>(FVector(1500, -400, 100));
	Dolly->Label = FText::FromString(TEXT("Dolly"));
	B->Cameras = { Side, Dolly };

	AActor*					 Robot = Scratch.Spawn<AActor>(FVector::ZeroVector);
	URammsShowcaseComponent* Showcase = NewObject<URammsShowcaseComponent>(Robot, TEXT("Showcase"));
	Showcase->RegisterComponent();

	// No showcase game mode here: the station is ramms.Showcase.Station's.
	ARammsShowcaseGameMode::SetConsoleStation(TEXT("S8"));
	Showcase->Refresh();
	TestTrue(TEXT("the console's station"), Showcase->GetStation() == B);

	FRammsControlSurface Surface;
	Showcase->DescribeControls(Surface);
	for (const TCHAR* Id : { TEXT("showcase.caption"), TEXT("showcase.station"), TEXT("showcase.prev"), TEXT("showcase.next"), TEXT("showcase.go"), TEXT("showcase.camera") })
	{
		const FRammsControlAxis* Axis = Find(Surface, Id);
		if (TestNotNull(FString::Printf(TEXT("%s offered"), Id), Axis))
		{
			TestTrue(FString::Printf(TEXT("%s in the Showcase group"), Id), Axis->Group == FName(TEXT("Showcase")));
		}
	}
	const FRammsControlAxis* Caption = Find(Surface, TEXT("showcase.caption"));
	const FRammsControlAxis* Stations = Find(Surface, TEXT("showcase.station"));
	const FRammsControlAxis* Camera = Find(Surface, TEXT("showcase.camera"));
	if (!Caption || !Stations || !Camera)
	{
		return false;
	}
	TestTrue(TEXT("the caption is Text"), Caption->Kind == ERammsControlKind::Text);
	TestEqual(TEXT("named for the station"), Caption->DisplayName.ToString(), FString(TEXT("8 in curb")));
	TestEqual(TEXT("two stations offered"), Stations->EnumLabels.Num(), 2);
	if (Stations->EnumLabels.Num() == 2)
	{
		TestEqual(TEXT("by Order, numbered"), Stations->EnumLabels[0].ToString(), FString(TEXT("1. 6 in curb")));
		TestEqual(TEXT("the second"), Stations->EnumLabels[1].ToString(), FString(TEXT("2. 8 in curb")));
	}
	TestEqual(TEXT("the running station staged"), Stations->DefaultValue, 1.0f);
	TestEqual(TEXT("Robot, Auto and two cameras"), Camera->EnumLabels.Num(), 4);
	if (Camera->EnumLabels.Num() == 4)
	{
		TestEqual(TEXT("a camera by its label"), Camera->EnumLabels[3].ToString(), FString(TEXT("Dolly")));
	}

	// The caption: the station's words, a prompt on arrival.
	FText Words;
	TestTrue(TEXT("caption readable"), Showcase->ReadControlText(Showcase->CaptionId(), Words));
	TestEqual(TEXT("the station's caption"), Words.ToString(), B->Caption.ToString());
	float Severity = -1.0f;
	TestTrue(TEXT("caption severity readable"), Showcase->ReadControl(Showcase->CaptionId(), Severity));
	TestEqual(TEXT("a prompt on arrival"), Severity, 1.0f);
	Showcase->CaptionPromptSeconds = 0.0f;
	Showcase->ReadControl(Showcase->CaptionId(), Severity);
	TestEqual(TEXT("information after"), Severity, 0.0f);

	// The camera choice steps round Robot, Auto, Side, Dolly; a choice past them is refused.
	float Choice = -1.0f;
	Showcase->ReadControl(Showcase->CameraId(), Choice);
	TestEqual(TEXT("the robot's view first"), Choice, 0.0f);
	for (const float Want : { 1.0f, 2.0f, 3.0f, 0.0f })
	{
		TestTrue(TEXT("stepped"), Showcase->TriggerControl(Showcase->CameraId()));
		Showcase->ReadControl(Showcase->CameraId(), Choice);
		TestEqual(TEXT("the next choice"), Choice, Want);
	}
	TestTrue(TEXT("set to a camera"), Showcase->ApplyControl(Showcase->CameraId(), 3.0f));
	TestEqual(TEXT("the Dolly"), Showcase->GetCameraChoice(), 3);
	TestFalse(TEXT("no fifth choice"), Showcase->ApplyControl(Showcase->CameraId(), 4.0f));

	// The station choice only stages; stepping wraps.
	TestTrue(TEXT("staged"), Showcase->ApplyControl(Showcase->StationControlId(), 0.0f));
	float Staged = -1.0f;
	Showcase->ReadControl(Showcase->StationControlId(), Staged);
	TestEqual(TEXT("the first staged"), Staged, 0.0f);
	TestFalse(TEXT("no third station"), Showcase->ApplyControl(Showcase->StationControlId(), 2.0f));
	Showcase->TriggerControl(Showcase->StationControlId());
	Showcase->ReadControl(Showcase->StationControlId(), Staged);
	TestEqual(TEXT("stepped to the second"), Staged, 1.0f);
	Showcase->TriggerControl(Showcase->StationControlId());
	Showcase->ReadControl(Showcase->StationControlId(), Staged);
	TestEqual(TEXT("and round to the first"), Staged, 0.0f);

	// Progress: along the station's path, from its start, measured at the robot's base body (a "chassis" component
	// here), not the actor, which a simulated robot leaves where it was spawned.
	TestNotNull(TEXT("progress offered"), Find(Surface, TEXT("showcase.progress")));
	float Along = 0.0f;
	TestTrue(TEXT("progress readable"), Showcase->ReadControl(Showcase->ProgressId(), Along));
	TestEqual(TEXT("the actor, with no base body"), Along, -2000.0f, 1e-3f); // B stands at x = 2000
	USceneComponent* Root = NewObject<USceneComponent>(Robot, TEXT("Root"));
	Robot->SetRootComponent(Root);
	Root->RegisterComponent();
	USceneComponent* Chassis = NewObject<USceneComponent>(Robot, TEXT("chassis"));
	Chassis->SetupAttachment(Root);
	Chassis->RegisterComponent();
	Chassis->SetWorldLocation(FVector(2300.0, 40.0, 10.0));
	Showcase->ReadControl(Showcase->ProgressId(), Along);
	TestEqual(TEXT("the chassis, 300 cm along"), Along, 300.0f, 1e-3f);

	// Usable while the robot is stopped.
	TestTrue(TEXT("allowed while stopped"), Showcase->AllowsControlWhileStopped(Showcase->NextId()));
	(void)A;
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsShowcaseCameraTest, "Ramms.Showcase.Camera", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FRammsShowcaseCameraTest::RunTest(const FString& Parameters)
{
	using namespace RammsShowcaseTest;
	FScratchWorld Scratch;

	// A station turned 90 deg: its path runs along world +Y.
	ARammsShowcaseStation* Station = Scratch.Spawn<ARammsShowcaseStation>(FVector(100, 200, 0), FRotator(0, 90, 0));
	TestEqual(TEXT("progress along the path"), Station->Progress(FVector(100, 500, 30)), 300.0, 1e-6);
	TestEqual(TEXT("across it counts nothing"), Station->Progress(FVector(400, 200, 0)), 0.0, 1e-6);
	TestEqual(TEXT("behind the start is negative"), Station->Progress(FVector(100, 150, 0)), -50.0, 1e-6);

	ARammsShowcaseCamera* Camera = Scratch.Spawn<ARammsShowcaseCamera>(FVector(0, 0, 100));
	Camera->ActiveFrom = 100.0f;
	Camera->ActiveTo = 300.0f;
	TestTrue(TEXT("inside its range"), Camera->IsActiveAt(200.0));
	TestTrue(TEXT("at its ends"), Camera->IsActiveAt(100.0) && Camera->IsActiveAt(300.0));
	TestFalse(TEXT("before it"), Camera->IsActiveAt(99.0));
	Camera->ActiveTo = -1.0f;
	TestFalse(TEXT("an empty range is never Auto's"), Camera->IsActiveAt(0.0));

	Camera->DollyOffset = FVector(400, 0, 0);
	Camera->DollySeconds = 4.0f;
	Camera->bTrackRobot = false;
	Camera->StartShot(nullptr);
	TestTrue(TEXT("the dolly starts where it was placed"), Camera->DollyLocationAt(0.0f).Equals(FVector(0, 0, 100), 1e-3));
	TestTrue(TEXT("half way at half time (eased in and out)"), Camera->DollyLocationAt(2.0f).Equals(FVector(200, 0, 100), 1e-3));
	TestTrue(TEXT("slow at first"), Camera->DollyLocationAt(0.4f).X < 40.0);
	TestTrue(TEXT("and stays at the end"), Camera->DollyLocationAt(9.0f).Equals(FVector(400, 0, 100), 1e-3));
	Camera->SetActorLocation(FVector(250, 0, 100));
	Camera->EndShot();
	TestTrue(TEXT("back where it was placed"), Camera->GetActorLocation().Equals(FVector(0, 0, 100), 1e-3));
	return true;
}

#endif // WITH_DEV_AUTOMATION_TESTS
