"""Constantes de l'intégration RFPlayer NG."""

from __future__ import annotations

DOMAIN = "rfplayer_ng"
MANUFACTURER = "GCE Electronics / Ziblue"

CONF_PORT = "port"
CONF_ADDRESS = "address"
CONF_DEVICE_KIND = "device_kind"
CONF_REMOTE_ID = "remote_id"

# Types de sous-entrées (un appareil ajouté = une sous-entrée).
SUBENTRY_CHACON_DEVICE = "chacon_device"
SUBENTRY_CHACON_REMOTE = "chacon_remote"

KIND_SWITCH = "switch"
KIND_LIGHT = "light"
KIND_DIMMER = "dimmer"
DEVICE_KINDS = [KIND_SWITCH, KIND_LIGHT, KIND_DIMMER]

PROTOCOL_CHACON = "CHACON"

EVENT_FRAME_RECEIVED = f"{DOMAIN}_frame"
SIGNAL_FRAME = f"{DOMAIN}_frame_{{}}"

SERVICE_SEND_COMMAND = "send_command"
ATTR_COMMAND = "command"
