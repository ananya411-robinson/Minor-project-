# Desktop simulator build (macOS / Linux host), NOT the ESP32 firmware.
#
# These three binaries are the original host-target simulators: they talk to
# Mosquitto over plain BSD sockets using the hand-rolled MQTT and SHA-256 in
# ../common/src, and they remain the reference implementation of the wire
# format. The real board firmware lives in ../device-*/ and is built with
# idf.py, not with this file.
#
#   mkdir -p build && cd build && cmake .. && make
cmake_minimum_required(VERSION 3.10)
project(zerotrust_firmware_sim C)

set(CMAKE_C_STANDARD 99)

include_directories(../common/include)


add_executable(device-a-temp    device-a.c ../common/src/hmac_auth.c ../common/src/mqtt_client.c)
add_executable(device-b-motion  device-b.c ../common/src/hmac_auth.c ../common/src/mqtt_client.c)
add_executable(device-c-actuator device-c.c ../common/src/hmac_auth.c ../common/src/mqtt_client.c)
