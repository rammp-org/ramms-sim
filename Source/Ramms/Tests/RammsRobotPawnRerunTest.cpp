// Copyright ATDev. All Rights Reserved.

#include "Misc/AutomationTest.h"

#if WITH_DEV_AUTOMATION_TESTS && WITH_EDITOR

	#include "Components/ChildActorComponent.h"
	#include "Components/SceneComponent.h"
	#include "Engine/Blueprint.h"
	#include "Engine/BlueprintGeneratedClass.h"
	#include "Engine/Engine.h"
	#include "Engine/SCS_Node.h"
	#include "Engine/SimpleConstructionScript.h"
	#include "Engine/StaticMeshActor.h"
	#include "Engine/World.h"
	#include "Kismet2/KismetEditorUtilities.h"
	#include "Misc/Guid.h"
	#include "Misc/ScopeExit.h"
	#include "RammsRobotPawn.h"
	#include "UObject/Package.h"

// An edit made while playing (a Details-panel change, a Python set_editor_property that changes a value) reruns the
// robot's construction script, which would replace its components and respawn what it carries in child actor
// components (a MuJoCo arm, unbound from the running model). In play the pawn refuses it and keeps them; outside play
// the rerun still rebuilds them. Run: Session Frontend > Automation, "Ramms.RobotPawn".
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRammsRobotPawnNoRerunInPlayTest, "Ramms.RobotPawn.NoConstructionRerunInPlay",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

namespace RammsRobotPawnRerunTest
{
	/** A compiled robot pawn Blueprint whose construction script makes a scene component, Part, and carries a
	 *  static mesh actor in a child actor component, Carried. */
	UBlueprint* MakeRobot()
	{
		const FString Name = FString::Printf(TEXT("RammsRerunRobot_%s"), *FGuid::NewGuid().ToString(EGuidFormats::Digits));
		UPackage*	  Package = CreatePackage(*(TEXT("/Temp/") + Name));
		UBlueprint*	  Blueprint = FKismetEditorUtilities::CreateBlueprint(ARammsRobotPawn::StaticClass(), Package, FName(*Name),
			  BPTYPE_Normal, UBlueprint::StaticClass(), UBlueprintGeneratedClass::StaticClass());
		if (Blueprint == nullptr || Blueprint->SimpleConstructionScript == nullptr)
		{
			return nullptr;
		}
		USimpleConstructionScript& Scs = *Blueprint->SimpleConstructionScript;
		Scs.AddNode(Scs.CreateNode(USceneComponent::StaticClass(), TEXT("Part")));
		USCS_Node* Carried = Scs.CreateNode(UChildActorComponent::StaticClass(), TEXT("Carried"));
		Scs.AddNode(Carried);
		CastChecked<UChildActorComponent>(Carried->ComponentTemplate)->SetChildActorClass(AStaticMeshActor::StaticClass());
		FKismetEditorUtilities::CompileBlueprint(Blueprint);
		return Blueprint;
	}

	UWorld* ScratchWorld(EWorldType::Type Type)
	{
		UWorld* World = UWorld::CreateWorld(Type, /*bInformEngineOfWorld=*/false,
			FName(*FString::Printf(TEXT("RammsRerunWorld_%s"), *FGuid::NewGuid().ToString(EGuidFormats::Digits))));
		if (World != nullptr)
		{
			// With a context, as play's and the editor's worlds have: destroying a respawned child actor asks for it.
			GEngine->CreateNewWorldContext(Type).SetCurrentWorld(World);
		}
		return World;
	}

	USceneComponent* PartOf(const AActor& Actor)
	{
		TInlineComponentArray<USceneComponent*> Components(&Actor);
		for (USceneComponent* Component : Components)
		{
			if (Component != nullptr && Component->GetFName() == TEXT("Part"))
			{
				return Component;
			}
		}
		return nullptr;
	}

	/** Spawns the robot in a world of `Type` and reruns its construction; whether Part and the carried actor survived. */
	bool Rerun(FAutomationTestBase& Test, UClass* Class, EWorldType::Type Type, bool& bOutPartKept, bool& bOutCarriedKept)
	{
		UWorld* World = ScratchWorld(Type);
		if (!Test.TestNotNull(TEXT("scratch world"), World))
		{
			return false;
		}
		ON_SCOPE_EXIT
		{
			World->DestroyWorld(false);
			GEngine->DestroyWorldContext(World);
		};
		FActorSpawnParameters Params;
		Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
		AActor*				  Robot = World->SpawnActor<AActor>(Class, FTransform::Identity, Params);
		USceneComponent*	  Part = Robot != nullptr ? PartOf(*Robot) : nullptr;
		UChildActorComponent* Slot = Robot != nullptr ? Robot->FindComponentByClass<UChildActorComponent>() : nullptr;
		AActor*				  Carried = Slot != nullptr ? Slot->GetChildActor() : nullptr;
		if (!Test.TestNotNull(TEXT("the robot's Part"), Part) || !Test.TestNotNull(TEXT("the carried actor"), Carried))
		{
			return false;
		}
		Robot->RerunConstructionScripts();
		UChildActorComponent* SlotAfter = Robot->FindComponentByClass<UChildActorComponent>();
		bOutPartKept = PartOf(*Robot) == Part && IsValid(Part);
		bOutCarriedKept = SlotAfter != nullptr && SlotAfter->GetChildActor() == Carried && IsValid(Carried);
		return true;
	}
} // namespace RammsRobotPawnRerunTest

bool FRammsRobotPawnNoRerunInPlayTest::RunTest(const FString& Parameters)
{
	using namespace RammsRobotPawnRerunTest;

	UBlueprint* Blueprint = MakeRobot();
	if (!TestNotNull(TEXT("scratch robot Blueprint"), Blueprint))
	{
		return false;
	}

	// Outside play the rerun rebuilds: the editor's own path is untouched, and it shows what play would lose. (An
	// editor preview world, not a second Editor one, so the editor's own world context stays the only Editor one.)
	bool bPartKept = true;
	bool bCarriedKept = true;
	if (!Rerun(*this, Blueprint->GeneratedClass, EWorldType::EditorPreview, bPartKept, bCarriedKept))
	{
		return false;
	}
	TestFalse(TEXT("outside play, the rerun replaces the construction script's components"), bPartKept);
	TestFalse(TEXT("outside play, the rerun respawns the carried actor"), bCarriedKept);

	// In play it is refused, and says so.
	AddExpectedMessage(TEXT("not re-running the construction script while playing"), ELogVerbosity::Warning,
		EAutomationExpectedMessageFlags::Contains, 1);
	if (!Rerun(*this, Blueprint->GeneratedClass, EWorldType::Game, bPartKept, bCarriedKept))
	{
		return false;
	}
	TestTrue(TEXT("in play, the robot keeps its components"), bPartKept);
	TestTrue(TEXT("in play, the carried actor is not respawned"), bCarriedKept);
	return true;
}

#endif // WITH_DEV_AUTOMATION_TESTS && WITH_EDITOR
