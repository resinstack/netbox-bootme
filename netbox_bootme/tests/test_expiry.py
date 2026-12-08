"""Temporary tags, driven through real UI and API requests so that NetBox
writes the change log entries itself."""

import uuid
from datetime import timedelta

from core.models import ObjectChange
from dcim.models import Device
from django.contrib.contenttypes.models import ContentType
from django.db.models import F
from django.test import override_settings
from django.urls import reverse
from extras.models import Tag
from netbox.context_managers import event_tracking
from utilities.request import NetBoxFakeRequest
from utilities.testing import APITestCase

from .test_lookup import LookupTestMixin, device, machine

MAC = "52:54:00:00:00:01"
TEMP = "bootme:installer"


class ExpiryTest(LookupTestMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.add_permissions(
            "dcim.view_device",
            "dcim.add_device",
            "dcim.change_device",
            "dcim.view_devicetype",
            "dcim.view_devicerole",
            "dcim.view_site",
            "virtualization.view_virtualmachine",
            "virtualization.change_virtualmachine",
            "extras.view_tag",
        )
        self.device = device("d1", MAC)
        for name in (TEMP, "bootme:other", "bootme-persist:local", "unrelated"):
            Tag.objects.create(name=name, slug=name.replace(":", "-"))
        self.client.force_login(self.user)  # for the UI views

    # Ways of changing a device

    def url(self, obj=None):
        obj = obj or self.device
        return reverse(f"{obj._meta.app_label}-api:{obj._meta.model_name}-detail", args=[obj.pk])

    def patch(self, obj=None, **data):
        response = self.client.patch(self.url(obj), data, format="json", **self.header)
        self.assertEqual(response.status_code, 200, response.content)

    def set_tags(self, *names, obj=None):
        self.patch(obj, tags=[{"name": name} for name in names])

    def form(self, url, data):
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, response.content[:3000])

    def ui_edit(self, tags, **changes):
        d = self.device
        self.form(
            reverse("dcim:device_edit", args=[d.pk]),
            {
                "name": d.name,
                "device_type": d.device_type_id,
                "role": d.role_id,
                "site": d.site_id,
                "status": d.status,
                "tags": [Tag.objects.get(name=name).pk for name in tags],
                **changes,
            },
        )

    def age(self, hours=3):
        """Make every change so far look older."""
        ObjectChange.objects.update(time=F("time") - timedelta(hours=hours))

    def assertExpired(self):
        self.assertEqual(self.lookup(MAC).status_code, 404)

    def assertArmed(self, name="installer"):
        self.assertProfile(self.lookup(MAC), name)

    # Adding a tag arms it, however it is done

    def test_api_patch(self):
        self.set_tags(TEMP)
        self.assertArmed()
        self.age()
        self.assertExpired()

    def test_api_create(self):
        d = self.device
        response = self.client.post(
            reverse("dcim-api:device-list"),
            {
                "name": "new",
                "device_type": d.device_type_id,
                "role": d.role_id,
                "site": d.site_id,
                "tags": [{"name": TEMP}],
            },
            format="json",
            **self.header,
        )
        self.assertEqual(response.status_code, 201, response.content)
        # Move the interface, and so the MAC, to the new device.
        d.interfaces.update(device_id=response.json()["id"])
        self.assertArmed()
        self.age()
        self.assertExpired()

    def test_api_bulk_patch(self):
        response = self.client.patch(
            reverse("dcim-api:device-list"),
            [{"id": self.device.pk, "tags": [{"name": TEMP}]}],
            format="json",
            **self.header,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertArmed()

    def test_ui_edit(self):
        self.ui_edit([TEMP])
        self.assertArmed()
        self.age()
        self.assertExpired()

    def test_ui_bulk_edit(self):
        self.form(
            reverse("dcim:device_bulk_edit"),
            {"pk": [self.device.pk], "add_tags": [Tag.objects.get(name=TEMP).pk], "_apply": ""},
        )
        self.assertArmed()
        self.age()
        self.assertExpired()

    def test_ui_bulk_import_update(self):
        self.form(
            reverse("dcim:device_bulk_import"),
            {"data": f"id,tags\n{self.device.pk},{TEMP.replace(':', '-')}", "format": "csv", "csv_delimiter": "auto"},
        )
        self.assertArmed()
        self.age()
        self.assertExpired()

    def test_virtual_machine(self):
        vm = machine("vm1", "52:54:00:00:00:02")
        self.set_tags(TEMP, obj=vm)
        self.assertProfile(self.lookup("52:54:00:00:00:02"), "installer")
        self.age()
        self.assertEqual(self.lookup("52:54:00:00:00:02").status_code, 404)

    # Nothing else re-arms an expired tag

    def test_later_edits_do_not_rearm(self):
        self.set_tags(TEMP)
        self.age()
        edits = {
            "API field change": lambda: self.patch(serial="1"),
            "API same tags": lambda: self.set_tags(TEMP),
            "API another tag": lambda: self.set_tags(TEMP, "unrelated"),
            "API other tag removed": lambda: self.set_tags(TEMP),
            "UI edit": lambda: self.ui_edit([TEMP], serial="2"),
            "UI bulk edit": lambda: self.form(
                reverse("dcim:device_bulk_edit"),
                {"pk": [self.device.pk], "serial": "3", "_apply": ""},
            ),
            "UI bulk add of the same tag": lambda: self.form(
                reverse("dcim:device_bulk_edit"),
                {"pk": [self.device.pk], "add_tags": [Tag.objects.get(name=TEMP).pk], "_apply": ""},
            ),
        }
        for what, edit in edits.items():
            with self.subTest(what):
                edit()
                self.assertExpired()
        self.assertGreater(ObjectChange.objects.count(), 1)

    def test_removing_and_adding_again_rearms(self):
        self.set_tags(TEMP)
        self.age()
        self.set_tags()
        self.set_tags(TEMP)
        self.assertArmed()

    # Anything the change log cannot vouch for is expired

    def test_never_logged(self):
        self.device.tags.add(Tag.objects.get(name=TEMP))
        self.assertExpired()

    def test_script_without_snapshot(self):
        obj = Device.objects.get(pk=self.device.pk)
        with event_tracking(NetBoxFakeRequest({"user": self.user, "id": uuid.uuid4()})):
            obj.tags.add(Tag.objects.get(name=TEMP))
        changes = ObjectChange.objects.filter(
            changed_object_type=ContentType.objects.get_for_model(Device), changed_object_id=obj.pk
        )
        self.assertTrue(changes.exists())
        self.assertExpired()

    def test_script_with_snapshot(self):
        obj = Device.objects.get(pk=self.device.pk)
        with event_tracking(NetBoxFakeRequest({"user": self.user, "id": uuid.uuid4()})):
            obj.snapshot()
            obj.tags.add(Tag.objects.get(name=TEMP))
        self.assertArmed()

    # Persistent tags

    def test_persistent_never_expires(self):
        self.device.tags.add(Tag.objects.get(name="bootme-persist:local"))
        self.age(hours=24 * 365)
        self.assertArmed("local")

    def test_temporary_overrides_persistent_until_it_expires(self):
        self.set_tags("bootme-persist:local")
        self.set_tags("bootme-persist:local", TEMP)
        self.assertArmed()
        self.age()
        self.assertArmed("local")

    def test_two_live_temporary_tags_conflict(self):
        self.set_tags(TEMP, "bootme:other", "bootme-persist:local")
        self.assertEqual(self.lookup(MAC).status_code, 409)
        self.age()
        self.assertArmed("local")

    def test_expired_tag_does_not_conflict(self):
        self.set_tags(TEMP)
        self.age()
        self.set_tags(TEMP, "bootme:other")
        self.assertArmed("other")

    # Configuration

    def test_ttl_is_configurable(self):
        self.set_tags(TEMP)
        self.age(hours=3)
        with override_settings(PLUGINS_CONFIG={"netbox_bootme": {"require_auth": True, "tag_ttl": 4 * 3600}}):
            self.assertArmed()

    def test_bad_ttl_is_an_error_not_a_miss(self):
        self.set_tags(TEMP)
        for ttl in (None, 0, -1, "7200", True):
            with override_settings(PLUGINS_CONFIG={"netbox_bootme": {"require_auth": True, "tag_ttl": ttl}}):
                with self.subTest(ttl=ttl):
                    self.client.raise_request_exception = False
                    self.assertEqual(self.lookup(MAC).status_code, 500)
