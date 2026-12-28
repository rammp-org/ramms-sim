// What RAMMS's components call that has nothing to do here: the debug views' drawing and trace, and the backend for Unreal's own
// physics.

#include "ShimWorld.h"

#include "Curb/RammsCurbPlanReplay.h"
#include "Curb/RammsCurbScope.h"
#include "Curb/RammsCurbStabilityView.h"
#include "RammsChaosActuationBackend.h"

namespace RammsCurb
{
	void		  DumpPlannerInputIfAsked(const rammp::curb::PlannerInput&, FString&) {}
	void		  AddGraphSample(TArray<FDebugGraphSample>&, const FDebugGraphSample&, double) {}
	TArray<int32> ConvexHull2D(TConstArrayView<FVector2D>)
	{
		return TArray<int32>();
	}
	float DrawKey(const FDebugPainter&, float, float, float, TConstArrayView<FKeyRow>, bool)
	{
		return 0.0f;
	}
	float DrawGraph(const FDebugPainter&, float, float, float, float, const TCHAR*, TConstArrayView<FDebugGraphSample>, double, double, TConstArrayView<FGraphLine>, TConstArrayView<FGraphMark>, float, const TCHAR*)
	{
		return 0.0f;
	}
	void UpdateLabelOverlay(FDebugScope&, const UObject&, bool) {}
	void AddScopePanel(TArray<FRammsHUDPanelDesc>&, const UObject&, FDebugScope&, FPaintScope, TFunction<bool()>) {}
	void DrawScopeOverlay(const FDebugScope&, const UObject&, UCanvas*, APlayerController*, bool, bool, const FVector2D&, TFunctionRef<float(const FDebugPainter&, float, float, bool)>) {}
	void DescribeViewControls(FRammsControlSurface&, const FRammsCurbDebugView&, uint8) {}
	bool ApplyViewControl(FRammsCurbDebugView&, uint8, FName, float)
	{
		return false;
	}
	bool ReadViewControl(const FRammsCurbDebugView&, uint8, FName, float&)
	{
		return false;
	}

	bool WantsPhysicsCentreOfMass()
	{
		return false;
	}
	bool PhysicsStabilityOf(const FRammsGroundSupport&, const FRammsGroundSupport&, const FVector2D&, double, double, FPhysicsStability&)
	{
		return false;
	}
	FVector ToChassis(const rammp::curb::ChassisFrame& Frame, const FVector& World)
	{
		const FVector D = World - FromLib(Frame.origin);
		return FVector(D | FromLib(Frame.x), D | FromLib(Frame.y), D | FromLib(Frame.z));
	}
	FString StabilityTracePath()
	{
		return FString();
	}
	bool AppendStabilityTrace(const FString&, const FString&)
	{
		return false;
	}
	FString TraceVector(const FVector&)
	{
		return FString();
	}
	FString TraceFrame(const rammp::curb::ChassisFrame&)
	{
		return FString();
	}
	FString TraceMargin(const rammp::curb::PoseMargin&)
	{
		return FString();
	}
} // namespace RammsCurb

bool FRammsChaosActuationBackend::Initialize(URammsRobotBaseComponent&)
{
	return false;
}
void  FRammsChaosActuationBackend::SetCommand(FName, float) {}
float FRammsChaosActuationBackend::GetValue(FName) const
{
	return 0.0f;
}
float FRammsChaosActuationBackend::GetVelocity(FName) const
{
	return 0.0f;
}
bool FRammsChaosActuationBackend::ReleaseMotor(FName)
{
	return false;
}
bool FRammsChaosActuationBackend::SetMotorBrake(FName, bool)
{
	return false;
}
bool FRammsChaosActuationBackend::GetMotorTransform(FName, FTransform&) const
{
	return false;
}
bool FRammsChaosActuationBackend::IsConstraintMotor(FName) const
{
	return false;
}
