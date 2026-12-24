// Sidebar order and titles for these pages on the RAMMP docs site, which
// composes this folder at /ramms/ (rammp-org/rammp-org.github.io, sources.yml).
// GitHub ignores this file. A page missing from the list still appears on the
// site, after the listed ones, under its own heading.
export default {
  index: 'Overview',
  setup: 'Setup by platform',
  getting_started: 'Getting started',
  features: 'Features',
  controls: 'Controls and input',
  curb_showcase: 'Curb showcase',
  robot_pawn: 'Robot pawns and game modes',
  remote_and_scripting: 'Scripting and remote control',
  world_generation: 'World generation',
  PIXEL_STREAMING: 'Pixel Streaming',
  parallel_headless: 'Several headless instances',
  '-- plans': { type: 'separator', title: 'Plans and open work' },
  open_work: 'Open work',
  mujoco_sim_roadmap: 'MuJoCo simulation',
  PARALLEL_SIM_PLAN: 'Parallel simulation',
  batched_training_plan: 'Batched training',
  robot_control_plan: 'Robot control over RTPS',
  '-- design': { type: 'separator', title: 'Design records' },
  base_component_controls: 'Robot base component',
  ui_input_refactor_plan: 'UI panels and input',
  holonomic_drive_and_position_pad: 'Holonomic drive and position pad',
  chaos_physics_backend_plan: 'Chaos physics backend',
  camera_segmentation_plan: 'Camera segmentation',
  worldgen_mujoco_export: 'World generation MuJoCo export',
  dojo_asset_pipeline: 'Dojo articulated furniture'
}
