"""NetBox plugin answering bootme's HTTP backend."""

from netbox.plugins import PluginConfig

from .version import __version__


class BootmeConfig(PluginConfig):
    name = "netbox_bootme"
    verbose_name = "bootme"
    description = "Tell bootme which boot profile a device or virtual machine uses"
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
