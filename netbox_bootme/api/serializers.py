from netaddr import EUI, AddrFormatError, mac_unix_expanded
from rest_framework import serializers


class LookupRequestSerializer(serializers.Serializer):
    """The part of bootme's request that is used. Other fields are ignored."""

    mac = serializers.CharField(max_length=32)

    def validate_mac(self, value):
        try:
            return str(EUI(value, version=48, dialect=mac_unix_expanded))
        except (AddrFormatError, TypeError, ValueError):
            raise serializers.ValidationError("Not a MAC address.")


class LookupResponseSerializer(serializers.Serializer):
    # bootme rejects replies with fields it does not know, so add none lightly.
    profile = serializers.CharField()
