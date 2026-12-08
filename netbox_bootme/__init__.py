"""NetBox plugin answering bootme's HTTP backend."""

from netbox.plugins import PluginConfig

from .version import __version__


class BootmeConfig(PluginConfig):
    name = "netbox_bootme"
    verbose_name = "bootme"
    description = "Give bootme the address and boot profile of devices and virtual machines"
    version = __version__
    base_url = "bootme"
    min_version = "4.7.0"
    default_settings = {
        # False lets anyone who can reach NetBox call the lookup endpoint.
        "require_auth": True,
        # Seconds a bootme: tag stays in effect after being added.
        "tag_ttl": 7200,
    }


config = BootmeConfig
