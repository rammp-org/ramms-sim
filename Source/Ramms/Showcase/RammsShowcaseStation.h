// Copyright (c) 2026 RAMMP. MIT License.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RammsShowcaseStation.generated.h"

class ARammsShowcaseCamera;

/**
 * One station of a showcase map (Scripts/curb_showcase/make_showcase_map.py places them): where the robot starts,
 * what the station shows, and its cameras.
 *
 * The actor's transform is the robot's start: on the near surface, heading along the actor's +X, which is also the
 * station's path. ARammsShowcaseGameMode starts the robot at the station chosen (?Station=<id>, else
 * ramms.Showcase.Station, else the first); URammsShowcaseComponent offers the stations on the robot's control
 * surface, shows the caption when the robot arrives, and cuts between the cameras.
 */
UCLASS()
class RAMMS_API ARammsShowcaseStation : public AActor
{
	GENERATED_BODY()

public:
	ARammsShowcaseStation();

	/** Its id on ?Station= and ramms.Showcase.Station: the terrain's, such as "S0". */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	FName StationId;

	/** The stations are offered in this order (then by id). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	int32 Order = 0;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	FText Title;

	/** What the station shows and what to watch for: the prompt when the robot arrives. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase", meta = (MultiLine = true))
	FText Caption;

	/** Its cameras, in the order the camera choice offers them. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	TArray<TObjectPtr<ARammsShowcaseCamera>> Cameras;

	/** How far a point is along the station's path: cm along the actor's +X from the start. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	double Progress(const FVector& WorldLocation) const;

	/** The world's stations, by Order, then by id. */
	static TArray<ARammsShowcaseStation*> GetStations(const UWorld* World);

	/** The world's station with this id (ids compare as names: case does not matter), else null. */
	static ARammsShowcaseStation* FindStation(const UWorld* World, FName Id);
};
