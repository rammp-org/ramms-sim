// Copyright (c) 2026 RAMMP. MIT License.

#pragma once

#include "Camera/CameraActor.h"
#include "CoreMinimal.h"
#include "RammsShowcaseCamera.generated.h"

/**
 * A showcase station's camera (ARammsShowcaseStation::Cameras), placed by the map builder.
 *
 * - Auto cuts to it while the robot's progress along the station's path is in [ActiveFrom, ActiveTo] cm.
 * - A dolly: when it is cut to, it moves by DollyOffset over DollySeconds, eased in and out, and stays there; the next
 *   cut to it starts again from where it was placed.
 * - With bTrackRobot it turns to keep the robot in frame, as a camera operator would.
 */
UCLASS()
class RAMMS_API ARammsShowcaseCamera : public ACameraActor
{
	GENERATED_BODY()

public:
	ARammsShowcaseCamera();

	/** Its name in the camera choice: "Approach", "Side", "Dolly". */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	FText Label;

	/** Auto shows it while the robot's progress along the station's path (cm) is at least this ... */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	float ActiveFrom = 0.0f;

	/** ... and at most this. Below ActiveFrom: Auto never shows it. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	float ActiveTo = -1.0f;

	/** How far it moves when cut to (world, cm); zero stands still. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	FVector DollyOffset = FVector::ZeroVector;

	/** How long the move takes. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase", meta = (ClampMin = "0.1"))
	float DollySeconds = 6.0f;

	/** Turn to keep the robot in frame while it is shown. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	bool bTrackRobot = true;

	/** Aim this far over the robot's origin (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Showcase")
	FVector TrackOffset = FVector(0.0, 0.0, 60.0);

	/** Whether Auto shows it at this progress. */
	bool IsActiveAt(double Progress) const { return ActiveTo >= ActiveFrom && Progress >= ActiveFrom && Progress <= ActiveTo; }

	/** Start showing it: back to where it was placed, then the dolly (if any), turning to Target (if tracking): the
	 *  robot's base body, as a simulated robot's actor stays where it was spawned. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	void StartShot(USceneComponent* Target);

	/** Back to where it was placed, still. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	void EndShot();

	/** Where the dolly is after Seconds of it (eased), from where it was placed. */
	FVector DollyLocationAt(float Seconds) const;

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

private:
	FTransform						Placed;
	bool							bHasPlaced = false;
	float							ShotSeconds = 0.0f;
	bool							bInShot = false;
	TWeakObjectPtr<USceneComponent> Tracked;
};
