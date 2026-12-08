from netaddr import EUI, AddrFormatError, mac_unix_expanded
from rest_framework import serializers


class LookupRequestSerializer(serializers.Serializer):
    """The part of bootme's request that is used. Other fields are ignored."""

    mac = serializers.CharField(max_length=32)
    # Sent empty when the host is only asking for its address.
    arch = serializers.CharField(required=False, allow_blank=True, max_length=32)

    def validate_mac(self, value):
        try:
            return str(EUI(value, version=48, dialect=mac_unix_expanded))
        except (AddrFormatError, TypeError, ValueError):
            raise serializers.ValidationError("Not a MAC address.")


# bootme rejects replies with fields it does not know, so add none lightly.
class LeaseSerializer(serializers.Serializer):
    address = serializers.CharField()


class LookupResponseSerializer(serializers.Serializer):
    """Either field may be absent, but not both."""

    profile = serializers.CharField(required=False)
    lease = LeaseSerializer(required=False)
