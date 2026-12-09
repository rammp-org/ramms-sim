// Copyright (c) 2026 RAMMP. MIT License.

#pragma once

#include "Components/ActorComponent.h"
#include "CoreMinimal.h"
#include "RammsControlContributor.h"
#include "RammsShowcaseComponent.generated.h"

class APawn;
class ARammsShowcaseCamera;
class ARammsShowcaseStation;

/** What the showcase's view is on. */
UENUM(BlueprintType)
enum class ERammsShowcaseView : uint8
{
	/** The robot's own cameras (camera.next steps them). */
	Robot,
	/** The station's cameras, cut as the robot moves along the station (each camera's ActiveFrom / ActiveTo). */
	Auto,
	/** One of the station's cameras (CameraIndex). */
	Camera,
};

/**
 * The curb showcase on a robot's control surface (ARammsShowcaseGameMode adds it to the robot it starts), group
 * "Showcase":
 *
 *  - showcase.caption (Text): what the station shows. A prompt (Attention) for CaptionPromptSeconds after the robot
 *    arrives, information after that.
 *  - showcase.station (Enum): the stations, staged for showcase.go; stepping it stages the next.
 *  - showcase.go, showcase.prev, showcase.next (Actions): start the level again at the staged, the previous or the
 *    next station, with the same robot. There is no teleport for a simulated robot: a station is a fresh start.
 *  - showcase.camera (Enum): Robot, Auto, then each of the station's cameras by name. Stepping it goes round them.
 *  - showcase.progress (read-only, cm): how far the robot's base body is along the station's path from its start --
 *    what Auto cuts by, and what a script (Scripts/curb_showcase/tour.py) reads, as a simulated robot's actor stays
 *    where it was spawned while its bodies move.
 *
 * Nothing here moves the robot, so all of it works while its emergency stop or a power loss is latched.
 */
UCLASS(ClassGroup = (Ramms), meta = (BlueprintSpawnableComponent))
class RAMMS_API URammsShowcaseComponent : public UActorComponent, public IRammsControlContributor
{
	GENERATED_BODY()

public:
	URammsShowcaseComponent();

	static FName CaptionId() { return FName(TEXT("showcase.caption")); }
	static FName StationControlId() { return FName(TEXT("showcase.station")); }
	static FName GoId() { return FName(TEXT("showcase.go")); }
	static FName PrevId() { return FName(TEXT("showcase.prev")); }
	static FName NextId() { return FName(TEXT("showcase.next")); }
	static FName CameraId() { return FName(TEXT("showcase.camera")); }
	static FName ProgressId() { return FName(TEXT("showcase.progress")); }
	static FName GroupName() { return FName(TEXT("Showcase")); }

	/** The robot's base body, tracked for its progress: the scene component named one of these, first found (RAMMP
	 *  Gen1's MuJoCo chassis, a URDF / MJCF base_link), else the actor's root. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase")
	TArray<FName> BaseBodyNames = { FName(TEXT("chassis")), FName(TEXT("base_link")) };

	/** Where the robot's base body is (world, cm). */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	FVector GetBaseLocation() const;

	/** How far the robot's base body is along the station's path from its start (cm); 0 with no station. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	double GetProgress() const;

	/** How long the caption stays a prompt after the robot arrives (s). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase", meta = (ClampMin = "0.0"))
	float CaptionPromptSeconds = 10.0f;

	/** The blend when the camera choice changes by hand (s); Auto cuts. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase", meta = (ClampMin = "0.0"))
	float CameraBlendSeconds = 0.5f;

	/** Auto holds a shot at least this long before cutting again (s), so a robot rocking over a range's edge does not
	 *  flicker between two cameras. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Showcase", meta = (ClampMin = "0.0"))
	float MinShotSeconds = 1.5f;

	/** Find the world's stations and the one the robot is at (BeginPlay does). */
	void Refresh();

	UFUNCTION(BlueprintCallable, Category = "Showcase")
	ARammsShowcaseStation* GetStation() const { return Station; }

	/** Start the level again at the station Delta from this one (wrapping), with the same robot. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	bool GoToStationAt(int32 Delta);

	/** Start the level again at the staged station. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	bool GoToStaged();

	/** The camera choice's value: 0 Robot, 1 Auto, 2 + i the station's camera i. */
	UFUNCTION(BlueprintCallable, Category = "Showcase")
	bool SetCameraChoice(int32 Choice);

	UFUNCTION(BlueprintCallable, Category = "Showcase")
	int32 GetCameraChoice() const;

	// --- IRammsControlContributor --------------------------------------------
	virtual void  DescribeControls(FRammsControlSurface& OutSurface) const override;
	virtual bool  ApplyControl(FName Id, float Value) override;
	virtual bool  TriggerControl(FName Id) override;
	virtual bool  ReadControl(FName Id, float& OutValue) const override;
	virtual bool  ReadTarget(FName Id, float& OutTarget) const override { return ReadControl(Id, OutTarget); }
	virtual bool  ReadControlText(FName Id, FText& OutText) const override;
	virtual int32 GetControlOrder() const override { return 850; }
	/** Nothing of the robot moves by these: usable while its emergency stop or a power loss is latched. */
	virtual bool AllowsControlWhileStopped(FName Id) const override { return true; }

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

protected:
	virtual void BeginPlay() override;

private:
	bool				  StartAt(const ARammsShowcaseStation* Target) const;
	APawn*				  GetPawn() const;
	ARammsShowcaseCamera* CameraAt(int32 Index) const;
	ARammsShowcaseCamera* AutoCamera(double Progress) const;
	void				  ShowCamera(ARammsShowcaseCamera* Camera, float BlendSeconds);
	bool				  CaptionIsPrompt() const;
	USceneComponent*	  FindBaseBody() const;

	/** The base body found (FindBaseBody), kept: a robot's components do not come and go. */
	mutable TWeakObjectPtr<USceneComponent> BaseBody;

	UPROPERTY(Transient)
	TArray<TObjectPtr<ARammsShowcaseStation>> Stations;

	UPROPERTY(Transient)
	TObjectPtr<ARammsShowcaseStation> Station;

	/** The station staged for showcase.go: an index into Stations. */
	int32 Staged = INDEX_NONE;

	ERammsShowcaseView View = ERammsShowcaseView::Robot;
	int32			   CameraIndex = INDEX_NONE;

	/** The camera being shown (null: the robot), and since when (world seconds). */
	TWeakObjectPtr<ARammsShowcaseCamera> Shown;
	double								 ShownSince = 0.0;
	bool								 bViewApplied = false;

	double ArrivedAt = 0.0;
};
