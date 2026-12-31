# A RAMMS robot's own components -- its base, drive modes, seat, curb controller, level assist -- as a library that runs them
# against a MuJoCo model, without Unreal: the plugins' source files as they are, on RammsCore's stand-in for Unreal's Core
# (Plugins/RammsCore/Tools/CurbBench/shim) and one for URLab (urlab/). README.md, beside this, has how.
cmake_minimum_required(VERSION 3.20)
project(RobotHost CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
# The MuJoCo of the Python that will load this: the two share one model, so they must share one library.
if(NOT MUJOCO_DIR)
  execute_process(COMMAND ${Python3_EXECUTABLE} -c "import mujoco, os; print(os.path.dirname(mujoco.__file__).replace(os.sep, '/'))"
    OUTPUT_VARIABLE MUJOCO_DIR OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
endif()

find_path(MUJOCO_INCLUDE mujoco/mujoco.h HINTS ${MUJOCO_DIR}/include ${MUJOCO_DIR}/include/mujoco NO_DEFAULT_PATH REQUIRED)

set(PLUGINS ${CMAKE_CURRENT_SOURCE_DIR}/../../Plugins)
set(CORE ${PLUGINS}/RammsCore/Source/RammsCore)
set(BENCH ${PLUGINS}/RammsCore/Tools/CurbBench)
set(CONTROL ${PLUGINS}/RammsControl/Source/RammsControl)
set(SUPPORT ${PLUGINS}/RammsMujocoSupport/Source/RammsMujocoSupport)
if(NOT EXISTS ${BENCH}/tools/reflect.py)
  message(FATAL_ERROR "${BENCH} is not there: this RammsCore is from before the robot host")
endif()

# What Unreal's header tool writes for each header with reflected types, as far as it is needed here.
execute_process(COMMAND ${Python3_EXECUTABLE} ${BENCH}/tools/reflect.py ${CMAKE_BINARY_DIR}/generated ${CORE}/Public ${CORE}/Private
  ${CONTROL}/Public ${SUPPORT}/Public COMMAND_ERROR_IS_FATAL ANY)
file(GLOB_RECURSE REFLECTED CONFIGURE_DEPENDS ${CORE}/Public/*.h ${CORE}/Private/*.h ${CONTROL}/Public/*.h ${SUPPORT}/Public/*.h)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${BENCH}/tools/reflect.py ${REFLECTED})

file(GLOB CURB CONFIGURE_DEPENDS ${CORE}/Private/Curb/*.cpp)
list(FILTER CURB EXCLUDE REGEX "PlanReplay|CurbScope|StabilityProbe|StabilityView") # drawing, and the editor's own tools: src/absent.cpp
# The self-levelling law and the curb planner and executor are a library of their own, rammp-mobility: RammsCore has a copy of
# its sources.
set(MOBILITY ${CORE}/Private/ThirdParty/rammp-mobility)
file(GLOB LEVEL CONFIGURE_DEPENDS ${CORE}/Private/Level/*.cpp)
file(GLOB_RECURSE LIBRARY CONFIGURE_DEPENDS ${MOBILITY}/src/*.cpp)
file(GLOB STOP CONFIGURE_DEPENDS ${CORE}/Private/Stop/*.cpp)
set(PARTS Ramms4BarKinematics Ramms5BarKinematics RammsMotionProfile Ramms5BarLinkageController RammsRobotBaseComponent RammsDriveModeSelector
  RammsDriveHandOver RammsHolonomicDriveController RammsDifferentialDriveController RammsDifferentialDriveLibrary RammsSeatMechanismController
  RammsLevelAssistComponent RammsActuationBackendRegistry RammsRobotControlSurfaceComponent RammsLowLevelDriveMode RammsCurbNegotiationController
  RammsCurbNegotiationDebug RammsRammpGen1CurbController RammsRammpGen1CurbDebug)
list(TRANSFORM PARTS PREPEND ${CORE}/Private/)
list(TRANSFORM PARTS APPEND .cpp)

add_library(robot_host SHARED src/robot.cpp src/absent.cpp ${PARTS} ${CURB} ${LEVEL} ${LIBRARY} ${STOP}
  ${SUPPORT}/Private/RammsMujocoActuationBackend.cpp ${SUPPORT}/Private/RammsMjGroundSupportLibrary.cpp
  ${CONTROL}/Private/RammsControlSink.cpp ${CONTROL}/Private/RammsControlSurfaceRegistry.cpp)
# standins/ first: two components that are not here, but that others ask after.
target_include_directories(robot_host PRIVATE standins ${BENCH}/shim urlab ${CMAKE_BINARY_DIR}/generated ${CORE}/Public ${CORE}/Private
  ${MOBILITY}/include ${MOBILITY}/espp
  ${CONTROL}/Public ${SUPPORT}/Private ${SUPPORT}/Public ${MUJOCO_INCLUDE})
target_compile_definitions(robot_host PRIVATE RAMMSCONTROL_API= RAMMSMUJOCOSUPPORT_API= $<$<CXX_COMPILER_ID:MSVC>:_USE_MATH_DEFINES>)
# An index past the end of a std::vector of the library's ends the program, rather than go on with whatever is there. (Visual Studio
# 17.14 has another name for it than those before, and refuses the old one.)
if(MSVC AND MSVC_VERSION LESS 1944)
  target_compile_definitions(robot_host PRIVATE _CONTAINER_DEBUG_LEVEL=1)
else()
  target_compile_definitions(robot_host PRIVATE _MSVC_STL_HARDENING=1 _GLIBCXX_ASSERTIONS _LIBCPP_HARDENING_MODE=_LIBCPP_HARDENING_MODE_FAST)
endif()
if(MSVC)
  target_compile_options(robot_host PRIVATE /Zc:preprocessor /bigobj /utf-8 /MP /W0)
  # Python's MuJoCo comes without a library to link with, so one is made for what is called.
  set(CALLED mj_contactForce mj_id2name mj_name2id mj_rayHfield mj_rayMesh mj_step mj_version mju_rayGeom)
  string(REPLACE ";" "\n" CALLED "LIBRARY mujoco.dll\nEXPORTS;${CALLED};mjcb_contactfilter DATA")
  file(WRITE ${CMAKE_BINARY_DIR}/mujoco.def "${CALLED}\n")
  execute_process(COMMAND ${CMAKE_AR} /nologo /machine:x64 /def:${CMAKE_BINARY_DIR}/mujoco.def /out:${CMAKE_BINARY_DIR}/mujoco.lib COMMAND_ERROR_IS_FATAL ANY OUTPUT_QUIET)
  target_link_libraries(robot_host PRIVATE ${CMAKE_BINARY_DIR}/mujoco.lib)
else()
  target_compile_options(robot_host PRIVATE -w -ffp-contract=off -fvisibility=hidden)
  file(GLOB MUJOCO_LIBRARY ${MUJOCO_DIR}/libmujoco.so* ${MUJOCO_DIR}/libmujoco*.dylib)
  target_link_libraries(robot_host PRIVATE ${MUJOCO_LIBRARY})
  set_target_properties(robot_host PROPERTIES BUILD_RPATH ${MUJOCO_DIR})
endif()
