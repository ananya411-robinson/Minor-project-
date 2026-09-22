# ESP-IDF project root for device-c-actuator.
cmake_minimum_required(VERSION 3.16)

# Makes firmware/common/ available as a component to this project.
set(EXTRA_COMPONENT_DIRS "${CMAKE_CURRENT_LIST_DIR}/../common")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(device-c-actuator)
