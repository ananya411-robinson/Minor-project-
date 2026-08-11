cmake_minimum_required(VERSION 3.10)
project(zerotrust_firmware C)

set(CMAKE_C_STANDARD 99)

# Include directories
include_directories(common/include)

# Subdirectories for each device
add_subdirectory(device-a-temp)
add_subdirectory(device-b-motion)
add_subdirectory(device-c-actuator)
