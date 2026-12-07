"""Tests du module protocole (sans Home Assistant)."""

import pytest

from custom_components.rfplayer_ng.protocol import (
    RfplayerNotDetected,
    build_order,
    format_address,
    parse_address,
    parse_hello,
    parse_json_frame,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("A1", 0), ("a16", 15), ("B1", 16), ("P16", 255), ("12", 12), (" 0 ", 0), (200, 200)],
)
def test_parse_address(value, expected) -> None:
    assert parse_address(value) == expected


@pytest.mark.parametrize("value", ["Q1", "A17", "A0", "256", "-1", "abc", ""])
def test_parse_address_invalid(value) -> None:
    with pytest.raises(ValueError):
        parse_address(value)


def test_format_address_roundtrip() -> None:
    for number in range(256):
        assert parse_address(format_address(number)) == number


def test_build_order() -> None:
    assert build_order("on", "chacon", "A3") == "ON CHACON ID 2"
    assert build_order("DIM", "CHACON", 12, dim=40) == "DIM CHACON ID 12 %40"
    assert build_order("ASSOC", "CHACON", 5) == "ASSOC CHACON ID 5"
    with pytest.raises(ValueError):
        build_order("DIM", "CHACON", 1, dim=101)


def test_parse_hello() -> None:
    info = parse_hello(
        "Welcome to Ziblue Dongle RFPLAYER (RFP1000, Firmware V1.12 Mac 0xF6C09FA1)!"
    )
    assert info.mac == "0xF6C09FA1"
    assert info.firmware == "1.12"
    with pytest.raises(RfplayerNotDetected):
        parse_hello("bonjour")


def test_parse_chacon_frame() -> None:
    # Exemple de la documentation de l'API, FORMAT JSON.
    frame = parse_json_frame(
        '{ "frame" :{"header": {"frameType": "0", "dataFlag": "0", "rfLevel": "-41", '
        '"floorNoise": "-97", "rfQuality": "10", "protocol": "4", "protocolMeaning": '
        '"CHACON", "infoType": "1", "frequency": "433920"},"infos": {"subType": "1", '
        '"id": "146139014", "subTypeMeaning": "ON"}}}'
    )
    assert frame is not None
    assert frame.protocol_name == "CHACON"
    assert frame.device_id == 146139014
    assert frame.action == "on"
    assert frame.rf_level == -41


def test_parse_oregon_frame_has_no_action() -> None:
    frame = parse_json_frame(
        '{ "frame" :{"header": {"protocol": "5", "protocolMeaning": "OREGON", '
        '"infoType": "4"},"infos": {"subType": "0", "id_PHY": "0x1A2D"}}}'
    )
    assert frame is not None
    assert frame.action is None


def test_parse_bad_json() -> None:
    assert parse_json_frame("{pas du json") is None
    assert parse_json_frame('{"autre": 1}') is None


def test_parse_oregon_measures() -> None:
    frame = parse_json_frame(
        '{ "frame" :{"header": {"protocol": "5", "protocolMeaning": "OREGON", "infoType": "4"},'
        '"infos": {"subType": "0", "adr_channel": "19713", "lowBatt": "0", "measures" : '
        '[{"type" : "temperature", "value" : "-3.5", "unit" : "Celsius"}, '
        '{"type" : "hygrometry", "value" : "81", "unit" : "%"}]}}}'
    )
    assert frame.adr_channel == 19713
    assert frame.measures == {"temperature": -3.5, "hygrometry": 81.0}
    assert frame.low_battery is False


def test_terminators_split_lines() -> None:
    """Réponses terminées par \\0, \\r ou \\n, éventuellement découpées en morceaux."""
    from custom_components.rfplayer_ng.protocol import RfplayerClient, _SerialProtocol

    client = RfplayerClient("/dev/null")
    lines: list[str] = []
    client.handle_line = lines.append  # type: ignore[method-assign]
    proto = _SerialProtocol(client)
    proto.data_received(b"ZIA-- Welcome to Zib")
    proto.data_received(b"lue Dongle\x00ZIA--PONG\r\n\x00junk ZIA33{}\n")
    assert lines == ["ZIA-- Welcome to Ziblue Dongle", "ZIA--PONG", "ZIA33{}"]


def test_parse_hello_real_firmware_139() -> None:
    """Réponse réelle d'un RFPlayer en firmware 1.39 : pas d'adresse MAC, « Firmware= »."""
    info = parse_hello(
        "Welcome to Ziblue Dongle RFPLAYER (RFP1000, Firmware=V1.39 F=433Mhz & 868Mhz EU)!"
    )
    assert info.firmware == "1.39"
    assert info.mac is None


def test_build_parrot_learn() -> None:
    from custom_components.rfplayer_ng.protocol import build_parrot_learn

    assert build_parrot_learn(0) == "PARROTLEARN ID 0 ON"
    assert build_parrot_learn("B2", "off", "Portail") == "PARROTLEARN ID 17 OFF [Portail]"
    # Mémo : accents retirés, crochets neutralisés, 30 caractères au plus.
    assert build_parrot_learn(3, "on", "Sonnette [entrée] très très longue") == (
        "PARROTLEARN ID 3 ON [Sonnette entree tres tres long]"
    )
    with pytest.raises(ValueError):
        build_parrot_learn("P1")
    with pytest.raises(ValueError):
        build_parrot_learn(1, "TOGGLE")
