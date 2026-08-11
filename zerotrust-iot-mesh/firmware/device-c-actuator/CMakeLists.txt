add_executable(device-c-actuator
    main/main.c
    ../common/src/hmac_auth.c
    ../common/src/mqtt_client.c
)
