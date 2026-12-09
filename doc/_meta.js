// Sidebar order and titles for these pages on the RAMMP docs site, which
// composes this folder at /ramms/ (rammp-org/rammp-org.github.io, sources.yml).
// GitHub ignores this file. A page missing from the list still appears on the
// site, after the listed ones, under its own heading.
export default {
  index: 'Overview',
  setup: 'Setup by platform',
  getting_started: 'Getting started',
  features: 'Features',
  remote_and_scripting: 'Scripting and remote control',
  world_generation: 'World generation',
  PIXEL_STREAMING: 'Pixel Streaming',
  '-- design': { type: 'separator', title: 'Design notes and plans' },
  base_component_controls: 'Base component and controls',
  robot_pawn: 'Robot pawns',
  chaos_physics_backend_plan: 'Chaos physics backend',
  mujoco_sim_roadmap: 'MuJoCo roadmap',
  ui_input_refactor_plan: 'UI and input refactor',
  camera_segmentation_plan: 'Camera segmentation',
  PARALLEL_SIM_PLAN: 'Parallel simulation',
  PIXEL_STREAMING_PLAN: 'Pixel Streaming plan',
  worldgen_mujoco_export: 'World generation MuJoCo export',
  controllers_extraction: 'Controllers extraction',
  holonomic_drive_and_position_pad: 'Holonomic drive and position pad',
  dojo_asset_pipeline: 'Articulated asset pipeline'
}
