// A RAMMS robot's own components -- its base, drive modes, linkages, seat, curb controller, level assist -- running against a
// MuJoCo model without Unreal: the plugins' source files as they are, on Tools/CurbBench/shim and urlab/ in Unreal's and URLab's place.
// A C interface, for Python (../robot.py): the caller owns the model and its data.
//
// A frame is what a frame-locked one is in Unreal (urlab.LockedFrameSeconds): the state published, every component ticked on it,
// then the frame's physics steps, with what runs at the physics rate (speed loops, profiles, torque limits) before each.

#include "ShimURLab.h"

#include "Curb/RammsCurbLibrary.h"
#include "Ramms5BarLinkageController.h"
#include "RammsActuationBackendRegistry.h"
#include "RammsCurbNegotiationController.h"
#include "RammsDifferentialDriveController.h"
#include "RammsDriveModeSelector.h"
#include "RammsHolonomicDriveController.h"
#include "RammsLevelAssistComponent.h"
#include "RammsLowLevelDriveMode.h"
#include "RammsMujocoActuationBackend.h"
#include "RammsRammpGen1CurbController.h"
#include "RammsRobotBaseComponent.h"
#include "RammsRobotControlSurfaceComponent.h"
#include "RammsSeatMechanismController.h"
#include "Tasks/Task.h"

#include <array>
#include <fstream>
#include <sstream>

#ifdef _WIN32
	#define ROBOT_API extern "C" __declspec(dllexport)
#else
	#define ROBOT_API extern "C" __attribute__((visibility("default")))
#endif

// --- The world, its frames and the physics --------------------------------------

void UWorld::Begin(AActor* A)
{
	A->World = this;
	Actors.push_back(A);
	for (UActorComponent* C : A->Owned)
	{
		C->OnRegister();
	}
	for (UActorComponent* C : A->Owned)
	{
		C->PrimaryComponentTick.bEnabled = C->PrimaryComponentTick.bStartWithTickEnabled;
		C->InitializeComponent();
	}
	A->bBegun = true;
	for (UActorComponent* C : A->Owned)
	{
		C->BeginPlay();
	}
}

void UWorld::Tick(float DeltaSeconds)
{
	Delta = DeltaSeconds;
	Seconds += DeltaSeconds;
	++GFrameCounter;
	// In the groups' order, and in one of them in the components' own: but each after what it must follow, whose group it then
	// waits for.
	std::vector<UActorComponent*>			  Order;
	std::map<const UObject*, int>			  Group;
	std::function<int(UActorComponent*, int)> Visit = [&](UActorComponent* C, int Depth) -> int {
		if (const auto It = Group.find(C); It != Group.end())
		{
			return It->second;
		}
		int G = static_cast<int>(C->PrimaryComponentTick.TickGroup.GetValue());
		Group[C] = G; // (two that wait for each other: the first asked goes first)
		for (UObject* Before : C->PrimaryComponentTick.After)
		{
			UActorComponent* B = dynamic_cast<UActorComponent*>(Before);
			if (B && B->PrimaryComponentTick.bCanEverTick && B->PrimaryComponentTick.bEnabled)
			{
				G = std::max(G, Visit(B, Depth + 1));
			}
		}
		Group[C] = G;
		Order.push_back(C);
		return G;
	};
	for (AActor* A : Actors)
	{
		for (UActorComponent* C : A->Owned)
		{
			if (C->PrimaryComponentTick.bCanEverTick && C->PrimaryComponentTick.bEnabled)
			{
				Visit(C, 0);
			}
		}
	}
	bInTick = true;
	for (int G = TG_PrePhysics; G < TG_LastDemotable; ++G)
	{
		TickGroup = static_cast<ETickingGroup>(G);
		for (UActorComponent* C : Order)
		{
			if (Group[C] == G && C->PrimaryComponentTick.bEnabled)
			{
				C->TickComponent(DeltaSeconds, LEVELTICK_All, &C->PrimaryComponentTick);
			}
		}
		if (G == TG_PostPhysics)
		{
			Timers.Tick(DeltaSeconds);
		}
	}
	bInTick = false;
	FTSTicker::GetCoreTicker().Tick(DeltaSeconds);
}

void UMjPhysicsEngine::Publish()
{
	Snapshot.XPos.assign(Data->xpos, Data->xpos + 3 * Model->nbody);
	Snapshot.XQuat.assign(Data->xquat, Data->xquat + 4 * Model->nbody);
	Snapshot.QPos.assign(Data->qpos, Data->qpos + Model->nq);
	Snapshot.QVel.assign(Data->qvel, Data->qvel + Model->nv);
	Snapshot.ActuatorLength.assign(Data->actuator_length, Data->actuator_length + Model->nu);
	Snapshot.SimTime = Data->time;
	++Snapshot.FrameId;
}

void UMjPhysicsEngine::Step()
{
	for (std::size_t i = 0; i < Pre.size(); ++i)
	{
		Pre[i](Model, Data);
	}
	for (AMjArticulation* R : Robots)
	{
		R->ApplyControls(Model, Data);
	}
	mj_step(Model, Data);
	for (std::size_t i = 0; i < Post.size(); ++i)
	{
		Post[i](Model, Data);
	}
}

void AMjArticulation::Bind(const mjModel* M, const std::string& Prefix, int32 RootBody)
{
	const auto Mine = [&](int32 Body) { return Body > 0 && M->body_rootid[Body] == RootBody; };
	const auto Add = [&](UMjNodeComponent* C, int32 Kind, int32 Id) {
		const char*		  Given = mj_id2name(M, Kind, Id);
		const std::string Name = Given ? Given : "";
		const std::string Own = Name.rfind(Prefix, 0) == 0 ? Name.substr(Prefix.size()) : Name;
		C->Id = Id;
		C->Kind = Kind;
		C->ObjectName = FName(Own.c_str());
		C->Owner = this;
		C->Outer = this;
		ById[{ Kind, Id }] = C;
		if (Kind == mjOBJ_ACTUATOR)
		{
			ByName[Own] = C;
		}
	};
	Staged.assign(M->nu, 0.0);
	for (int32 b = 1; b < M->nbody; ++b)
	{
		if (Mine(b))
		{
			UMjBody* B = new UMjBody();
			Add(B, mjOBJ_BODY, b);
			Bodies.Add(B);
		}
	}
	for (int32 j = 0; j < M->njnt; ++j)
	{
		if (Mine(M->jnt_bodyid[j]))
		{
			Add(new UMjNodeComponent(), mjOBJ_JOINT, j);
		}
	}
	for (int32 a = 0; a < M->nu; ++a)
	{
		const char* Given = mj_id2name(M, mjOBJ_ACTUATOR, a);
		if (Given && std::string(Given).rfind(Prefix, 0) == 0)
		{
			Add(new UMjNodeComponent(), mjOBJ_ACTUATOR, a);
			Owned_.Add(a);
		}
	}
}

// --- A robot --------------------------------------------------------------------

namespace
{
	/** What a call ran into that Unreal would have stopped on (a check, an index out of an array): kept for robot_error, since nothing
	 *  thrown may leave the library. */
	std::string GWrong;
#define OR_KEPT(...)                    \
	catch (const std::exception& Wrong) \
	{                                   \
		GWrong = Wrong.what();          \
		return __VA_ARGS__;             \
	}

	/** The components of RAMMS there are here, by the class names a robot's record has (without the U). */
	UActorComponent* Make(const std::string& Class)
	{
		if (Class == "RammsRobotBaseComponent")
			return new URammsRobotBaseComponent();
		if (Class == "RammsRobotControlSurfaceComponent")
			return new URammsRobotControlSurfaceComponent();
		if (Class == "RammsHolonomicDriveController")
			return new URammsHolonomicDriveController();
		if (Class == "RammsDifferentialDriveController")
			return new URammsDifferentialDriveController();
		if (Class == "Ramms5BarLinkageController")
			return new URamms5BarLinkageController();
		if (Class == "RammsSeatMechanismController")
			return new URammsSeatMechanismController();
		if (Class == "RammsLowLevelDriveMode")
			return new URammsLowLevelDriveMode();
		if (Class == "RammsDriveModeSelector")
			return new URammsDriveModeSelector();
		if (Class == "RammsCurbNegotiationController")
			return new URammsCurbNegotiationController();
		if (Class == "RammsRammpGen1CurbController")
			return new URammsRammpGen1CurbController();
		if (Class == "RammsLevelAssistComponent")
			return new URammsLevelAssistComponent();
		return nullptr;
	}

	/** Whether geom G is clear of box B, by more than both their margins: apart along one of the box's own axes. */
	bool ClearOfBox(const mjModel* M, const mjData* D, int G, int B)
	{
		const mjtNum *R = D->geom_xmat + 9 * G, *Q = D->geom_xmat + 9 * B, *Aabb = M->geom_aabb + 6 * G, *Size = M->geom_size + 3 * B;
		const mjtNum  Gap = M->geom_margin[G] + M->geom_margin[B] + 1e-9;
		mjtNum		  C[3];
		for (int i = 0; i < 3; ++i)
		{
			C[i] = D->geom_xpos[3 * G + i] - D->geom_xpos[3 * B + i] + R[3 * i] * Aabb[0] + R[3 * i + 1] * Aabb[1] + R[3 * i + 2] * Aabb[2];
		}
		for (int k = 2; k >= 0; --k) // (its top first: that is what most are clear of)
		{
			const mjtNum At = Q[k] * C[0] + Q[3 + k] * C[1] + Q[6 + k] * C[2];
			mjtNum		 Half = Size[k];
			for (int i = 0; i < 3; ++i)
			{
				Half += std::fabs(Q[k] * R[i] + Q[3 + k] * R[3 + i] + Q[6 + k] * R[6 + i]) * Aabb[3 + i];
			}
			if (std::fabs(At) > Half + Gap)
			{
				return true;
			}
		}
		return false;
	}
	/** MuJoCo's contact filter: its own, by the geoms' bits, and those left out that a box is clear of. The ground's boxes are meters
	 *  across: its test by bounding spheres finds every part of the robot near them, and half of a crossing went into looking for
	 *  the contacts of parts high over the ground. What it leaves out has none: the same contacts, the same crossing. */
	int NoContact(const mjModel* M, mjData* D, int A, int B)
	{
		return (!(M->geom_contype[A] & M->geom_conaffinity[B]) && !(M->geom_contype[B] & M->geom_conaffinity[A]))
				|| (M->geom_type[B] == mjGEOM_BOX && ClearOfBox(M, D, A, B)) || (M->geom_type[A] == mjGEOM_BOX && ClearOfBox(M, D, B, A))
			? 1
			: 0;
	}

	/** What the physics itself says of a run, step by step. */
	struct FMeter
	{
		bool				bOn = false;
		int					Root = -1, Rider = -1;
		std::vector<int>	WheelOf; // per body: the wheel it is part of (an index into Hubs), or -1
		std::vector<int>	Hubs;	 // the wheels' bodies
		std::vector<double> Radius;	 // and their radii (m)
		std::vector<int>	Ground;	 // the geoms that are the ground
		std::vector<double> Last;	 // when each wheel last bore
		std::vector<int>	Legs;	 // the position motors, by actuator
		std::vector<double> Rated;	 // and the most each gives (its range as it was: a torque limit narrows it on the way)
		double				Weight = 0.0;
		double				MinMargin = 1e9, MinMarginAt = 0.0, MaxTilt = 0.0, MaxTiltAt = 0.0;
		double				Strike = 0.0, StrikeAt = 0.0; // the hardest a body that is no wheel met the ground (N, all its contacts)
		int					StrikeBody = -1;
		std::vector<double> Hit;								 // this step's, by body
		double				Face = 0.0, FaceAt = 0.0;			 // the hardest a wheel ran into something upright: the curb's face (N, all its contacts)
		int					FaceWheel = -1;
		std::vector<double> Pushed;								 // this step's, by wheel
		std::vector<bool>	Carried;							 // whether the curb controller has each wheel up and on its way across
		double				Clearance = -1e9;					 // the least one of those had over the ground as it is (m; under -1e8: none was)
		std::vector<bool>	SetDown;							 // whether it has each wheel on its way down
		double				AirLoad = 0.0, Early = 0.0;			 // the most load it read for one of those in the last 2 cm of air (N); how high the highest was that it took for down (m)
		double				Yaw = 0.0, Turned = 0.0, Turn = 0.0; // the heading as it was last, how far it has turned, and the most it had (rad, + to the right)
		bool				bYaw = false;
		std::vector<bool>	Seat;					   // whether it is one of the seat's
		double				Steps = 0.0, Rocked = 0.0; // in all, and with its center of mass outside what it stands on
		struct FWork
		{
			double AtLimit = 0.0, Most = 0.0; // steps with one at its limit, and the most any gave of what it can
			int	   Motor = -1;
		} Work[2];											   // the legs', the seat's
		double V[3] = {}, A[3] = {}, PeakA = 0.0, SumA2 = 0.0; // the rider's
		bool   bV = false;

		static double Cross(const double* O, const double* P, const double* Q) { return (P[0] - O[0]) * (Q[1] - O[1]) - (P[1] - O[1]) * (Q[0] - O[0]); }
		/** How far P is from the stretch A B. */
		static double Off(const std::array<double, 2>& A, const std::array<double, 2>& B, const double* P)
		{
			const double DX = B[0] - A[0], DY = B[1] - A[1], Sq = DX * DX + DY * DY;
			const double U = Sq > 0.0 ? std::min(1.0, std::max(0.0, ((P[0] - A[0]) * DX + (P[1] - A[1]) * DY) / Sq)) : 0.0;
			return std::hypot(P[0] - A[0] - U * DX, P[1] - A[1] - U * DY);
		}
		/** How far inside the hull of the points P is (< 0: outside; on two of them or one, how far off those; on none, a meter). */
		static double Inside(std::vector<std::array<double, 2>> Pts, const double* P)
		{
			if (Pts.size() < 3)
			{
				return Pts.empty() ? -1.0 : -Off(Pts.front(), Pts.back(), P);
			}
			std::sort(Pts.begin(), Pts.end());
			std::vector<std::array<double, 2>> Hull(2 * Pts.size());
			std::size_t						   k = 0;
			for (std::size_t i = 0; i < Pts.size(); ++i)
			{
				while (k >= 2 && Cross(Hull[k - 2].data(), Hull[k - 1].data(), Pts[i].data()) <= 0.0)
				{
					--k;
				}
				Hull[k++] = Pts[i];
			}
			for (std::size_t i = Pts.size() - 1, t = k + 1; i > 0; --i)
			{
				while (k >= t && Cross(Hull[k - 2].data(), Hull[k - 1].data(), Pts[i - 1].data()) <= 0.0)
				{
					--k;
				}
				Hull[k++] = Pts[i - 1];
			}
			double Least = 1e9;
			for (std::size_t i = 0; i + 1 < k; ++i)
			{
				const double DX = Hull[i + 1][0] - Hull[i][0], DY = Hull[i + 1][1] - Hull[i][1], L = std::sqrt(DX * DX + DY * DY);
				if (L > 1e-9)
				{
					Least = std::min(Least, Cross(Hull[i].data(), Hull[i + 1].data(), P) / L);
				}
			}
			return Least;
		}
		/** How high P is over the ground. */
		double Over(const mjModel* M, const mjData* D, const double* P) const
		{
			const double Down[3] = { 0.0, 0.0, -1.0 };
			double		 Least = 1e9;
			for (const int g : Ground)
			{
				const int	 Type = M->geom_type[g];
				const double T = Type == mjGEOM_MESH ? mj_rayMesh(M, D, g, P, Down, nullptr)
					: Type == mjGEOM_HFIELD			 ? mj_rayHfield(M, D, g, P, Down, nullptr)
													 : mju_rayGeom(D->geom_xpos + 3 * g, D->geom_xmat + 9 * g, M->geom_size + 3 * g, P, Down, Type, nullptr);
				Least = T >= 0.0 ? std::min(Least, T) : Least;
			}
			return Least;
		}
		/** A wheel's gap to the ground, its rim along the way it rolls: a lip a radius ahead is cleared by the hub alone. */
		double Gap(const mjModel* M, const mjData* D, std::size_t w) const
		{
			const double* Hub = D->xpos + 3 * Hubs[w];
			const double* X = D->xmat + 9 * Root;
			const double  L = std::max(1e-9, std::hypot(X[0], X[3])), R = Radius[w];
			double		  Least = 1e9;
			for (int k = 0; k < 13; ++k)
			{
				const double U = R * (k / 6.0 - 1.0), P[3] = { Hub[0] + U * X[0] / L, Hub[1] + U * X[3] / L, Hub[2] + R };
				Least = std::min(Least, Over(M, D, P) - R - std::sqrt(std::max(0.0, R * R - U * U)));
			}
			return Least;
		}
		void Step(const mjModel* M, const mjData* D)
		{
			const double Now = D->time;
			const double At = std::atan2(D->xmat[9 * Root + 3], D->xmat[9 * Root]);
			Turned -= bYaw ? std::remainder(At - Yaw, 2.0 * 3.14159265358979323846) : 0.0;
			Yaw = At;
			bYaw = true;
			Turn = std::fabs(Turned) > std::fabs(Turn) ? Turned : Turn;
			for (std::size_t w = 0; w < Hubs.size(); ++w)
			{
				if (Carried[w])
				{
					const double G = Gap(M, D, w);
					Clearance = Clearance < -1e8 ? G : std::min(Clearance, G);
				}
			}
			std::fill(Hit.begin(), Hit.end(), 0.0);
			std::fill(Pushed.begin(), Pushed.end(), 0.0);
			for (int c = 0; c < D->ncon; ++c)
			{
				const mjContact& C = D->contact[c];
				if (C.efc_address < 0)
				{
					continue;
				}
				const int  B0 = M->geom_bodyid[C.geom[0]], B1 = M->geom_bodyid[C.geom[1]];
				const bool bMine0 = M->body_rootid[B0] == Root, bMine1 = M->body_rootid[B1] == Root;
				if (bMine0 == bMine1)
				{
					continue;
				}
				double F[6];
				mj_contactForce(M, D, c, F);
				const int Body = bMine0 ? B0 : B1, W = WheelOf[Body];
				if (W < 0)
				{
					Hit[Body] += F[0];
					if (Hit[Body] > Strike)
					{
						Strike = Hit[Body];
						StrikeAt = Now;
						StrikeBody = Body;
					}
				}
				else
				{
					// Against a wall it does not stand, however hard: what bears is what of it is upward.
					const double Up = std::fabs(C.frame[2]);
					if (F[0] * Up > 0.01 * Weight)
					{
						Last[W] = Now;
					}
					Pushed[W] += Up < 0.5 ? F[0] : 0.0;
					if (Pushed[W] > Face)
					{
						Face = Pushed[W];
						FaceAt = Now;
						FaceWheel = W;
					}
				}
			}
			// What it stands on: the wheels that bear, and those a hair over the ground, which bear as soon as it leans on them.
			std::vector<std::array<double, 2>> Pts;
			for (std::size_t w = 0; w < Hubs.size(); ++w)
			{
				const double* Hub = D->xpos + 3 * Hubs[w];
				if (Now - Last[w] <= 0.05 || Over(M, D, Hub) - Radius[w] < 0.005)
				{
					Pts.push_back({ Hub[0], Hub[1] });
				}
			}
			const double Margin = Inside(Pts, D->subtree_com + 3 * Root);
			Rocked += Margin < 0.0 ? 1.0 : 0.0;
			if (Margin < MinMargin)
			{
				MinMargin = Margin;
				MinMarginAt = Now;
			}
			const double Tilt = std::acos(std::min(1.0, std::max(-1.0, D->xmat[9 * Root + 8]))) * 180.0 / 3.14159265358979323846;
			if (Tilt > MaxTilt)
			{
				MaxTilt = Tilt;
				MaxTiltAt = Now;
			}
			bool bLimit[2] = {};
			for (std::size_t i = 0; i < Legs.size(); ++i)
			{
				const int	 a = Legs[i];
				const double Share = Rated[i] > 0.0 ? std::fabs(D->actuator_force[a]) / Rated[i] : 0.0;
				FWork&		 W = Work[Seat[i] ? 1 : 0];
				bLimit[Seat[i] ? 1 : 0] |= Share > 0.995;
				if (Share > W.Most)
				{
					W.Most = Share;
					W.Motor = a;
				}
			}
			Work[0].AtLimit += bLimit[0] ? 1.0 : 0.0;
			Work[1].AtLimit += bLimit[1] ? 1.0 : 0.0;
			Steps += 1.0;
			if (Rider >= 0)
			{
				// The velocity of the rider's own center, and its rate over two first orders of 50 ms.
				const double* W = D->cvel + 6 * Rider;
				const double* O = D->subtree_com + 3 * M->body_rootid[Rider];
				const double* X = D->xipos + 3 * Rider;
				const double  R0[3] = { X[0] - O[0], X[1] - O[1], X[2] - O[2] };
				const double  Vel[3] = { W[3] + W[1] * R0[2] - W[2] * R0[1], W[4] + W[2] * R0[0] - W[0] * R0[2], W[5] + W[0] * R0[1] - W[1] * R0[0] };
				if (!bV)
				{
					std::copy(Vel, Vel + 3, V);
					bV = true;
				}
				const double K = M->opt.timestep / 0.05;
				double		 Sq = 0.0;
				for (int i = 0; i < 3; ++i)
				{
					const double Raw = (Vel[i] - V[i]) / 0.05; // V follows Vel: their difference is the rate over 50 ms
					V[i] += K * (Vel[i] - V[i]);
					A[i] += K * (Raw - A[i]);
					Sq += A[i] * A[i];
				}
				PeakA = std::max(PeakA, std::sqrt(Sq));
				SumA2 += Sq;
			}
		}
	};

	struct FRobot
	{
		mjModel*							Model = nullptr;
		mjData*								Data = nullptr;
		UMjPhysicsEngine					Engine;
		UWorld								World;
		AMjArticulation						Pawn;
		std::map<std::string, UObject*>		Named; // tables by path, components by name
		std::string							Prefix, Notes;
		URammsRobotBaseComponent*			Base = nullptr;
		URammsRobotControlSurfaceComponent* Surface = nullptr;
		URammsCurbNegotiationController*	Curb = nullptr;
		URammsRammpGen1CurbController*  	Gen1 = nullptr;
		URammsDriveModeSelector*			Modes = nullptr;
		std::string							Reply;
		/** How what the traces see of the ground is off from what is there (robot_seen). */
		bool			 bOff = false;
		FVector			 EdgeAt = FVector::ZeroVector, EdgeNormal = FVector::ZeroVector, Shift = FVector::ZeroVector;
		double			 NearCm = 0.0, FarCm = 0.0;
		std::vector<int> Ground; // the geoms that are the ground
		FMeter			 Meter;
	};

	std::string Escape(const std::string& S)
	{
		std::string Out;
		for (const char C : S)
		{
			if (C == '"' || C == '\\')
			{
				Out += '\\';
			}
			Out += static_cast<unsigned char>(C) < 0x20 ? ' ' : C;
		}
		return Out;
	}

	bool TraceGround(const FRobot& R, const FVector& From, const FVector& To, FHitResult& Out)
	{
		double P[3], Q[3];
		URLabAxisConv::UePositionToMj(From + R.Shift, P);
		URLabAxisConv::UePositionToMj(To + R.Shift, Q);
		const double Vec[3] = { Q[0] - P[0], Q[1] - P[1], Q[2] - P[2] };
		double		 Best = 2.0, Normal[3] = { 0.0, 0.0, 1.0 };
		for (const int g : R.Ground)
		{
			double		 N[3] = { 0.0, 0.0, 0.0 };
			const int	 Type = R.Model->geom_type[g];
			const double T = Type == mjGEOM_MESH ? mj_rayMesh(R.Model, R.Data, g, P, Vec, N)
				: Type == mjGEOM_HFIELD			 ? mj_rayHfield(R.Model, R.Data, g, P, Vec, N)
												 : mju_rayGeom(R.Data->geom_xpos + 3 * g, R.Data->geom_xmat + 9 * g, R.Model->geom_size + 3 * g, P, Vec, Type, N);
			if (T >= 0.0 && T < Best)
			{
				Best = T;
				std::memcpy(Normal, N, sizeof(Normal));
			}
		}
		if (Best > 1.0)
		{
			return false;
		}
		Out.bBlockingHit = true;
		Out.Time = static_cast<float>(Best);
		Out.Location = Out.ImpactPoint = From + (To - From) * Best;
		if (R.bOff)
		{
			Out.ImpactPoint.Z += ((Out.ImpactPoint + R.Shift - R.EdgeAt) | R.EdgeNormal) < 0.0 ? R.NearCm : R.FarCm;
			Out.Location = Out.ImpactPoint;
		}
		Out.Normal = Out.ImpactNormal = URLabAxisConv::MjDirectionToUe(Normal).GetSafeNormal();
		Out.Distance = static_cast<float>((To - From).Size() * Best);
		return true;
	}

	/** Fills a component from its record; what the record has that it does not is noted (what Unreal's own classes add aside). */
	void Fill(FRobot& R, UActorComponent& C, const FShimValue& Props)
	{
		static const char* const Unreals[] = { "autoactivate", "componenttags", "iseditoronly", "replicateusingregisteredsubobjectlist", "replicates" };
		FShimFieldVisitor		 Each(Props);
		C.ShimVisit(Each);
		for (const std::string& P : Each.Problems)
		{
			R.Notes += *C.GetName() + std::string(".") + P + "\n";
		}
		for (const std::string& U : Each.Unknown())
		{
			if (std::none_of(std::begin(Unreals), std::end(Unreals), [&](const char* Of) { return U == Of; }))
			{
				R.Notes += *C.GetName() + std::string(".") + U + " unknown\n";
			}
		}
	}

	std::string Vec(const FVector& V)
	{
		char B[96];
		std::snprintf(B, sizeof(B), "[%.4f,%.4f,%.4f]", V.X, V.Y, V.Z);
		return B;
	}
	std::string Num(double V, const char* Fmt = "%.6g")
	{
		if (!std::isfinite(V))
		{
			return "null";
		}
		char B[64];
		std::snprintf(B, sizeof(B), Fmt, V);
		return B;
	}
	/** A struct's numbers, by their names. */
	struct FNumbers
	{
		std::string Out;
		template <typename T>
		void Property(const char* Name, T& V)
		{
			if constexpr (std::is_same_v<T, bool>)
			{
				Out += std::string(",\"") + Name + "\":" + (V ? "true" : "false");
			}
			else if constexpr (std::is_arithmetic_v<T>)
			{
				Out += std::string(",\"") + Name + "\":" + Num(static_cast<double>(V));
			}
		}
		template <typename G, typename Q>
		void Bits(const char*, G&&, Q&&)
		{
		}
	};
} // namespace

/** What the call before ran into, once; null where it was nothing. */
ROBOT_API const char* robot_error()
{
	static std::string Said;
	Said.swap(GWrong);
	GWrong.clear();
	return Said.empty() ? nullptr : Said.c_str();
}

/** A robot from its record (robot.json: a pawn's components with their properties, and its data tables), in Model with Data as
 *  they stand. Its names in the model begin with the pawn's own. Null, with why in Why, where it cannot be made. */
ROBOT_API void* robot_new(mjModel* Model, mjData* Data, const char* Record, char* Why, int WhySize)
try
{
	const auto Fail = [&](const std::string& S) -> void* {
		std::snprintf(Why, WhySize, "%s", S.c_str());
		return nullptr;
	};
	if (mj_version() != mjVERSION_HEADER)
	{
		return Fail("built with MuJoCo " + std::to_string(mjVERSION_HEADER) + ", running with " + std::to_string(mj_version()));
	}
	FShimValue Root;
	if (!FShimValue::FromJson(Record, Root))
	{
		return Fail("the robot's record is not JSON");
	}
	const FShimValue* Pawns = Root.Field("pawns");
	if (!Pawns || Pawns->Items.empty())
	{
		return Fail("the record has no robot");
	}
	const FShimValue& P = Pawns->Items[0];
	const FShimValue* Components = P.Field("components");
	int32			  RootBody = -1;
	const FShimValue* Called = P.Field("name");
	const std::string Pre = (Called ? Called->Word : std::string()) + "_";
	for (int32 b = 1; b < Model->nbody && RootBody < 0; ++b)
	{
		const char* Name = mj_id2name(Model, mjOBJ_BODY, b);
		if (Name && std::string(Name).rfind(Pre, 0) == 0)
		{
			RootBody = Model->body_rootid[b];
		}
	}
	if (RootBody < 0 || !Components)
	{
		return Fail("no body of the model begins with " + Pre);
	}

	// Nothing of the last one's: its settings of console variables, its clock.
	RammsCurb::AttachLibrary(); // (its settings are console variables from then on)
	for (IConsoleVariable* V : IConsoleManager::Get().Variables)
	{
		V->Reset();
	}
	FRobot* R = new FRobot();
	GShimClock = [R] { return R->Data->time; };
	R->Model = Model;
	R->Data = Data;
	R->Prefix = Pre;
	R->Engine.Model = Model;
	R->Engine.Data = Data;
	R->Engine.Robots.push_back(&R->Pawn);
	AAMjManager::Engine() = &R->Engine;
	R->Pawn.Bind(Model, Pre, RootBody);
	// (Its bodies are components of it too: RAMMP Gen1's curb controller finds its wheels by their names.)
	for (UMjBody* Body : R->Pawn.Bodies)
	{
		R->Pawn.Owned.push_back(Body);
	}
	R->Pawn.Staged.assign(Data->ctrl, Data->ctrl + Model->nu); // what none of these commands (an arm's joint) stays as it is
	R->Pawn.ObjectName = FName("robot");
	for (int32 g = 0; g < Model->ngeom; ++g)
	{
		if (Model->body_rootid[Model->geom_bodyid[g]] != RootBody && (Model->geom_contype[g] || Model->geom_conaffinity[g]))
		{
			R->Ground.push_back(g);
		}
	}
	R->World.Trace = [R](const FVector& From, const FVector& To, FHitResult& Out) { return TraceGround(*R, From, To, Out); };
	RammsActuationBackends::RegisterMujocoFactory(FRammsActuationBackendFactory::CreateLambda([](URammsRobotBaseComponent&) -> IRammsActuationBackend* { return new FRammsMujocoActuationBackend(); }));

	if (const FShimValue* Tables = Root.Field("tables"))
	{
		for (const auto& T : Tables->Fields)
		{
			UDataTable* Table = new UDataTable();
			FShimValue	Rows = T.second;
			if (Rows.Kind == FShimValue::EKind::Word)
			{
				FShimValue Parsed;
				FShimValue::FromJson(Rows.Word, Parsed);
				Rows = Parsed;
			}
			Table->ObjectName = FName(T.first.c_str());
			Table->SetJson(Rows);
			R->Named[T.first] = Table;
		}
	}
	std::vector<std::pair<UActorComponent*, const FShimValue*>> Made;
	for (const FShimValue& C : Components->Items)
	{
		const FShimValue* Class = C.Field("class");
		const FShimValue* Name = C.Field("name");
		UActorComponent*  Component = Class ? Make(Class->Word) : nullptr;
		if (!Component && Class && Class->Word.find("Curb") != std::string::npos)
		{
			R->Notes += "there is no " + Class->Word + " here: the robot has none of what it does\n";
		}
		if (!Component || !Name)
		{
			continue;
		}
		Component->ObjectName = FName(Name->Word.c_str());
		R->Named[Name->Word] = Component;
		R->Pawn.AddComponent(Component);
		// (What is the robot's own, where the record has that by itself: the rest is as the C++ here has it, as in Unreal.)
		Made.emplace_back(Component, C.Field("own") ? C.Field("own") : C.Field("props"));
		if (const FShimValue* Every = C.Field("tick_interval"); Every && std::strtod(Every->Word.c_str(), nullptr) > 0.0)
		{
			R->Notes += *Component->GetName() + std::string(" ticks every ") + Every->Word + " s in Unreal, and every frame here\n";
		}
	}
	ShimFindObject = [R](const FShimValue& V) -> UObject* {
		const FShimValue* Key = V.Field("table") ? V.Field("table") : V.Field("object");
		const auto		  It = Key ? R->Named.find(Key->Word) : R->Named.end();
		return It == R->Named.end() ? nullptr : It->second;
	};
	for (const auto& [Component, Props] : Made)
	{
		if (Props)
		{
			Fill(*R, *Component, *Props);
		}
	}
	R->Base = R->Pawn.FindComponentByClass<URammsRobotBaseComponent>();
	R->Surface = R->Pawn.FindComponentByClass<URammsRobotControlSurfaceComponent>();
	R->Curb = R->Pawn.FindComponentByClass<URammsCurbNegotiationController>();
	R->Gen1 = R->Pawn.FindComponentByClass<URammsRammpGen1CurbController>();
	R->Modes = R->Pawn.FindComponentByClass<URammsDriveModeSelector>();
	mjcb_contactfilter = NoContact;
	GShimTaskSeconds = 0.0;
	return R;
}
OR_KEPT(nullptr)

/** The components' play begins (the model is where it should start). */
ROBOT_API void robot_begin(void* H)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	R.Engine.Publish();
	R.World.Begin(&R.Pawn);
}
OR_KEPT()

/** An actuator RAMMS's motors do not command, held at a control (an arm's joints, stowed). */
ROBOT_API int robot_hold(void* H, const char* Actuator, double Control)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	if (UMjNodeComponent* A = R.Pawn.GetActuator(FString(Actuator)))
	{
		R.Pawn.StageInternalControl(A->Id.GetValue(), Control);
		return 1;
	}
	return 0;
}
OR_KEPT(0)

/** One frame: the state published, every component ticked. (Its physics: robot_step.) */
ROBOT_API void robot_tick(void* H, double Seconds)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	AAMjManager::Engine() = &R.Engine;
	R.Engine.Publish();
	R.World.Tick(static_cast<float>(Seconds));
	if (R.Meter.bOn)
	{
		FMeter&								T = R.Meter;
		const TArray<FRammsCurbWheelStatus> Now = R.Curb ? R.Curb->GetWheelStatus() : TArray<FRammsCurbWheelStatus>();
		for (std::size_t w = 0; w < T.Carried.size(); ++w)
		{
			const FRammsCurbWheelStatus W = static_cast<int32>(w) < Now.Num() ? Now[static_cast<int32>(w)] : FRammsCurbWheelStatus();
			// What the controller makes of a wheel that nothing has touched for a frame: the load it reads for one on its way down,
			// where it is near enough to the ground for that to be taken for it, and how high it was when taken for down.
			const double Over = T.SetDown[w] && R.Data->time - T.Last[w] > std::max(0.05, Seconds) ? T.Gap(R.Model, R.Data, w) : -1.0;
			if (Over > 0.0)
			{
				T.AirLoad = W.State == ERammsCurbWheelState::Planting && Over < 0.02 ? std::max(T.AirLoad, static_cast<double>(W.LoadEstimateN)) : T.AirLoad;
				T.Early = W.State == ERammsCurbWheelState::Loading ? std::max(T.Early, Over) : T.Early;
			}
			T.SetDown[w] = W.State == ERammsCurbWheelState::Planting;
			T.Carried[w] = W.State == ERammsCurbWheelState::Clear;
		}
	}
}
OR_KEPT()

using FRobotStep = void (*)(void*);
/** Physics steps, each with what runs at the physics rate; After, where given, called after each. */
ROBOT_API void robot_step(void* H, int Steps, FRobotStep After, void* Context)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	for (int i = 0; i < Steps; ++i)
	{
		R.Engine.Step();
		if (R.Meter.bOn)
		{
			R.Meter.Step(R.Model, R.Data);
		}
		if (After)
		{
			After(Context);
		}
	}
}
OR_KEPT()

/** Measures every physics step from here on, afresh: what the robot stands on by the curb controller's wheels, how hard its position
 *  motors work, what of it meets the ground beside its wheels, what those run into, and what the rider feels. (Which wheels it has
 *  up, RAMMP Gen1's controller does not say: of those there is no clearance.) */
ROBOT_API int robot_meter(void* H)
try
{
	FRobot&		   R = *static_cast<FRobot*>(H);
	FMeter&		   T = R.Meter;
	const mjModel* M = R.Model;
	T = FMeter();
	if ((!R.Curb && !R.Gen1) || !R.Base)
	{
		return 0;
	}
	const auto Id = [&](const FName& Motor) {
		const UMjNodeComponent* A = R.Pawn.GetActuator(Motor.ToString());
		return A ? A->Id.GetValue() : -1;
	};
	T.Ground = R.Ground;
	std::vector<std::pair<int, float>> Wheels; // their hubs' bodies, and radii (cm)
	if (R.Curb)
	{
		for (const FRammsCurbLeg& Leg : R.Curb->Legs)
		{
			const int a = Id(Leg.Wheel.MotorId);
			Wheels.emplace_back(a < 0 ? -1 : M->jnt_bodyid[M->actuator_trnid[2 * a]], Leg.WheelRadiusCm);
		}
	}
	else
	{
		const FRammsRammpGen1CurbConfig& C = R.Gen1->Config;
		for (const auto& [Body, Radius] : { std::pair(C.DriveWheelLeftBody, C.DriveWheelRadiusCm), std::pair(C.DriveWheelRightBody, C.DriveWheelRadiusCm),
				 std::pair(C.FrontOmniLeftBody, C.FrontOmniRadiusCm), std::pair(C.FrontOmniRightBody, C.FrontOmniRadiusCm),
				 std::pair(C.RearOmniLeftBody, C.RearOmniRadiusCm), std::pair(C.RearOmniRightBody, C.RearOmniRadiusCm) })
		{
			Wheels.emplace_back(mj_name2id(M, mjOBJ_BODY, (R.Prefix + *Body.ToString()).c_str()), Radius);
		}
	}
	for (const auto& [Body, Radius] : Wheels)
	{
		if (Body < 0)
		{
			return 0;
		}
		T.Hubs.push_back(Body);
		T.Radius.push_back(Radius / 100.0);
	}
	if (T.Hubs.empty())
	{
		return 0;
	}
	T.Root = M->body_rootid[T.Hubs[0]];
	T.Rider = mj_name2id(M, mjOBJ_BODY, (R.Prefix + "rider").c_str());
	T.Weight = M->body_subtreemass[T.Root] * 9.81;
	T.WheelOf.assign(M->nbody, -1);
	for (int b = 1; b < M->nbody; ++b)
	{
		for (int k = b; k > 0; k = M->body_parentid[k])
		{
			const auto It = std::find(T.Hubs.begin(), T.Hubs.end(), k);
			if (It != T.Hubs.end())
			{
				T.WheelOf[b] = static_cast<int>(It - T.Hubs.begin());
				break;
			}
		}
	}
	T.Last.assign(T.Hubs.size(), -1e9);
	T.Carried.assign(T.Hubs.size(), false);
	T.SetDown.assign(T.Hubs.size(), false);
	T.Hit.assign(M->nbody, 0.0);
	T.Pushed.assign(T.Hubs.size(), 0.0);
	for (const FName& Motor : R.Base->GetMotorIds())
	{
		const int a = Id(Motor);
		if (a >= 0 && R.Base->GetMotorType(Motor) == ERammsActuatorType::Position)
		{
			T.Legs.push_back(a);
			T.Seat.push_back(R.Curb && (Motor == R.Curb->Seat.TiltMotor || Motor == R.Curb->Seat.Linkage.ProximalMotorA || Motor == R.Curb->Seat.Linkage.ProximalMotorB));
			T.Rated.push_back(M->actuator_forcelimited[a] ? std::max(std::fabs(M->actuator_forcerange[2 * a]), std::fabs(M->actuator_forcerange[2 * a + 1])) : 0.0);
		}
	}
	T.bOn = true;
	return 1;
}
OR_KEPT(0)
/** How far a wheel (of the curb controller's, in its order) is over the ground, along its rim (cm; < 0 in it). */
ROBOT_API double robot_gap(void* H, int Wheel)
try
{
	const FRobot& R = *static_cast<FRobot*>(H);
	SHIM_CHECK(R.Meter.bOn && Wheel >= 0 && Wheel < static_cast<int>(R.Meter.Hubs.size()));
	return 100.0 * R.Meter.Gap(R.Model, R.Data, Wheel);
}
OR_KEPT(0.0)
/** What it measured. */
ROBOT_API const char* robot_measured(void* H)
try
{
	FRobot&		   R = *static_cast<FRobot*>(H);
	const FMeter&  T = R.Meter;
	const mjModel* M = R.Model;
	const auto	   Name = [&](int Kind, int Id) {
		const char* N = Id >= 0 ? mj_id2name(M, Kind, Id) : nullptr;
		return std::string(N ? N : "").substr(N ? R.Prefix.size() : 0);
	};
	R.Reply = "{\"margin\":" + Num(T.MinMargin * 100.0) + ",\"margin_at\":" + Num(T.MinMarginAt) + ",\"tilt\":" + Num(T.MaxTilt) + ",\"tilt_at\":" + Num(T.MaxTiltAt)
		+ ",\"strike\":" + Num(T.Strike) + ",\"strike_at\":" + Num(T.StrikeAt) + ",\"strike_body\":\"" + Name(mjOBJ_BODY, T.StrikeBody) + "\",\"face\":" + Num(T.Face) + ",\"face_at\":" + Num(T.FaceAt)
		+ ",\"face_wheel\":\"" + Name(mjOBJ_BODY, T.FaceWheel < 0 ? -1 : T.Hubs[T.FaceWheel]) + "\",\"peak\":" + Num(T.PeakA)
		+ ",\"shake\":" + Num(T.Steps > 0.0 ? std::sqrt(T.SumA2 / T.Steps) : 0.0) + ",\"rocked\":" + Num(T.Rocked * M->opt.timestep)
		+ ",\"clearance\":" + (T.Clearance < -1e8 ? "null" : Num(T.Clearance * 100.0)) + ",\"turn\":" + Num(T.Turn * 180.0 / 3.14159265358979323846)
		+ ",\"air_load\":" + Num(T.AirLoad) + ",\"early\":" + Num(T.Early * 100.0) + ",\"turned\":" + Num(T.Turned * 180.0 / 3.14159265358979323846) + ",\"wheels\":[";
	for (std::size_t w = 0; w < T.Hubs.size(); ++w)
	{
		const double* Hub = R.Data->xpos + 3 * T.Hubs[w];
		R.Reply += std::string(w ? "," : "") + "[" + Num(Hub[0]) + "," + Num(Hub[1]) + "," + Num(Hub[2]) + "]";
	}
	R.Reply += "]";
	for (int k = 0; k < 2; ++k)
	{
		const std::string Of = k ? "seat_" : "";
		R.Reply += ",\"" + Of + "effort\":" + Num(T.Work[k].Most) + ",\"" + Of + "motor\":\"" + Name(mjOBJ_ACTUATOR, T.Work[k].Motor) + "\",\"" + Of + "at_limit\":"
			+ Num(T.Steps > 0.0 ? T.Work[k].AtLimit / T.Steps : 0.0);
	}
	R.Reply += "}";
	return R.Reply.c_str();
}
OR_KEPT("{}")

/** Asks for the crossing of the step ahead. 1: begun; else 0, with why in Reply. */
ROBOT_API int robot_negotiate(void* H, char* Reply, int Size)
try
{
	FRobot&	   R = *static_cast<FRobot*>(H);
	FString	   Why;
	const bool bOk = R.Curb ? R.Curb->NegotiateStepAhead(Why) : R.Gen1 && R.Gen1->StartCrossing(Why);
	std::snprintf(Reply, Size, "%s", *Why);
	return bOk ? 1 : 0;
}
OR_KEPT(0)

/** A control that is pressed ("safety.estop"), as a script presses it. 0: there is none of that name, or it did nothing. */
ROBOT_API int robot_trigger(void* H, const char* Id)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	return R.Surface && R.Surface->TriggerControl(FName(Id), ERammsControlSource::Script) ? 1 : 0;
}
OR_KEPT(0)

/** A control of the robot's own surface, from a script (as a runner in the editor sets one). Release: let go of it. */
ROBOT_API int robot_control(void* H, const char* Id, double Value, int bRelease)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	if (!R.Surface)
	{
		return 0;
	}
	if (bRelease)
	{
		R.Surface->ReleaseControl(FName(Id), ERammsControlSource::Script);
		return 1;
	}
	return R.Surface->SetControl(FName(Id), static_cast<float>(Value), ERammsControlSource::Script) ? 1 : 0;
}
OR_KEPT(0)

/** A setting: "Component.Property" from text as Unreal exports it, a field of a struct of it as "Component.Property.Field", or a
 *  console variable by its name. */
ROBOT_API int robot_set(void* H, const char* Name, const char* Text)
try
{
	FRobot*			  R = static_cast<FRobot*>(H);
	const std::string N(Name);
	// (One of the curb library's by its name there too: Curb.X.)
	if (IConsoleVariable* V = IConsoleManager::Get().FindConsoleVariable(N.rfind("Curb.", 0) == 0 ? ("Ramms." + N).c_str() : Name))
	{
		return V->SetText(Text) ? 1 : 0;
	}
	const std::size_t Dot = N.find('.');
	if (!R || Dot == std::string::npos || !R->Named.count(N.substr(0, Dot)))
	{
		return 0;
	}
	// The path as fields within fields.
	FShimValue V;
	if (!FShimValue::FromExport(Text, V))
	{
		return 0;
	}
	std::string Path = N.substr(Dot + 1);
	while (true)
	{
		const std::size_t Last = Path.rfind('.');
		FShimValue		  Outer;
		Outer.Kind = FShimValue::EKind::Fields;
		Outer.Fields.emplace_back(Path.substr(Last == std::string::npos ? 0 : Last + 1), V);
		V = Outer;
		if (Last == std::string::npos)
		{
			break;
		}
		Path = Path.substr(0, Last);
	}
	FShimFieldVisitor Each(V);
	UObject* const Of = R->Named[N.substr(0, Dot)];
	Of->ShimVisit(Each);
	// (A name takes any text. A planner's has to be one there is: with another every crossing is refused.)
	const URammsCurbNegotiationController* const Curb = dynamic_cast<const URammsCurbNegotiationController*>(Of);
	if (Curb && Curb->Planner != NAME_None && !URammsCurbNegotiationController::GetPlannerNames().Contains(Curb->Planner))
	{
		return 0;
	}
	return Each.Problems.empty() && Each.Unknown().empty() ? 1 : 0;
}
OR_KEPT(0)

/** How long (s, by the simulation's clock) a plan takes that is asked for ahead of time: with Ramms.Curb.PlanInStep 0, the controller
 *  has it that much later, as in a game that goes on meanwhile. 0: as soon as it looks. */
ROBOT_API void robot_think(double Seconds)
try
{
	GShimTaskSeconds = std::max(0.0, Seconds);
}
OR_KEPT()

ROBOT_API void robot_log(int Level)
try
{
	GShimLog = Level;
}
OR_KEPT()

/** The ground as the robot's traces see it, off from what is there: the edge (through X, Y with the unit normal NX, NY toward the far
 *  side; Unreal's world, cm) seen this much nearer (Edge), the surfaces before and past it this much higher than they are. */
ROBOT_API void robot_seen(void* H, double X, double Y, double NX, double NY, double Edge, double Near, double Far)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	R.bOff = true;
	R.EdgeAt = FVector(X, Y, 0.0);
	R.EdgeNormal = FVector(NX, NY, 0.0);
	R.Shift = R.EdgeNormal * Edge;
	R.NearCm = Near;
	R.FarCm = Far;
}
OR_KEPT()

/** What the record had that was not taken. */
ROBOT_API const char* robot_notes(void* H)
try
{
	FRobot& R = *static_cast<FRobot*>(H);
	R.Reply = R.Notes;
	for (const auto& N : R.Named)
	{
		if (const UDataTable* T = dynamic_cast<const UDataTable*>(N.second)) // (its rows as they have been read by now)
		{
			R.Reply += T->Notes;
		}
	}
	return R.Reply.c_str();
}
OR_KEPT("{}")

/** The robot now, as JSON: its motors, its drive mode, and its curb crossing. */
ROBOT_API const char* robot_state(void* H, int bMotors)
try
{
	FRobot&		 R = *static_cast<FRobot*>(H);
	std::string& O = R.Reply;
	O = "{\"t\":" + Num(R.Engine.Snapshot.SimTime, "%.6f");
	if (R.Modes)
	{
		O += ",\"mode\":\"" + Escape(*R.Modes->GetActiveModeId().ToString()) + "\"";
	}
	if (R.Curb)
	{
		const char* Phase = "";
		for (const FShimEnumName& N : TShimEnumNames<ERammsCurbPhase>::Names)
		{
			Phase = N.Value == static_cast<int64>(R.Curb->GetPhase()) ? N.Name : Phase;
		}
		O += std::string(",\"phase\":\"") + Phase + "\"";
		O += ",\"status\":\"" + Escape(*R.Curb->GetStatusText()) + "\"";
		ERammsControlTextSeverity Severity = ERammsControlTextSeverity::Info;
		O += ",\"line\":\"" + Escape(*R.Curb->GetStatusLine(Severity)) + "\""; // as the rider has it (curb.status)
		O += R.Curb->CanSteer() ? ",\"can_steer\":true" : ",\"can_steer\":false";
		O += R.Curb->IsBackingOut() ? ",\"backing_out\":true" : ",\"backing_out\":false";
		O += R.Curb->DidBackOut() ? ",\"backed_out\":true" : ",\"backed_out\":false";
		O += ",\"margin\":" + Num(R.Curb->GetStabilityMargin());
		const FVector2D V = R.Curb->GetDriveSpeed();
		O += ",\"speed\":[" + Num(V.X) + "," + Num(V.Y) + "]";
	}
	else if (R.Gen1)
	{
		const char* Phase = "";
		for (const FShimEnumName& N : TShimEnumNames<ERammsRammpGen1CurbPhase>::Names)
		{
			Phase = N.Value == static_cast<int64>(R.Gen1->GetPhase()) ? N.Name : Phase;
		}
		ERammsControlTextSeverity Severity = ERammsControlTextSeverity::Info;
		O += std::string(",\"phase\":\"") + Phase + "\"";
		O += ",\"status\":\"" + Escape(*R.Gen1->GetStatusLine(Severity)) + "\"";
		O += ",\"line\":\"" + Escape(*R.Gen1->GetStatusLine(Severity)) + "\"";
		O += ",\"margin\":" + Num(R.Gen1->GetStats().MinStabilityMarginCm);
	}
	if (bMotors && R.Base)
	{
		std::string Q = "", W = "", C = "", S = "", N = "", P = "";
		for (const FName& Id : R.Base->GetMotorIds())
		{
			const char* Comma = Q.empty() ? "" : ",";
			float		X = 0.0f;
			N += std::string(Comma) + "\"" + *Id.ToString() + "\"";
			Q += Comma + Num(R.Base->GetMotorValue(Id), "%.7g");
			W += Comma + Num(R.Base->GetMotorVelocity(Id), "%.7g");
			C += Comma + (R.Base->GetMotorCommand(Id, X) ? Num(X, "%.7g") : std::string("null"));
			S += Comma + (R.Base->GetMotorVelocityCommand(Id, X) ? Num(X, "%.7g") : std::string("null"));
			FTransform T;
			P += Comma + (R.Base->GetMotorTransform(Id, T) ? Vec(T.GetLocation()) : std::string("null"));
		}
		O += ",\"ids\":[" + N + "],\"q\":[" + Q + "],\"v\":[" + W + "],\"c\":[" + C + "],\"w\":[" + S + "],\"p\":[" + P + "]";
	}
	O += "}";
	return O.c_str();
}
OR_KEPT("{}")

/** The last crossing: its figures, its plan and what was logged, as JSON. */
ROBOT_API const char* robot_crossing(void* H, int bLines)
try
{
	FRobot&		 R = *static_cast<FRobot*>(H);
	std::string& O = R.Reply;
	O = "{";
	if (R.Curb)
	{
		const FRammsCurbRunStats S = R.Curb->GetRunStats();
		FNumbers				 Each;
		FRammsCurbRunStats		 Copy = S;
		Copy.VisitProperties(Each);
		O += "\"stats\":{" + (Each.Out.empty() ? "" : Each.Out.substr(1)) + "}";
		if (bLines)
		{
			O += ",\"plan\":[";
			bool bFirst = true;
			for (const FString& L : R.Curb->GetPlanDescription())
			{
				O += std::string(bFirst ? "" : ",") + "\"" + Escape(*L) + "\"";
				bFirst = false;
			}
			O += "],\"log\":[";
			bFirst = true;
			for (const FString& L : R.Curb->GetStepLog())
			{
				O += std::string(bFirst ? "" : ",") + "\"" + Escape(*L) + "\"";
				bFirst = false;
			}
			O += "]";
		}
	}
	else if (R.Gen1)
	{
		FNumbers				 Each;
		FRammsRammpGen1CurbStats Stats = R.Gen1->GetStats();
		Stats.VisitProperties(Each);
		O += "\"stats\":{" + (Each.Out.empty() ? "" : Each.Out.substr(1)) + "}";
		if (bLines)
		{
			O += ",\"log\":[";
			bool bFirst = true;
			for (const FString& L : R.Gen1->GetPhaseLog())
			{
				O += std::string(bFirst ? "" : ",") + "\"" + Escape(*L) + "\"";
				bFirst = false;
			}
			O += "]"; // (it follows a sequence of its own, not a plan)
		}
	}
	O += "}";
	return O.c_str();
}
OR_KEPT("{}")

/** The robot's parts dropped. (What they allocated for themselves stays until the program ends.) */
ROBOT_API void robot_free(void* H)
try
{
	FRobot* R = static_cast<FRobot*>(H);
	std::erase_if(R->Pawn.Owned, [](UActorComponent* C) { return dynamic_cast<UMjNodeComponent*>(C) != nullptr; }); // (ById's, below)
	for (UActorComponent* C : R->Pawn.Owned)
	{
		C->EndPlay(EEndPlayReason::Quit);
	}
	for (auto& B : R->Pawn.ById)
	{
		delete B.second;
	}
	for (auto& N : R->Named)
	{
		if (UDataTable* T = dynamic_cast<UDataTable*>(N.second))
		{
			delete T;
		}
	}
	for (UActorComponent* C : R->Pawn.Owned)
	{
		delete C;
	}
	R->Pawn.Owned.clear();
	AAMjManager::Engine() = nullptr;
	GShimClock = nullptr;
	mjcb_contactfilter = nullptr;
	delete R;
}
OR_KEPT()
