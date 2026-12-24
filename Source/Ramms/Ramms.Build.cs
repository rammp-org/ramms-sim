// Copyright Epic Games, Inc. All Rights Reserved.

using UnrealBuildTool;

public class Ramms : ModuleRules
{
	public Ramms(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[] {
			"Core",
			"CoreUObject",
			"Engine",
			"InputCore",
			"EnhancedInput",
			"PhysicsCore",
			"UMG",
			"Slate",
			"Json"
		});

		PublicIncludePaths.AddRange(new string[] {
			"Ramms"
		});

		PrivateDependencyModuleNames.AddRange(new string[] { "RammsUI" });

		// RTPS: the simulator starts the RammsRtps participant and gives the possessed robot (RammsCore's robot base
		// and IMU) its base topics (RammsRobotRtps.h).
		PrivateDependencyModuleNames.AddRange(new string[] { "RammsCore", "RammsRtps", "DeveloperSettings" });

		// The motor boards drive mode (RammsMotorBoards.h) puts rammp-drive's PACE RACER board emulator, header-only,
		// behind each drive axis: the ThirdParty/rammp-drive submodule. Without it the drive mode builds without boards.
		string PaceRacerSim = System.IO.Path.Combine(
			ModuleDirectory, "..", "..", "ThirdParty", "rammp-drive", "components", "pace_racer_sim", "include");
		string BoardEmulator = System.IO.Path.Combine(PaceRacerSim, "pace_racer_sim", "board_emulator.hpp");
		ExternalDependencies.Add(BoardEmulator); // fetched or bumped after a build: these rules are read again
		if (System.IO.File.Exists(BoardEmulator))
		{
			PrivateIncludePaths.Add(PaceRacerSim);
			PrivateDefinitions.Add("RAMMS_WITH_PACE_RACER_SIM=1");
		}
		else
		{
			PrivateDefinitions.Add("RAMMS_WITH_PACE_RACER_SIM=0");
			System.Console.WriteLine("Ramms: no ThirdParty/rammp-drive (git submodule update --init ThirdParty/rammp-drive); " +
				"the motor boards drive mode is built without its boards.");
		}

		// The curb showcase (Showcase/): its game mode is ARammsRobotGameMode's, started at a station, and its controls
		// are RammsControl's types.
		PrivateDependencyModuleNames.AddRange(new string[] { "RammsMujocoSupport", "RammsControl" });

		// Editor builds only: the robot pawn's tests build scratch Blueprints (FKismetEditorUtilities).
		if (Target.bBuildEditor)
		{
			PrivateDependencyModuleNames.Add("UnrealEd");
		}

		// Pixel Streaming: RAMMS swaps the default streamer's video producer to
		// the viewport MediaCapture path (see doc/PIXEL_STREAMING.md, "Background:
		// why the video went black").
		// The stock backbuffer producer pushes EVERY Slate window's backbuffer,
		// so any persistent toast (e.g. an AssetGuideline notification) makes
		// the capture pipeline rebuild per frame and the stream stays black.
		// PixelStreaming2 only ships on these platforms.
		if (Target.Platform == UnrealTargetPlatform.Win64
			|| Target.Platform == UnrealTargetPlatform.Linux
			|| Target.Platform == UnrealTargetPlatform.Mac)
		{
			PrivateDependencyModuleNames.AddRange(new string[] {
				"PixelStreaming2",
				"PixelStreaming2Core",
				"MediaIOCore"
			});
			// FVideoProducerMediaCapture lives in the plugin's Internal API surface.
			PrivateIncludePaths.Add(System.IO.Path.Combine(
				EngineDirectory, "Plugins", "Media", "PixelStreaming2", "Source", "PixelStreaming2", "Internal"));
			PrivateDefinitions.Add("RAMMS_WITH_PIXEL_STREAMING=1");
		}
		else
		{
			PrivateDefinitions.Add("RAMMS_WITH_PIXEL_STREAMING=0");
		}

		// GameInput reads HID gamepads that are not XInput pads (Config/DefaultInput.ini); the
		// plugin is enabled for Win64 only (Ramms.uproject). The module sets its focus policy.
		if (Target.Platform == UnrealTargetPlatform.Win64)
		{
			PrivateDependencyModuleNames.Add("GameInputBase");
			PrivateDefinitions.Add("RAMMS_WITH_GAMEINPUT=1");
		}
		else
		{
			PrivateDefinitions.Add("RAMMS_WITH_GAMEINPUT=0");
		}

		// Uncomment if you are using Slate UI
		// PrivateDependencyModuleNames.AddRange(new string[] { "Slate", "SlateCore" });

		// Uncomment if you are using online features
		// PrivateDependencyModuleNames.Add("OnlineSubsystem");

		// To include OnlineSubsystemSteam, add it to the plugins section in your uproject file with the Enabled attribute set to true
	}
}
