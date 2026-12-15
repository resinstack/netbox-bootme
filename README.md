# netbox-bootme

A NetBox plugin that tells [bootme](https://github.com/the-maldridge/bootme)
a host's address and which boot profile it uses. NetBox only names the profile;
what it boots is defined in bootme's configuration.

Requires NetBox 4.7 or later.

## Addresses

bootme uses these when it is the DHCP server, and ignores them in proxy mode.

| The MAC is on | Address given |
|---|---|
| only interfaces marked **management only** | the device's out-of-band IP |
| any other interface | the device's primary IPv4 |
| a virtual machine interface | the VM's primary IPv4 |

If the address that applies is not set, or the out-of-band IP is IPv6, none is
given. The primary IPv4 is never used for a management interface, nor the other
way round.

The address is sent with the mask NetBox has for it, and bootme only leases it
if that is the mask of its own subnet. A `/32` or a wrong prefix length means no
reply.

Every host with an address is answered, tagged or not.

## Tagging hosts

Tag a device or virtual machine to say what it boots:

| Tag | In effect |
|---|---|
| `bootme:<profile>` | for `tag_ttl` after being added (2 hours by default) |
| `bootme-persist:<profile>` | until removed |

NetBox slugs cannot contain a colon, so give tags slugs such as `bootme-alpine`
and `bootme-persist-alpine`; only the name matters.

While a `bootme:` tag is in effect it overrides any `bootme-persist:` tag, and
when it expires the persistent one applies again. So a host can be
`bootme-persist:local`, and tagging it `bootme:installer` reinstalls it.

bootme's request is matched against every MAC address on every interface of
devices and virtual machines. Management interfaces never get a profile, and
tags are not looked at for a host that is not netbooting.

### Temporary tags

NetBox does not record when a tag was added, so the plugin looks for the
addition in the change log.

- To start the time again, remove the tag and add it again. Saving the object
  with the tag already on it does nothing.
- Expired tags stay on the object. They are ignored, not removed.
- A tag with no change log entry counts as expired. That includes tags added in
  `nbshell`, by scripts that do not call `snapshot()` before changing tags, and
  by renaming a tag.
- Keep `tag_ttl` shorter than NetBox's `CHANGELOG_RETENTION` (90 days by
  default), or pruning will expire tags early.
- A host that netboots again within the time boots the profile again. Remove
  the tag when an installation finishes if that matters.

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
        "tag_ttl": 7200,       # seconds; the default
    },
}
```

### In Docker

For the [netbox-docker](https://github.com/netbox-community/netbox-docker)
image, build your own on top of it. Every NetBox container (web, worker and
housekeeping) must use that image.

```dockerfile
FROM netboxcommunity/netbox:v4.7.6
RUN /usr/local/bin/uv pip install --python /opt/netbox/venv/bin/python \
    netbox-bootme==0.2.0
COPY plugins.py /etc/netbox/config/plugins.py
```

`plugins.py` holds the `PLUGINS` and `PLUGINS_CONFIG` shown above. Without PyPI,
install from the tag instead (the build needs `git`):
`git+https://github.com/resinstack/netbox-bootme@v0.2.0`, or the wheel attached
to the GitHub release.

## Releasing

Change `__version__` in `netbox_bootme/version.py`, commit, then push a tag
`v<version>`. The release workflow checks the tag matches the version, runs the
tests, attaches the wheel and sdist to a GitHub release, and publishes to PyPI
using [trusted publishing](https://docs.pypi.org/trusted-publishers/) with workflow
`release.yml` and environment `pypi`.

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

With `require_auth: False`, anyone who can reach NetBox can ask for the address
and profile of a MAC address. Only this endpoint is opened; leave out `headers` in bootme.

## The endpoint

`POST /api/plugins/bootme/lookup/` with
`{"mac": "52:54:00:12:34:56", "arch": "efi-x86_64"}`. An empty `arch` means the
host is not netbooting. Other fields bootme sends are ignored.

| Status | Meaning | bootme then |
|---|---|---|
| 200 `{"profile": "alpine", "lease": {"address": "10.0.0.10/24"}}` | either or both found | leases and boots accordingly |
| 404 | unknown MAC, or no address and no tag in effect | asks its next backend |
| 409 | several addresses or profiles, or an empty profile | does not reply to the host |
| 403 | bad token or missing permission | does not reply to the host |
| 400 | not a MAC address | does not reply to the host |

If several objects share a MAC, their tags are combined, with temporary tags
still taking precedence. It is a conflict only if the addresses, or the tags
that apply, differ.

A 200 ends bootme's search, even with only an address, so a later backend (such
as a `static` default) is not asked what that host boots. An address with no
profile needs a bootme with authoritative mode, in proxy mode too: older
versions reject it.

A wrong URL, or NetBox without the plugin enabled, also answers 404. Whatever
bootme does next must be safe for that.

## Testing

`testing/test.sh` runs the tests inside a real NetBox using Docker Compose.
