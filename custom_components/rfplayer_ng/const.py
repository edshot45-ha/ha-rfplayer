"""Constantes de l'intégration RFPlayer NG."""

from __future__ import annotations

DOMAIN = "rfplayer_ng"
MANUFACTURER = "GCE Electronics / Ziblue"

CONF_PORT = "port"
CONF_ADDRESS = "address"
CONF_DEVICE_KIND = "device_kind"
CONF_REMOTE_ID = "remote_id"
CONF_PROTOCOL = "protocol"
CONF_SENSOR_ID = "sensor_id"
CONF_SENSOR_CLASS = "sensor_class"
CONF_OREGON_ID = "oregon_id"

# Types de sous-entrées (un appareil ajouté = une sous-entrée).
SUBENTRY_CHACON_DEVICE = "chacon_device"
SUBENTRY_CHACON_REMOTE = "chacon_remote"
SUBENTRY_CHACON_SENSOR = "chacon_sensor"
SUBENTRY_OREGON_SENSOR = "oregon_sensor"

KIND_SWITCH = "switch"
KIND_LIGHT = "light"
KIND_DIMMER = "dimmer"
DEVICE_KINDS = [KIND_SWITCH, KIND_LIGHT, KIND_DIMMER]

PROTOCOL_CHACON = "CHACON"
PROTOCOL_EDISIO = "EDISIO"
# Clés du formulaire (minuscules imposées par Home Assistant) -> nom de protocole.
DEVICE_PROTOCOLS = {"chacon": PROTOCOL_CHACON, "edisio": PROTOCOL_EDISIO}

# Classes proposées pour les détecteurs Chacon/DIO (ouvert = trame ON).
SENSOR_CLASSES = ["door", "window", "garage_door", "opening", "motion"]

EVENT_FRAME_RECEIVED = f"{DOMAIN}_frame"
SIGNAL_FRAME = f"{DOMAIN}_frame_{{}}"

SERVICE_SEND_COMMAND = "send_command"
ATTR_COMMAND = "command"
