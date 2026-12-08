# netbox-bootme

A NetBox plugin that tells [bootme](https://github.com/the-maldridge/bootme)
which boot profile a host uses. NetBox only names the profile; what it boots is
defined in bootme's configuration.

Requires NetBox 4.7 or later.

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
devices and virtual machines.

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
| 404 | unknown MAC, or no tag in effect | asks its next backend |
| 409 | more than one profile, or an empty one | does not reply to the host |
| 403 | bad token or missing permission | does not reply to the host |
| 400 | not a MAC address | does not reply to the host |

If several objects share a MAC, their tags are combined, with temporary tags
still taking precedence. It is a conflict only if the tags that apply name
different profiles.

A wrong URL, or NetBox without the plugin enabled, also answers 404. A host whose
tag has expired gets 404 too. Whatever bootme does next must be safe for all of
these.

## Testing

`testing/test.sh` runs the tests inside a real NetBox using Docker Compose.
