"""Tests de l'assistant de configuration."""

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.rfplayer_ng.const import DOMAIN

PORT = "/dev/serial/by-id/usb-FTDI_RFPLAYER-if00-port0"


async def test_manual_port_success(hass: HomeAssistant, fake_serial) -> None:
    with patch(
        "custom_components.rfplayer_ng.config_flow._list_serial_ports", return_value={}
    ), patch("custom_components.rfplayer_ng.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["step_id"] == "manual"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"port": PORT}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"port": PORT}
    assert result["result"].unique_id == "0xF6C09FA1"


async def test_port_choice_no_answer(hass: HomeAssistant, fake_serial) -> None:
    fake_serial.answer_hello = False
    with patch(
        "custom_components.rfplayer_ng.config_flow._list_serial_ports",
        return_value={PORT: "RFPlayer"},
    ), patch("custom_components.rfplayer_ng.protocol.DEFAULT_TIMEOUT", 0.05):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["step_id"] == "user"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"port": PORT}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_port_cannot_open(hass: HomeAssistant, fake_serial) -> None:
    fake_serial.fail_open = True
    with patch(
        "custom_components.rfplayer_ng.config_flow._list_serial_ports", return_value={}
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"port": PORT}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def _loaded_entry(hass: HomeAssistant):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, data={"port": PORT}, unique_id="0xF6C09FA1")
    entry.add_to_hass(hass)
    return entry


async def _add(hass: HomeAssistant, entry, kind: str, data: dict):
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, kind), context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.subentries.async_configure(result["flow_id"], data)


async def test_add_detector_with_hex_id(hass: HomeAssistant) -> None:
    entry = await _loaded_entry(hass)
    result = await _add(
        hass, entry, "chacon_sensor",
        {"name": "Porte garage", "sensor_id": "0x5bd5b589", "sensor_class": "garage_door"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(iter(entry.subentries.values()))
    assert sub.data == {"sensor_id": 1540732297, "sensor_class": "garage_door"}


async def test_add_device_address_checks(hass: HomeAssistant) -> None:
    entry = await _loaded_entry(hass)
    result = await _add(
        hass, entry, "chacon_device",
        {"name": "Ventilation", "protocol": "chacon", "address": "A8", "device_kind": "switch"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(iter(entry.subentries.values()))
    assert sub.data == {"protocol": "CHACON", "address": 7, "device_kind": "switch"}

    # Même adresse en Chacon : refusée ; en Edisio : acceptée.
    result = await _add(
        hass, entry, "chacon_device",
        {"name": "Doublon", "protocol": "chacon", "address": "7", "device_kind": "switch"},
    )
    assert result["errors"] == {"address": "address_in_use"}
    result = await _add(
        hass, entry, "chacon_device",
        {"name": "Edisio", "protocol": "edisio", "address": "7", "device_kind": "dimmer"},
    )
    assert result["errors"] == {"device_kind": "dimmer_not_supported"}
    result = await _add(
        hass, entry, "chacon_device",
        {"name": "Edisio", "protocol": "edisio", "address": "7", "device_kind": "light"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_add_oregon_probe(hass: HomeAssistant) -> None:
    entry = await _loaded_entry(hass)
    result = await _add(hass, entry, "oregon_sensor", {"name": "", "oregon_id": "19713"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sonde Oregon canal 1"
    result = await _add(hass, entry, "oregon_sensor", {"name": "x", "oregon_id": "70000"})
    assert result["errors"] == {"oregon_id": "invalid_oregon_id"}


async def test_add_parrot_devices(hass: HomeAssistant) -> None:
    entry = await _loaded_entry(hass)
    # Adresse libre proposée par défaut.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "parrot_device"), context={"source": "user"}
    )
    defaults = {k.schema: k.default() for k in result["data_schema"].schema}
    assert defaults["address"] == "A1"

    result = await _add(
        hass, entry, "parrot_device",
        {"name": "Portail", "parrot_kind": "button", "address": "C1", "sensor_class": "opening"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sub = next(iter(entry.subentries.values()))
    assert sub.data == {"parrot_kind": "button", "address": 32}

    result = await _add(
        hass, entry, "parrot_device",
        {"name": "Fumée", "parrot_kind": "sensor", "address": "C2", "sensor_class": "smoke"},
    )
    assert result["errors"] == {"address": "sensor_address"}
    result = await _add(
        hass, entry, "parrot_device",
        {"name": "X", "parrot_kind": "switch", "address": "P1", "sensor_class": "opening"},
    )
    assert result["errors"] == {"address": "invalid_parrot_address"}
    result = await _add(
        hass, entry, "parrot_device",
        {"name": "X", "parrot_kind": "switch", "address": "32", "sensor_class": "opening"},
    )
    assert result["errors"] == {"address": "address_in_use"}
    result = await _add(
        hass, entry, "parrot_device",
        {"name": "Fumée", "parrot_kind": "sensor", "address": "B16", "sensor_class": "smoke"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
