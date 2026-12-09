// Copyright (c) 2026 RAMMP. MIT License.

#include "Showcase/RammsShowcaseGameMode.h"

#include "GameFramework/Pawn.h"
#include "HAL/IConsoleManager.h"
#include "Kismet/GameplayStatics.h"
#include "RammsControlHUDSettings.h"
#include "RammsControlInputComponent.h"
#include "RammsControlInputMap.h"
#include "RammsRobotDefinition.h"
#include "Showcase/RammsShowcaseComponent.h"
#include "Showcase/RammsShowcaseStation.h"

DEFINE_LOG_CATEGORY_STATIC(LogRammsShowcase, Log, All);

namespace RammsShowcase
{
	static TAutoConsoleVariable<FString> CVarStation(TEXT("ramms.Showcase.Station"), TEXT(""),
		TEXT("The station a showcase map (ARammsShowcaseGameMode) starts the robot at, by id (S0, S8, RAMP ...). A ?Station= ")
			TEXT("option on the map URL wins over it; switching stations on the HUD or with 9 / 0 sets it."),
		ECVF_Default);
} // namespace RammsShowcase

ARammsShowcaseGameMode::ARammsShowcaseGameMode()
{
	ShowcaseInputMap = TSoftObjectPtr<URammsControlInputMap>(FSoftObjectPath(TEXT("/Game/Input/Showcase/DA_RammsInput_Showcase.DA_RammsInput_Showcase")));
}

FString ARammsShowcaseGameMode::GetConsoleStation()
{
	return RammsShowcase::CVarStation.GetValueOnGameThread();
}

void ARammsShowcaseGameMode::SetConsoleStation(const FString& Id)
{
	RammsShowcase::CVarStation->Set(*Id, ECVF_SetByConsole);
}

int32 ARammsShowcaseGameMode::ResolveStationIndex(const TArray<FName>& Ids, const FString& UrlOption, const FString& ConsoleValue, FString& OutWarning)
{
	OutWarning.Reset();
	if (Ids.Num() == 0)
	{
		return INDEX_NONE;
	}
	const auto Find = [&Ids](const FString& Wanted) {
		return Wanted.IsEmpty() ? INDEX_NONE : Ids.IndexOfByKey(FName(*Wanted));
	};
	const FString Url = UrlOption.TrimStartAndEnd();
	const FString Console = ConsoleValue.TrimStartAndEnd();
	if (const int32 Index = Find(Url); Index != INDEX_NONE)
	{
		return Index;
	}
	if (!Url.IsEmpty())
	{
		OutWarning = FString::Printf(TEXT("?Station=%s names no station here"), *Url);
	}
	if (const int32 Index = Find(Console); Index != INDEX_NONE)
	{
		return Index;
	}
	if (!Console.IsEmpty())
	{
		OutWarning += FString::Printf(TEXT("%sramms.Showcase.Station %s names no station here"), OutWarning.IsEmpty() ? TEXT("") : TEXT("; "), *Console);
	}
	return 0;
}

void ARammsShowcaseGameMode::InitGame(const FString& MapName, const FString& Options, FString& ErrorMessage)
{
	// Chosen before Super, whose pre-spawn reads GetPreSpawnTransform.
	const TArray<ARammsShowcaseStation*> Stations = ARammsShowcaseStation::GetStations(GetWorld());
	TArray<FName>						 Ids;
	for (const ARammsShowcaseStation* Station : Stations)
	{
		Ids.Add(Station->StationId);
	}
	FString		Warning;
	const int32 Index = ResolveStationIndex(Ids, UGameplayStatics::ParseOption(Options, TEXT("Station")), GetConsoleStation(), Warning);
	ActiveStation = Stations.IsValidIndex(Index) ? Stations[Index] : nullptr;
	if (!Warning.IsEmpty())
	{
		UE_LOG(LogRammsShowcase, Warning, TEXT("[Showcase] %s: starting at %s"), *Warning, ActiveStation ? *ActiveStation->StationId.ToString() : TEXT("the PlayerStart"));
	}

	Super::InitGame(MapName, Options, ErrorMessage);

	APawn* Pawn = GetPreSpawnedPawn();
	if (Pawn && GetRobotChoice().HasRobot())
	{
		// Before any actor begins play, as the robot choice's controls are: the control surface gathers them at
		// BeginPlay.
		if (!Pawn->FindComponentByClass<URammsShowcaseComponent>())
		{
			URammsShowcaseComponent* Showcase = NewObject<URammsShowcaseComponent>(Pawn, TEXT("Showcase"));
			Pawn->AddInstanceComponent(Showcase);
			Showcase->RegisterComponent();
		}
		if (URammsControlInputMap* Keys = ShowcaseInputMap.LoadSynchronous())
		{
			URammsControlInputComponent* Input = NewObject<URammsControlInputComponent>(Pawn, TEXT("ShowcaseInput"));
			Input->InputMaps.Add(Keys);
			Pawn->AddInstanceComponent(Input);
			Input->RegisterComponent();
		}
		else
		{
			UE_LOG(LogRammsShowcase, Warning, TEXT("[Showcase] no key map at %s: the showcase has no keys (the HUD's buttons still work)"),
				*ShowcaseInputMap.ToString());
		}
	}

	if (bAddHudButtons)
	{
		// Added for the session: the HUD skips ids a robot does not have, so other maps are not affected. (In the ini
		// they would replace the tray's defaults, not add to them.)
		URammsControlHUDSettings* Hud = GetMutableDefault<URammsControlHUDSettings>();
		Hud->TrayControls.AddUnique(URammsShowcaseComponent::PrevId());
		Hud->TrayControls.AddUnique(URammsShowcaseComponent::NextId());
		Hud->StatusControls.AddUnique(URammsShowcaseComponent::StationControlId());
	}
	UE_LOG(LogRammsShowcase, Log, TEXT("[Showcase] %s: station %s of %d"), *MapName, ActiveStation ? *ActiveStation->StationId.ToString() : TEXT("(none)"),
		Stations.Num());
}

FTransform ARammsShowcaseGameMode::GetPreSpawnTransform() const
{
	if (!ActiveStation)
	{
		return Super::GetPreSpawnTransform();
	}
	FTransform Transform = ActiveStation->GetActorTransform();
	Transform.SetScale3D(FVector::OneVector);
	const FRammsRobotChoice Robot = GetRobotChoice();
	if (Robot.Definition && !Robot.Definition->SpawnOffset.IsNearlyZero())
	{
		Transform.SetLocation(Transform.TransformPosition(Robot.Definition->SpawnOffset));
	}
	return Transform;
}
