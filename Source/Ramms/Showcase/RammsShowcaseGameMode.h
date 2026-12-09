// Copyright (c) 2026 RAMMP. MIT License.

#pragma once

#include "CoreMinimal.h"
#include "RammsRobotGameMode.h"
#include "RammsShowcaseGameMode.generated.h"

class ARammsShowcaseStation;
class URammsControlInputMap;

/**
 * The curb showcase's game mode: ARammsRobotGameMode (the robot chosen at start: Gen1, Gen2 with the private plugin
 * mounted, or the picker), started at one of the map's stations (ARammsShowcaseStation).
 *
 * The station is, first that names one the map has:
 *  1. ?Station=<id> on the map URL;
 *  2. the ramms.Showcase.Station console variable, which URammsShowcaseComponent sets as it switches stations (a
 *     robot switch, sim.robot.load, opens the level again with ?Robot= alone, so the station must outlive the URL);
 *  3. the first station.
 *
 * The robot it starts gets the showcase's controls (URammsShowcaseComponent: showcase.*) and their keys (a second
 * URammsControlInputComponent with ShowcaseInputMap), and the HUD gets their tray buttons and status chip.
 */
UCLASS()
class RAMMS_API ARammsShowcaseGameMode : public ARammsRobotGameMode
{
	GENERATED_BODY()

public:
	ARammsShowcaseGameMode();

	/** The showcase's keys (showcase.prev / next / camera), added beside the robot's own. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase")
	TSoftObjectPtr<URammsControlInputMap> ShowcaseInputMap;

	/** Add showcase.prev / showcase.next to the HUD's tray and showcase.station to its status chips. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase")
	bool bAddHudButtons = true;

	virtual void InitGame(const FString& MapName, const FString& Options, FString& ErrorMessage) override;

	/** The station the robot started at (null on a map with none). */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	ARammsShowcaseStation* GetActiveStation() const { return ActiveStation; }

	/**
	 * Which of Ids (in offer order) to start at: UrlOption's, else ConsoleValue's, else the first; INDEX_NONE for none.
	 * A request that names no station is skipped, with OutWarning saying so.
	 */
	static int32 ResolveStationIndex(const TArray<FName>& Ids, const FString& UrlOption, const FString& ConsoleValue, FString& OutWarning);

	/** ramms.Showcase.Station: the station the next start of a showcase map begins at. */
	static FString GetConsoleStation();
	static void	   SetConsoleStation(const FString& Id);

protected:
	virtual FTransform GetPreSpawnTransform() const override;

private:
	UPROPERTY(Transient)
	TObjectPtr<ARammsShowcaseStation> ActiveStation;
};
