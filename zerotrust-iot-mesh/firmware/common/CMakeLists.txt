# ESP-IDF component. Pulled in by each device project via EXTRA_COMPONENT_DIRS.
#
# hmac_auth.c is deliberately NOT built here: it is the hand-rolled SHA-256 used
# by the host simulators in ../sim. On target, zt_device.c uses mbedTLS, which
# ESP-IDF already ships. mqtt_client.c IS built -- it is plain BSD sockets, which
# lwIP provides, so the credential work from the ACL fix pass carries over
# unchanged.
idf_component_register(
    SRCS        "src/mqtt_client.c"
                "src/zt_device.c"
    INCLUDE_DIRS "include"
    REQUIRES     esp_wifi esp_event esp_netif nvs_flash mbedtls lwip esp_timer
                 esp_http_server json driver
)
