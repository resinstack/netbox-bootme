"""The lookup endpoint.

bootme reads the status code: 200 gives an address, a profile or both, 404 means
"not mine, ask the next backend", and anything else means "do not answer this
host". So a problem must never be reported as 404.
"""

import logging

from django.core.exceptions import ImproperlyConfigured
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from netbox.api.authentication import TokenAuthentication
from netbox.plugins import get_plugin_config
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import lookup
from .serializers import LookupRequestSerializer, LookupResponseSerializer

logger = logging.getLogger("netbox.plugins.netbox_bootme")

VIEW_PERMISSIONS = ("dcim.view_device", "virtualization.view_virtualmachine")


def require_auth():
    # Only an explicit False opens the endpoint.
    return get_plugin_config("netbox_bootme", "require_auth") is not False


def tag_ttl():
    ttl = get_plugin_config("netbox_bootme", "tag_ttl")
    if type(ttl) is not int or ttl <= 0:
        raise ImproperlyConfigured("netbox_bootme: tag_ttl must be a positive number of seconds")
    return ttl


def view_permission(obj):
    return f"{obj._meta.app_label}.view_{obj._meta.model_name}"


class CanViewHosts(BasePermission):
    """The user may view devices and virtual machines.

    This checks no write ability, so a read-only token works despite the POST.
    """

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.has_perms(VIEW_PERMISSIONS))


class LookupView(APIView):
    """Give the address and boot profile for the owner of a MAC address."""

    def get_authenticators(self):
        return [TokenAuthentication()] if require_auth() else []

    def get_permissions(self):
        return [CanViewHosts()] if require_auth() else [AllowAny()]

    @extend_schema(
        request=LookupRequestSerializer,
        responses={
            200: LookupResponseSerializer,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
            409: OpenApiTypes.OBJECT,
        },
    )
    def post(self, request):
        serializer = LookupRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        mac = serializer.validated_data["mac"]

        found = lookup.owners(mac)
        # Constrained permissions: refuse, rather than hide the host and let
        # bootme fall through to another backend.
        if require_auth() and not all(
            request.user.has_perm(view_permission(obj), obj) for obj in found
        ):
            raise PermissionDenied("Not permitted to view the owner of this MAC.")

        addresses = sorted({a for obj in found if (a := lookup.address(obj, mac))})
        if len(addresses) > 1:
            return self.conflict(f"Several addresses for {mac}", found, addresses)

        # Tags do not matter to a host that is not netbooting, and must not
        # cost it its address. Management interfaces never netboot.
        names = []
        if serializer.validated_data.get("arch") != "":
            bootable = [obj for obj in found if not lookup.management_only(obj, mac)]
            if bootable:
                names = lookup.profiles(bootable, tag_ttl())
        if len(names) > 1 or names == [""]:
            return self.conflict(f"Conflicting or empty bootme tags for {mac}", found, names)

        reply = {}
        if names:
            reply["profile"] = names[0]
        if addresses:
            reply["lease"] = {"address": addresses[0]}
        if not reply:
            return Response(
                {"detail": "No address or profile for this MAC."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(LookupResponseSerializer(reply).data)

    def conflict(self, problem, found, values):
        detail = f"{problem} on {', '.join(str(obj) for obj in found)}: {values}"
        logger.warning(detail)
        return Response({"detail": detail}, status=status.HTTP_409_CONFLICT)
