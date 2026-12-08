"""Find which devices and virtual machines own a MAC, and their profiles."""

import logging
from datetime import timedelta

from core.choices import ObjectChangeActionChoices
from core.models import ObjectChange
from dcim.models import Device
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from virtualization.models import VirtualMachine

TEMPORARY_PREFIX = "bootme:"
PERSISTENT_PREFIX = "bootme-persist:"

logger = logging.getLogger("netbox.plugins.netbox_bootme")


def owners(mac):
    """Return every device and VM with an interface that has this MAC."""
    match = {"interfaces__mac_addresses__mac_address": mac}
    return [
        *Device.objects.filter(**match).distinct(),
        *VirtualMachine.objects.filter(**match).distinct(),
    ]


def added_since(obj, tag_name, since):
    """Whether the change log shows tag_name being added to obj since then.

    Anything unclear counts as no: a tag must never come back to life.
    """
    changes = ObjectChange.objects.filter(
        changed_object_type=ContentType.objects.get_for_model(obj),
        changed_object_id=obj.pk,
        time__gte=since,
    )
    for change in changes:
        if tag_name not in (change.postchange_data or {}).get("tags", []):
            continue
        if change.action == ObjectChangeActionChoices.ACTION_CREATE:
            return True
        # Without the earlier tags there is no telling whether this one is new.
        before = (change.prechange_data or {}).get("tags")
        if before is not None and tag_name not in before:
            return True
    return False


def profiles(objects, ttl):
    """Return the distinct profile names in effect for the objects.

    Unexpired temporary tags override persistent ones. ttl is in seconds.
    """
    since = timezone.now() - timedelta(seconds=ttl)
    temporary, persistent = set(), set()
    for obj in objects:
        for tag in obj.tags.all():
            if tag.name.startswith(PERSISTENT_PREFIX):
                persistent.add(tag.name.removeprefix(PERSISTENT_PREFIX))
            elif tag.name.startswith(TEMPORARY_PREFIX):
                if added_since(obj, tag.name, since):
                    temporary.add(tag.name.removeprefix(TEMPORARY_PREFIX))
                else:
                    logger.info("Ignoring expired tag %s on %s", tag.name, obj)
    return sorted(temporary or persistent)
