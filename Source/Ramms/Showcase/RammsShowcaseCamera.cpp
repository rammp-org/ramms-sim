// Copyright (c) 2026 RAMMP. MIT License.

#include "Showcase/RammsShowcaseCamera.h"

#include "Camera/CameraComponent.h"
#include "Kismet/KismetMathLibrary.h"

ARammsShowcaseCamera::ARammsShowcaseCamera()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = false; // only while it is shown
	if (UCameraComponent* Camera = GetCameraComponent())
	{
		Camera->SetFieldOfView(60.0f);
		Camera->bConstrainAspectRatio = false;
	}
}

void ARammsShowcaseCamera::BeginPlay()
{
	Super::BeginPlay();
	Placed = GetActorTransform();
	bHasPlaced = true;
}

FVector ARammsShowcaseCamera::DollyLocationAt(float Seconds) const
{
	const float Alpha = FMath::Clamp(Seconds / FMath::Max(DollySeconds, 0.1f), 0.0f, 1.0f);
	return Placed.GetLocation() + DollyOffset * FMath::InterpEaseInOut(0.0f, 1.0f, Alpha, 2.0f);
}

void ARammsShowcaseCamera::StartShot(USceneComponent* Target)
{
	if (!bHasPlaced)
	{
		Placed = GetActorTransform();
		bHasPlaced = true;
	}
	SetActorTransform(Placed);
	ShotSeconds = 0.0f;
	bInShot = true;
	Tracked = Target;
	if (bTrackRobot && Target)
	{
		// Framed from the first frame of the shot, not turned into it.
		SetActorRotation(UKismetMathLibrary::FindLookAtRotation(GetActorLocation(), Target->GetComponentLocation() + TrackOffset));
	}
	SetActorTickEnabled(true);
}

void ARammsShowcaseCamera::EndShot()
{
	bInShot = false;
	SetActorTickEnabled(false);
	SetActorTransform(Placed);
}

void ARammsShowcaseCamera::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!bInShot)
	{
		return;
	}
	ShotSeconds += DeltaSeconds;
	if (!DollyOffset.IsNearlyZero())
	{
		SetActorLocation(DollyLocationAt(ShotSeconds));
	}
	if (bTrackRobot && Tracked.IsValid())
	{
		const FRotator Want = UKismetMathLibrary::FindLookAtRotation(GetActorLocation(), Tracked->GetComponentLocation() + TrackOffset);
		SetActorRotation(FMath::RInterpTo(GetActorRotation(), Want, DeltaSeconds, 3.0f));
	}
}
