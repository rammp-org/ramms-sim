// The robot in MuJoCo as URLab shows it to RAMMS: the engine that steps a compiled model and publishes what it did a frame at a
// time, the articulation and its actuators, joints and bodies by name. Written for this, on MuJoCo's own C interface; none of it
// is URLab's code. Everything runs on one thread: a frame's steps are taken between two frames, as URLab takes them
// frame-locked (urlab.LockedFrameSeconds).
#pragma once

#include "ShimWorld.h"
#include "HAL/CriticalSection.h"
#include "Misc/ScopeLock.h"
#include "mujoco/mujoco.h"

/** MuJoCo's frame (metres, right-handed) and Unreal's (centimetres, left-handed: y turned round). */
namespace URLabAxisConv
{
	inline FVector MjPositionToUe(const double P[3])
	{
		return FVector(P[0] * 100.0, -P[1] * 100.0, P[2] * 100.0);
	}
	inline void UePositionToMj(const FVector& P, double Out[3])
	{
		Out[0] = P.X / 100.0;
		Out[1] = -P.Y / 100.0;
		Out[2] = P.Z / 100.0;
	}
	inline FVector MjDirectionToUe(const double D[3])
	{
		return FVector(D[0], -D[1], D[2]);
	}
	inline void UeDirectionToMj(const FVector& D, double Out[3])
	{
		Out[0] = D.X;
		Out[1] = -D.Y;
		Out[2] = D.Z;
	}
	inline FQuat MjQuatToUe(const double Q[4])
	{
		return FQuat(-Q[1], Q[2], -Q[3], Q[0]).GetNormalized();
	}
} // namespace URLabAxisConv

/** The state as of the last frame published. */
struct FMjRenderSnapshot
{
	std::vector<mjtNum> XPos, XQuat, QPos, QVel, ActuatorLength;
	double				SimTime = 0.0;
	uint64				FrameId = 0;
};

enum class EControlSource : uint8
{
	ZMQ,
	UI
};
class AMjArticulation;

class UMjPhysicsEngine : public UObject
{
public:
	using FPhysicsCallback = std::function<void(mjModel*, mjData*)>;
	static UClass* StaticClass()
	{
		static UClass C("MjPhysicsEngine", UObject::StaticClass(), nullptr);
		return &C;
	}
	mjModel* GetModel() const { return Model; }
	mjData*	 GetData() const { return Data; }
	bool	 IsInitialized() const { return Model && Data; }
	AActor*	 GetOwner() const { return Manager; }
	void	 RegisterPreStepCallback(FPhysicsCallback C) { Pre.push_back(std::move(C)); }
	void	 RegisterPostStepCallback(FPhysicsCallback C) { Post.push_back(std::move(C)); }
	template <typename F>
	void WithRenderState(F&& Fn) const
	{
		Fn(Snapshot);
	}
	/** One physics step: what runs before one, the staged controls, the step, what runs after one. */
	void Step();
	void Publish();

	FCriticalSection			  CallbackMutex;
	mjModel*					  Model = nullptr;
	mjData*						  Data = nullptr;
	FMjRenderSnapshot			  Snapshot;
	std::vector<FPhysicsCallback> Pre, Post;
	std::vector<AMjArticulation*> Robots;
	AActor*						  Manager = nullptr;
};

/** (Nobody commands the robot from outside.) */
class FURLabRpcDispatcher
{
public:
	struct FOwners
	{
		struct FNames
		{
			bool Contains(const FName&) const { return false; }
		};
		FNames GetActiveOwners() const { return {}; }
	};
	FOwners GetControlOwnership() const { return {}; }
};
class AAMjManager : public AActor
{
public:
	static UMjPhysicsEngine*& Engine()
	{
		static UMjPhysicsEngine* E = nullptr;
		return E;
	}
	static UMjPhysicsEngine* ResolveEngine(const UObject*) { return Engine(); }
	static AAMjManager*		 GetManager() { return nullptr; }
	FURLabRpcDispatcher*	 GetStepDispatcher() const { return nullptr; }
	uint64					 GetLastAppliedFrameId() const { return Engine() ? Engine()->Snapshot.FrameId : 0; }
	double					 GetLastAppliedSimTime() const { return Engine() ? Engine()->Snapshot.SimTime : -1.0; }
};

/** An actuator, a joint or a body, by its id in the compiled model. */
class UMjNodeComponent : public USceneComponent
{
public:
	const TOptional<int32>& GetBoundId() const { return Id; }
	TOptional<int32>		Id;
	int32					Kind = 0;
};
class UMjBody : public UMjNodeComponent
{
public:
	FTransform GetComponentTransform() const override
	{
		const FMjRenderSnapshot& S = AAMjManager::Engine()->Snapshot;
		const int32				 b = Id.GetValue();
		return S.XPos.empty() ? FTransform() : FTransform(URLabAxisConv::MjQuatToUe(&S.XQuat[4 * b]), URLabAxisConv::MjPositionToUe(&S.XPos[3 * b]));
	}
};

class AMjArticulation : public APawn
{
public:
	static UClass* StaticClass()
	{
		static UClass C("MjArticulation", APawn::StaticClass(), nullptr);
		return &C;
	}
	UClass* GetClass() const override { return StaticClass(); }
	/** The robot's own parts of the model: every body under Root, with their joints and the actuators on them. Prefix: what the
	 *  compiled names have before the robot's own. */
	void			  Bind(const mjModel* M, const std::string& Prefix, int32 RootBody);
	UMjNodeComponent* GetActuator(const FString& Name) const
	{
		const auto It = ByName.find(*Name);
		return It == ByName.end() ? nullptr : It->second;
	}
	UMjNodeComponent* GetComponentByMjId(int32 ObjType, int32 Id) const
	{
		const auto It = ById.find({ ObjType, Id });
		return It == ById.end() ? nullptr : It->second;
	}
	UMjBody*			 GetBodyByMjId(int32 Id) const { return static_cast<UMjBody*>(GetComponentByMjId(mjOBJ_BODY, Id)); }
	TArray<UMjBody*>	 GetBodies() const { return Bodies; }
	const TArray<int32>& GetOwnedActuatorIds() const { return Owned_; }
	bool				 IsHoldingKeyframe() const { return false; }
	void				 StageInternalControl(int32 Id, double V)
	{
		if (Id >= 0 && Id < static_cast<int32>(Staged.size()))
		{
			Staged[Id] = V;
		}
	}
	double GetStaged(int32 Id) const { return Id >= 0 && Id < static_cast<int32>(Staged.size()) ? Staged[Id] : 0.0; }
	/** What an actuator none of RAMMS's motors is on does every step (an arm's controller): over the staged controls. */
	std::function<void(const mjModel*, mjData*)> Controller;
	void										 ApplyControls(const mjModel* M, mjData* D)
	{
		for (const int32 Id : Owned_)
		{
			D->ctrl[Id] = Staged[Id];
		}
		if (Controller)
		{
			Controller(M, D);
		}
	}

	uint8												 ControlSource = 0;
	TShimMulticast<>									 OnSimulationReset;
	std::map<std::string, UMjNodeComponent*>			 ByName;
	std::map<std::pair<int32, int32>, UMjNodeComponent*> ById;
	TArray<UMjBody*>									 Bodies;
	TArray<int32>										 Owned_;
	std::vector<double>									 Staged;
};

struct UMjActuatorRuntime
{
	static FVector2D GetControlRange(const UMjNodeComponent* A)
	{
		const mjModel* M = AAMjManager::Engine()->Model;
		const int32	   i = A->Id.GetValue();
		return FVector2D(static_cast<float>(M->actuator_ctrlrange[2 * i]), static_cast<float>(M->actuator_ctrlrange[2 * i + 1]));
	}
	static void	  SetControl(const UMjNodeComponent* A, double V) { Of(A)->StageInternalControl(A->Id.GetValue(), V); }
	static double GetControl(const UMjNodeComponent* A) { return Of(A)->GetStaged(A->Id.GetValue()); }
	static float  GetLength(const UMjNodeComponent* A)
	{
		const auto& S = AAMjManager::Engine()->Snapshot;
		return S.ActuatorLength.empty() ? 0.0f : static_cast<float>(S.ActuatorLength[A->Id.GetValue()]);
	}

private:
	static AMjArticulation* Of(const UMjNodeComponent* A) { return static_cast<AMjArticulation*>(A->GetOwner()); }
};
struct UMjJointRuntime
{
	static float GetPosition(const UMjNodeComponent* J)
	{
		const auto& S = AAMjManager::Engine()->Snapshot;
		return S.QPos.empty() ? 0.0f : static_cast<float>(S.QPos[AAMjManager::Engine()->Model->jnt_qposadr[J->Id.GetValue()]]);
	}
	static float GetVelocity(const UMjNodeComponent* J)
	{
		const auto& S = AAMjManager::Engine()->Snapshot;
		return S.QVel.empty() ? 0.0f : static_cast<float>(S.QVel[AAMjManager::Engine()->Model->jnt_dofadr[J->Id.GetValue()]]);
	}
};
