"""Find which devices and virtual machines own a MAC, and their profiles."""

from dcim.models import Device
from virtualization.models import VirtualMachine

TAG_PREFIX = "bootme:"


def owners(mac):
    """Return every device and VM with an interface that has this MAC."""
    match = {"interfaces__mac_addresses__mac_address": mac}
    return [
        *Device.objects.filter(**match).distinct(),
        *VirtualMachine.objects.filter(**match).distinct(),
    ]


def profiles(objects):
    """Return the distinct profile names tagged on any of the objects."""
    return sorted(
        {
            tag.name.removeprefix(TAG_PREFIX)
            for obj in objects
            for tag in obj.tags.all()
            if tag.name.startswith(TAG_PREFIX)
        }
    )
