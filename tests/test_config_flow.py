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
