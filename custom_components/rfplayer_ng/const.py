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
SUBENTRY_PARROT_DEVICE = "parrot_device"

KIND_SWITCH = "switch"
KIND_LIGHT = "light"
KIND_DIMMER = "dimmer"
DEVICE_KINDS = [KIND_SWITCH, KIND_LIGHT, KIND_DIMMER]

PROTOCOL_CHACON = "CHACON"
PROTOCOL_EDISIO = "EDISIO"
PROTOCOL_PARROT = "PARROT"

# Appareils appris en mode Parrot.
CONF_PARROT_KIND = "parrot_kind"
PARROT_KIND_SWITCH = "switch"  # rejoue la trame ON ou OFF
PARROT_KIND_BUTTON = "button"  # rejoue une seule trame (portail, sonnette…)
PARROT_KIND_SENSOR = "sensor"  # reconnaît la trame à la réception (A1 à B16)
PARROT_KINDS = [PARROT_KIND_SWITCH, PARROT_KIND_BUTTON, PARROT_KIND_SENSOR]
# Clés du formulaire (minuscules imposées par Home Assistant) -> nom de protocole.
DEVICE_PROTOCOLS = {"chacon": PROTOCOL_CHACON, "edisio": PROTOCOL_EDISIO}

# Classes proposées pour les détecteurs Chacon/DIO (ouvert = trame ON).
SENSOR_CLASSES = ["door", "window", "garage_door", "opening", "motion"]
# Les appareils appris peuvent être des détecteurs d'autres marques.
PARROT_SENSOR_CLASSES = [*SENSOR_CLASSES, "smoke", "moisture", "problem"]

EVENT_FRAME_RECEIVED = f"{DOMAIN}_frame"
SIGNAL_FRAME = f"{DOMAIN}_frame_{{}}"

SERVICE_SEND_COMMAND = "send_command"
SERVICE_PARROT_LEARN = "parrot_learn"
ATTR_ADDRESS = "address"
ATTR_ACTION = "action"
ATTR_REMINDER = "reminder"
ATTR_COMMAND = "command"
