ARG NETBOX_VERSION=v4.7.6
FROM netboxcommunity/netbox:${NETBOX_VERSION}
COPY pyproject.toml README.md /src/
COPY netbox_bootme /src/netbox_bootme
RUN /usr/local/bin/uv pip install --python /opt/netbox/venv/bin/python /src
COPY testing/plugins.py /etc/netbox/config/plugins.py
