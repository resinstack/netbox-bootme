"""The lookup endpoint.

bootme reads the status code: 200 names a profile, 404 means "not mine, ask the
next backend", and anything else means "do not boot this host". So a problem
must never be reported as 404.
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
    """Name the boot profile for the device or VM that owns a MAC address."""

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

        names = lookup.profiles(found, tag_ttl())
        if not names:
            return Response(
                {"detail": "No profile for this MAC."}, status=status.HTTP_404_NOT_FOUND
            )
        if len(names) > 1 or not names[0]:
            detail = (
                f"Conflicting or empty bootme tags for {mac} on "
                f"{', '.join(str(obj) for obj in found)}: {names}"
            )
            logger.warning(detail)
            return Response({"detail": detail}, status=status.HTTP_409_CONFLICT)
        return Response(LookupResponseSerializer({"profile": names[0]}).data)
