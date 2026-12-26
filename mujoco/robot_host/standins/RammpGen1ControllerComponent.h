// RAMMP Gen1's lifts' own controller: not here yet, so no robot has one.
#pragma once
#include "Components/ActorComponent.h"
class URammpGen1ControllerComponent : public UActorComponent
{
public:
	void SyncTargetsToCommands() {}
};
