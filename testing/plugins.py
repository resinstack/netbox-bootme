from os import environ

PLUGINS = ["netbox_bootme"]
PLUGINS_CONFIG = {
    "netbox_bootme": {
        "require_auth": environ.get("BOOTME_REQUIRE_AUTH", "true") != "false",
    },
}
