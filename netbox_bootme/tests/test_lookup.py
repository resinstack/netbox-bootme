from dcim.models import Device, Interface, MACAddress
from django.test import override_settings
from django.urls import reverse
from extras.models import Tag
from ipam.models import IPAddress
from users.models import ObjectPermission, Token
from utilities.testing import APITestCase, create_test_device
from virtualization.models import VirtualMachine, VMInterface

PERMISSIONS = ("dcim.view_device", "virtualization.view_virtualmachine")


def tag(obj, *names):
    for name in names:
        slug = name.replace(":", "-").rstrip("-")
        obj.tags.add(Tag.objects.get_or_create(name=name, slug=slug)[0])


def device(name, mac, *tags):
    obj = create_test_device(name)
    interface = Interface.objects.create(device=obj, name="eth0", type="1000base-t")
    MACAddress.objects.create(mac_address=mac, assigned_object=interface)
    tag(obj, *tags)
    return obj


def machine(name, mac, *tags):
    site = create_test_device(f"host-of-{name}").site
    obj = VirtualMachine.objects.create(name=name, site=site)
    interface = VMInterface.objects.create(virtual_machine=obj, name="eth0")
    MACAddress.objects.create(mac_address=mac, assigned_object=interface)
    tag(obj, *tags)
    return obj


class LookupTestMixin:
    def lookup(self, mac, header=None, **extra):
        return self.client.post(
            reverse("plugins-api:netbox_bootme-api:lookup"),
            {"mac": mac, **extra},
            format="json",
            **(self.header if header is None else header),
        )

    def assertProfile(self, response, name):
        self.assertEqual(response.status_code, 200, response.content)
        # Exactly this: bootme rejects unknown fields.
        self.assertEqual(response.json(), {"profile": name})


class MatchingTest(LookupTestMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.add_permissions(*PERMISSIONS)

    def test_device(self):
        device("d1", "52:54:00:00:00:01", "bootme-persist:alpine", "unrelated")
        self.assertProfile(self.lookup("52:54:00:00:00:01"), "alpine")

    def test_virtual_machine(self):
        machine("vm1", "52:54:00:00:00:02", "bootme-persist:debian")
        self.assertProfile(self.lookup("52:54:00:00:00:02"), "debian")

    def test_mac_formats_and_extra_fields(self):
        device("d1", "52:54:00:AB:CD:EF", "bootme-persist:alpine")
        for mac in ("52:54:00:ab:cd:ef", "52-54-00-AB-CD-EF", "525400abcdef"):
            self.assertProfile(self.lookup(mac, arch="efi-x86_64", ipxe=True), "alpine")

    def test_any_interface_and_any_mac(self):
        obj = device("d1", "52:54:00:00:00:01", "bootme-persist:alpine")
        second = Interface.objects.create(device=obj, name="eth1", type="1000base-t")
        for mac in ("52:54:00:00:01:01", "52:54:00:00:01:02"):
            MACAddress.objects.create(mac_address=mac, assigned_object=second)
            self.assertProfile(self.lookup(mac), "alpine")

    def test_no_match(self):
        device("untagged", "52:54:00:00:00:01", "unrelated")
        MACAddress.objects.create(mac_address="52:54:00:00:00:02")  # unassigned
        for mac in ("52:54:00:00:00:01", "52:54:00:00:00:02", "52:54:00:00:00:03"):
            self.assertEqual(self.lookup(mac).status_code, 404, mac)

    def test_two_profiles_on_one_object(self):
        device("d1", "52:54:00:00:00:01", "bootme-persist:alpine", "bootme-persist:debian")
        self.assertEqual(self.lookup("52:54:00:00:00:01").status_code, 409)

    def test_device_and_vm_disagree(self):
        device("d1", "52:54:00:00:00:01", "bootme-persist:alpine")
        machine("vm1", "52:54:00:00:00:01", "bootme-persist:debian")
        self.assertEqual(self.lookup("52:54:00:00:00:01").status_code, 409)

    def test_duplicates_that_agree(self):
        device("d1", "52:54:00:00:00:01", "bootme-persist:alpine")
        machine("vm1", "52:54:00:00:00:01", "bootme-persist:alpine")
        device("d2", "52:54:00:00:00:01")
        self.assertProfile(self.lookup("52:54:00:00:00:01"), "alpine")

    def test_empty_profile_name(self):
        device("d1", "52:54:00:00:00:01", "bootme-persist:")
        self.assertEqual(self.lookup("52:54:00:00:00:01").status_code, 409)

    def test_bad_request(self):
        for mac in ("nonsense", ""):
            self.assertEqual(self.lookup(mac).status_code, 400, mac)


class LeaseTest(LookupTestMixin, APITestCase):
    NIC, SECOND, BMC = "52:54:00:00:00:01", "52:54:00:00:00:02", "52:54:00:00:00:03"

    def setUp(self):
        super().setUp()
        self.add_permissions(*PERMISSIONS)
        self.device = device("d1", self.NIC)
        self.interface("eth1", self.SECOND)
        self.interface("ipmi", self.BMC, mgmt_only=True)
        self.set_ips(primary_ip4="10.0.0.10/16", oob_ip="10.0.9.10/16")

    def interface(self, name, mac, **fields):
        interface = Interface.objects.create(device=self.device, name=name, type="1000base-t", **fields)
        MACAddress.objects.create(mac_address=mac, assigned_object=interface)

    def set_ips(self, obj=None, **fields):
        obj = obj or self.device
        for field, ip in fields.items():
            setattr(obj, field, ip and IPAddress.objects.create(address=ip))
        obj.save()

    def assertReply(self, mac, address=None, profile=None, **request):
        response = self.lookup(mac, **request)
        want = {}
        if profile:
            want["profile"] = profile
        if address:
            want["lease"] = {"address": address}
        self.assertEqual(response.status_code, 200 if want else 404, response.content)
        if want:
            self.assertEqual(response.json(), want)

    def test_management_gets_oob_and_others_get_primary(self):
        self.assertReply(self.NIC, "10.0.0.10/16")
        self.assertReply(self.SECOND, "10.0.0.10/16")
        self.assertReply(self.BMC, "10.0.9.10/16")

    def test_neither_stands_in_for_the_other(self):
        self.set_ips(oob_ip=None)
        self.assertReply(self.BMC)
        self.assertReply(self.NIC, "10.0.0.10/16")
        self.set_ips(primary_ip4=None, oob_ip="10.0.9.11/16")
        self.assertReply(self.NIC)
        self.assertReply(self.BMC, "10.0.9.11/16")

    def test_ipv6_oob_is_not_leased(self):
        self.set_ips(oob_ip="fd00::10/64")
        self.assertReply(self.BMC)

    def test_mac_also_on_a_normal_interface_is_not_solely_management(self):
        self.interface("shared", self.BMC)
        self.assertReply(self.BMC, "10.0.0.10/16")

    def test_virtual_machine(self):
        vm = machine("vm1", "52:54:00:00:00:04")
        self.set_ips(vm, primary_ip4="10.0.0.20/16")
        self.assertReply("52:54:00:00:00:04", "10.0.0.20/16")

    def test_profile_with_address(self):
        tag(self.device, "bootme-persist:alpine")
        self.assertReply(self.NIC, "10.0.0.10/16", "alpine", arch="efi-x86_64")
        # The BMC never netboots, and a running system is not asking to.
        self.assertReply(self.BMC, "10.0.9.10/16", arch="")
        self.assertReply(self.BMC, "10.0.9.10/16", arch="efi-x86_64")
        self.assertReply(self.NIC, "10.0.0.10/16", arch="")

    def test_bad_tags_do_not_cost_the_address(self):
        tag(self.device, "bootme-persist:alpine", "bootme-persist:debian")
        self.assertEqual(self.lookup(self.NIC, arch="bios").status_code, 409)
        self.assertReply(self.NIC, "10.0.0.10/16", arch="")
        self.assertReply(self.BMC, "10.0.9.10/16", arch="")

    def test_two_owners_with_different_addresses(self):
        vm = machine("vm1", self.NIC)
        self.set_ips(vm, primary_ip4="10.0.0.20/16")
        for arch in ("", "bios"):
            self.assertEqual(self.lookup(self.NIC, arch=arch).status_code, 409, arch)


class AuthTest(LookupTestMixin, APITestCase):
    MAC = "52:54:00:00:00:01"

    def setUp(self):
        super().setUp()
        self.device = device("d1", self.MAC, "bootme-persist:alpine")

    def refused(self, response):
        self.assertIn(response.status_code, (401, 403), response.content)

    def test_no_token(self):
        self.refused(self.lookup(self.MAC, header={}))

    def test_bad_token(self):
        self.refused(self.lookup(self.MAC, header={"HTTP_AUTHORIZATION": "Token nope"}))

    def test_without_permission(self):
        self.refused(self.lookup(self.MAC))
        self.add_permissions("dcim.view_device")  # one of the two is not enough
        self.refused(self.lookup(self.MAC))

    def test_read_only_token(self):
        self.add_permissions(*PERMISSIONS)
        Token.objects.filter(user=self.user).update(write_enabled=False)
        self.assertProfile(self.lookup(self.MAC), "alpine")

    def test_constrained_permission_is_not_a_miss(self):
        self.add_permissions("virtualization.view_virtualmachine")
        permission = ObjectPermission.objects.create(
            name="other devices", actions=["view"], constraints={"name": "other"}
        )
        permission.users.add(self.user)
        permission.object_types.add(ObjectPermission.object_types.field.related_model.objects.get_for_model(Device))
        self.refused(self.lookup(self.MAC))

    @override_settings(PLUGINS_CONFIG={"netbox_bootme": {"require_auth": False, "tag_ttl": 7200}})
    def test_anonymous(self):
        self.assertProfile(self.lookup(self.MAC, header={}), "alpine")
        self.assertEqual(self.lookup("52:54:00:00:00:09", header={}).status_code, 404)
        # Anything sent as a credential is ignored.
        self.assertProfile(self.lookup(self.MAC, header={"HTTP_AUTHORIZATION": "Token nope"}), "alpine")

    @override_settings(PLUGINS_CONFIG={"netbox_bootme": {"require_auth": "false", "tag_ttl": 7200}})
    def test_only_boolean_false_opens_the_endpoint(self):
        self.refused(self.lookup(self.MAC, header={}))
