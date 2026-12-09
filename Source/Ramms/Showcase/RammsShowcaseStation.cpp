// Copyright (c) 2026 RAMMP. MIT License.

#include "Showcase/RammsShowcaseStation.h"

#include "Components/ArrowComponent.h"
#include "Components/SceneComponent.h"
#include "EngineUtils.h"

ARammsShowcaseStation::ARammsShowcaseStation()
{
	PrimaryActorTick.bCanEverTick = false;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));

#if WITH_EDITORONLY_DATA
	// The start and its heading, in the editor only.
	UArrowComponent* Arrow = CreateEditorOnlyDefaultSubobject<UArrowComponent>(TEXT("Heading"));
	if (Arrow)
	{
		Arrow->SetupAttachment(RootComponent);
		Arrow->ArrowSize = 2.0f;
		Arrow->ArrowColor = FColor(255, 200, 0);
		Arrow->bIsScreenSizeScaled = true;
	}
#endif
}

double ARammsShowcaseStation::Progress(const FVector& WorldLocation) const
{
	return FVector::DotProduct(WorldLocation - GetActorLocation(), GetActorForwardVector());
}

TArray<ARammsShowcaseStation*> ARammsShowcaseStation::GetStations(const UWorld* World)
{
	TArray<ARammsShowcaseStation*> Stations;
	if (!World)
	{
		return Stations;
	}
	for (TActorIterator<ARammsShowcaseStation> It(World); It; ++It)
	{
		Stations.Add(*It);
	}
	Stations.Sort([](const ARammsShowcaseStation& A, const ARammsShowcaseStation& B) {
		return A.Order != B.Order ? A.Order < B.Order : A.StationId.LexicalLess(B.StationId);
	});
	return Stations;
}

ARammsShowcaseStation* ARammsShowcaseStation::FindStation(const UWorld* World, FName Id)
{
	for (ARammsShowcaseStation* Station : GetStations(World))
	{
		if (Station->StationId == Id)
		{
			return Station;
		}
	}
	return nullptr;
}
