# netbox-bootme

A NetBox plugin that tells [bootme](https://github.com/the-maldridge/bootme)
which boot profile a host uses. NetBox only names the profile; what it boots is
defined in bootme's configuration.

Requires NetBox 4.7 or later.

## Tagging hosts

Tag a device or virtual machine `bootme:<profile>`, for example
`bootme:alpine`. NetBox slugs cannot contain a colon, so give the tag a slug
such as `bootme-alpine`; only the name matters.

bootme's request is matched against every MAC address on every interface of
devices and virtual machines.

A host keeps netbooting its profile for as long as it is tagged. If the profile
is an installer, remove the tag once the host is installed.

## Installing

In NetBox's virtual environment:

```sh
pip install /path/to/netbox-bootme
```

Add it to `local_requirements.txt` so upgrades keep it, enable it in
`configuration.py`, and restart NetBox. It adds no database tables.

```python
PLUGINS = ["netbox_bootme"]
PLUGINS_CONFIG = {
    "netbox_bootme": {
        "require_auth": True,  # the default
    },
}
```

## Configuring bootme

```yaml
profiles:
  alpine:
    kernel: alpine/vmlinuz
    initrd: [alpine/initramfs]

backends:
  - type: http
    url: https://netbox.example.com/api/plugins/bootme/lookup/
    headers:
      Authorization: "${NETBOX_AUTH}"
```

Keep the trailing slash on the URL.

## Authentication

With `require_auth` on, requests need an API token belonging to a user with
permission to view both devices and virtual machines. The token can be
read-only. Set the variable to the whole header value, `Bearer nbt_<key>.<token>`
for a v2 token or `Token <token>` for a v1 token.

With `require_auth: False`, anyone who can reach NetBox can ask which profile a
MAC address uses. Only this endpoint is opened; leave out `headers` in bootme.

## The endpoint

`POST /api/plugins/bootme/lookup/` with `{"mac": "52:54:00:12:34:56"}`. Other
fields bootme sends are ignored.

| Status | Meaning | bootme then |
|---|---|---|
| 200 `{"profile": "alpine"}` | one profile found | boots it |
| 404 | unknown MAC, or no `bootme:` tag | asks its next backend |
| 409 | more than one profile, or an empty one | does not reply to the host |
| 403 | bad token or missing permission | does not reply to the host |
| 400 | not a MAC address | does not reply to the host |

If several objects share a MAC, their tags are combined: it is a conflict only
if they name different profiles.

A wrong URL, or NetBox without the plugin enabled, also answers 404. Be careful
about putting a destructive `default` profile after this backend.

## Testing

`testing/test.sh` runs the tests inside a real NetBox using Docker Compose.
