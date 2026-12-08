#!/bin/sh
# Run the plugin's tests inside a real NetBox, then remove the containers.
set -eu
cd "$(dirname "$0")"
trap 'docker compose down --volumes >/dev/null 2>&1' EXIT
docker compose build --quiet netbox
docker compose run --rm --workdir /opt/netbox/netbox \
    --entrypoint /opt/netbox/venv/bin/python netbox \
    manage.py test netbox_bootme --noinput "$@"
