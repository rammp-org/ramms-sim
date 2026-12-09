// Copyright (c) 2026 RAMMP. MIT License.

#include "Showcase/RammsShowcaseComponent.h"

#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "RammsRobotSelection.h"
#include "Showcase/RammsShowcaseCamera.h"
#include "Showcase/RammsShowcaseGameMode.h"
#include "Showcase/RammsShowcaseStation.h"

DEFINE_LOG_CATEGORY_STATIC(LogRammsShowcaseControls, Log, All);

URammsShowcaseComponent::URammsShowcaseComponent()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.bStartWithTickEnabled = false; // from BeginPlay, once there are stations
}

void URammsShowcaseComponent::BeginPlay()
{
	Super::BeginPlay();
	Refresh();
	ArrivedAt = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
	SetComponentTickEnabled(Stations.Num() > 0);
}

void URammsShowcaseComponent::Refresh()
{
	Stations.Reset();
	for (ARammsShowcaseStation* Each : ARammsShowcaseStation::GetStations(GetWorld()))
	{
		Stations.Add(Each);
	}
	Station = nullptr;
	if (const ARammsShowcaseGameMode* Mode = GetWorld() ? GetWorld()->GetAuthGameMode<ARammsShowcaseGameMode>() : nullptr)
	{
		Station = Mode->GetActiveStation();
	}
	if (!Station && Stations.Num() > 0)
	{
		// Not started by the showcase's game mode: the station ramms.Showcase.Station names, else the first.
		TArray<FName> Ids;
		for (const ARammsShowcaseStation* Each : Stations)
		{
			Ids.Add(Each->StationId);
		}
		FString Unused;
		Station = Stations[ARammsShowcaseGameMode::ResolveStationIndex(Ids, FString(), ARammsShowcaseGameMode::GetConsoleStation(), Unused)];
	}
	Staged = Stations.IndexOfByKey(Station);
	CameraIndex = INDEX_NONE;
}

APawn* URammsShowcaseComponent::GetPawn() const
{
	return Cast<APawn>(GetOwner());
}

USceneComponent* URammsShowcaseComponent::FindBaseBody() const
{
	if (BaseBody.IsValid())
	{
		return BaseBody.Get();
	}
	const AActor* Owner = GetOwner();
	if (!Owner)
	{
		return nullptr;
	}
	TInlineComponentArray<USceneComponent*> Scene(Owner);
	for (const FName& Name : BaseBodyNames)
	{
		for (USceneComponent* Candidate : Scene)
		{
			if (Candidate && Candidate->GetFName() == Name)
			{
				BaseBody = Candidate;
				return Candidate;
			}
		}
	}
	return Owner->GetRootComponent(); // not kept: the named body may not exist yet
}

FVector URammsShowcaseComponent::GetBaseLocation() const
{
	if (const USceneComponent* Body = FindBaseBody())
	{
		return Body->GetComponentLocation();
	}
	return GetOwner() ? GetOwner()->GetActorLocation() : FVector::ZeroVector;
}

double URammsShowcaseComponent::GetProgress() const
{
	return Station ? Station->Progress(GetBaseLocation()) : 0.0;
}

bool URammsShowcaseComponent::StartAt(const ARammsShowcaseStation* Target) const
{
	UWorld* World = GetWorld();
	if (!Target || !World)
	{
		return false;
	}
	// The level starts again with the same robot (?Robot= alone), so the station goes by the console variable.
	ARammsShowcaseGameMode::SetConsoleStation(Target->StationId.ToString());
	FString Robot;
	if (const URammsRobotSelectionSubsystem* Selection = World->GetSubsystem<URammsRobotSelectionSubsystem>())
	{
		Robot = Selection->GetActiveChoice().GetId();
	}
	UE_LOG(LogRammsShowcaseControls, Log, TEXT("[Showcase] to station %s with robot '%s'"), *Target->StationId.ToString(), *Robot);
	return URammsRobotCatalog::RestartWithRobot(World, Robot);
}

bool URammsShowcaseComponent::GoToStationAt(int32 Delta)
{
	const int32 Num = Stations.Num();
	if (Num == 0)
	{
		return false;
	}
	const int32 From = FMath::Max(Stations.IndexOfByKey(Station), 0);
	return StartAt(Stations[((From + Delta) % Num + Num) % Num]);
}

bool URammsShowcaseComponent::GoToStaged()
{
	return Stations.IsValidIndex(Staged) && StartAt(Stations[Staged]);
}

ARammsShowcaseCamera* URammsShowcaseComponent::CameraAt(int32 Index) const
{
	return Station && Station->Cameras.IsValidIndex(Index) ? Station->Cameras[Index].Get() : nullptr;
}

ARammsShowcaseCamera* URammsShowcaseComponent::AutoCamera(double Progress) const
{
	if (Station)
	{
		for (ARammsShowcaseCamera* Camera : Station->Cameras)
		{
			if (Camera && Camera->IsActiveAt(Progress))
			{
				return Camera;
			}
		}
	}
	return nullptr;
}

int32 URammsShowcaseComponent::GetCameraChoice() const
{
	switch (View)
	{
		case ERammsShowcaseView::Auto:
			return 1;
		case ERammsShowcaseView::Camera:
			return 2 + CameraIndex;
		default:
			return 0;
	}
}

bool URammsShowcaseComponent::SetCameraChoice(int32 Choice)
{
	const int32 NumCameras = Station ? Station->Cameras.Num() : 0;
	if (Choice < 0 || Choice >= 2 + NumCameras)
	{
		return false;
	}
	View = Choice == 0 ? ERammsShowcaseView::Robot : Choice == 1 ? ERammsShowcaseView::Auto
																 : ERammsShowcaseView::Camera;
	CameraIndex = Choice >= 2 ? Choice - 2 : INDEX_NONE;
	bViewApplied = false; // the next tick applies it, blended
	return true;
}

bool URammsShowcaseComponent::CaptionIsPrompt() const
{
	const UWorld* World = GetWorld();
	return Station && !Station->Caption.IsEmpty() && World && World->GetTimeSeconds() - ArrivedAt < CaptionPromptSeconds;
}

void URammsShowcaseComponent::DescribeControls(FRammsControlSurface& OutSurface) const
{
	FRammsControlAxis Caption;
	Caption.Id = CaptionId();
	Caption.Group = GroupName();
	Caption.DisplayName = Station && !Station->Title.IsEmpty() ? Station->Title : NSLOCTEXT("RammsShowcase", "Caption", "Showcase");
	Caption.Kind = ERammsControlKind::Text;
	Caption.Units = ERammsControlUnits::None;
	Caption.bReadOnly = true;
	Caption.Order = 0;
	OutSurface.Add(Caption);

	if (Stations.Num() == 0)
	{
		return;
	}

	FRammsControlAxis Choice;
	Choice.Id = StationControlId();
	Choice.Group = GroupName();
	Choice.DisplayName = NSLOCTEXT("RammsShowcase", "Station", "Station");
	Choice.Kind = ERammsControlKind::Enum;
	Choice.Units = ERammsControlUnits::None;
	Choice.Order = 1;
	for (int32 i = 0; i < Stations.Num(); ++i)
	{
		const ARammsShowcaseStation* Each = Stations[i];
		const FText					 Title = Each->Title.IsEmpty() ? FText::FromName(Each->StationId) : Each->Title;
		Choice.EnumLabels.Add(FText::Format(NSLOCTEXT("RammsShowcase", "StationLabel", "{0}. {1}"), FText::AsNumber(i + 1), Title));
	}
	Choice.Range = FVector2D(0.0, Stations.Num() - 1);
	Choice.DefaultValue = static_cast<float>(FMath::Max(Staged, 0));
	OutSurface.Add(Choice);

	const auto Action = [&OutSurface](FName Id, const FText& Name, int32 Order) {
		FRammsControlAxis Axis;
		Axis.Id = Id;
		Axis.Group = GroupName();
		Axis.DisplayName = Name;
		Axis.Kind = ERammsControlKind::Action;
		Axis.Units = ERammsControlUnits::None;
		Axis.bReadback = false;
		Axis.Order = Order;
		OutSurface.Add(Axis);
	};
	Action(PrevId(), NSLOCTEXT("RammsShowcase", "Prev", "Previous station"), 2);
	Action(NextId(), NSLOCTEXT("RammsShowcase", "Next", "Next station"), 3);
	Action(GoId(), NSLOCTEXT("RammsShowcase", "Go", "Go to the station chosen"), 4);

	FRammsControlAxis Camera;
	Camera.Id = CameraId();
	Camera.Group = GroupName();
	Camera.DisplayName = NSLOCTEXT("RammsShowcase", "Camera", "View");
	Camera.Kind = ERammsControlKind::Enum;
	Camera.Units = ERammsControlUnits::None;
	Camera.Order = 5;
	Camera.EnumLabels.Add(NSLOCTEXT("RammsShowcase", "ViewRobot", "Robot"));
	Camera.EnumLabels.Add(NSLOCTEXT("RammsShowcase", "ViewAuto", "Auto"));
	if (Station)
	{
		for (const ARammsShowcaseCamera* Each : Station->Cameras)
		{
			Camera.EnumLabels.Add(Each && !Each->Label.IsEmpty() ? Each->Label : FText::FromString(GetNameSafe(Each)));
		}
	}
	Camera.Range = FVector2D(0.0, Camera.EnumLabels.Num() - 1);
	Camera.DefaultValue = 0.0f;
	OutSurface.Add(Camera);

	FRammsControlAxis Progress;
	Progress.Id = ProgressId();
	Progress.Group = GroupName();
	Progress.DisplayName = NSLOCTEXT("RammsShowcase", "Progress", "Along the station");
	Progress.Kind = ERammsControlKind::Position;
	Progress.Units = ERammsControlUnits::Centimeters;
	Progress.bReadOnly = true;
	Progress.Range = FVector2D(-1000.0, 5000.0);
	Progress.Order = 6;
	OutSurface.Add(Progress);
}

bool URammsShowcaseComponent::ApplyControl(FName Id, float Value)
{
	const int32 Index = FMath::RoundToInt(Value);
	if (Id == StationControlId())
	{
		if (!Stations.IsValidIndex(Index))
		{
			return false;
		}
		Staged = Index; // staged only: showcase.go starts it
		return true;
	}
	if (Id == CameraId())
	{
		return SetCameraChoice(Index);
	}
	return false;
}

bool URammsShowcaseComponent::TriggerControl(FName Id)
{
	if (Id == GoId())
	{
		return GoToStaged();
	}
	if (Id == NextId())
	{
		return GoToStationAt(1);
	}
	if (Id == PrevId())
	{
		return GoToStationAt(-1);
	}
	if (Id == StationControlId() && Stations.Num() > 0)
	{
		Staged = (FMath::Max(Staged, 0) + 1) % Stations.Num(); // an Enum's action steps it
		return true;
	}
	if (Id == CameraId())
	{
		const int32 Choices = 2 + (Station ? Station->Cameras.Num() : 0);
		return SetCameraChoice((GetCameraChoice() + 1) % Choices);
	}
	return false;
}

bool URammsShowcaseComponent::ReadControl(FName Id, float& OutValue) const
{
	if (Id == CaptionId())
	{
		OutValue = CaptionIsPrompt() ? 1.0f : 0.0f; // its severity: a prompt on arrival, then information
		return true;
	}
	if (Id == StationControlId() && Stations.IsValidIndex(Staged))
	{
		OutValue = static_cast<float>(Staged);
		return true;
	}
	if (Id == CameraId())
	{
		OutValue = static_cast<float>(GetCameraChoice());
		return true;
	}
	if (Id == ProgressId())
	{
		OutValue = static_cast<float>(GetProgress());
		return true;
	}
	return false;
}

bool URammsShowcaseComponent::ReadControlText(FName Id, FText& OutText) const
{
	if (Id != CaptionId())
	{
		return false;
	}
	OutText = Station ? Station->Caption : NSLOCTEXT("RammsShowcase", "NoStations", "This map has no showcase stations");
	return true;
}

void URammsShowcaseComponent::ShowCamera(ARammsShowcaseCamera* Camera, float BlendSeconds)
{
	APawn*			   Pawn = GetPawn();
	APlayerController* Player = Pawn ? Cast<APlayerController>(Pawn->GetController()) : nullptr;
	if (!Player)
	{
		return;
	}
	if (ARammsShowcaseCamera* Was = Shown.Get(); Was && Was != Camera)
	{
		Was->EndShot();
	}
	if (Camera)
	{
		Camera->StartShot(FindBaseBody());
		Player->SetViewTargetWithBlend(Camera, BlendSeconds);
	}
	else
	{
		Player->SetViewTargetWithBlend(Pawn, BlendSeconds);
	}
	Shown = Camera;
	ShownSince = GetWorld()->GetTimeSeconds();
	bViewApplied = true;
}

void URammsShowcaseComponent::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	APawn*					 Pawn = GetPawn();
	const APlayerController* Player = Pawn ? Cast<APlayerController>(Pawn->GetController()) : nullptr;
	if (!Player || !Player->IsLocalController())
	{
		return; // not viewed yet (or by nobody here)
	}
	switch (View)
	{
		case ERammsShowcaseView::Robot:
			if (!bViewApplied || Shown.IsValid())
			{
				ShowCamera(nullptr, CameraBlendSeconds);
			}
			break;
		case ERammsShowcaseView::Camera:
		{
			ARammsShowcaseCamera* Want = CameraAt(CameraIndex);
			if (!bViewApplied || Want != Shown.Get())
			{
				ShowCamera(Want, CameraBlendSeconds);
			}
			break;
		}
		case ERammsShowcaseView::Auto:
		{
			ARammsShowcaseCamera* Want = Station ? AutoCamera(GetProgress()) : nullptr;
			const bool			  bHeld = GetWorld()->GetTimeSeconds() - ShownSince >= MinShotSeconds;
			if (!bViewApplied || (Want != Shown.Get() && bHeld))
			{
				ShowCamera(Want, 0.0f); // a cut
			}
			break;
		}
	}
}
