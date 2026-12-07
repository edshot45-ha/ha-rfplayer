"""Outils de test : faux RFPlayer branché sur un faux port série."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from unittest.mock import patch

import pytest

HELLO_ANSWER = (
    # Comme le vrai RFPlayer : réponse terminée par un caractère nul.
    b"ZIA-- Welcome to Ziblue Dongle RFPLAYER (RFP1000, Firmware V1.39 Mac 0xF6C09FA1)!\x00"
)


class FakeTransport(asyncio.Transport):
    """Simule le port série : répond à HELLO et mémorise les commandes envoyées."""

    def __init__(self, protocol: asyncio.Protocol, answer_hello: bool = True) -> None:
        super().__init__()
        self.protocol = protocol
        self.answer_hello = answer_hello
        self.written: list[str] = []
        self.closed = False

    def write(self, data: bytes) -> None:
        text = data.decode("latin-1").strip()
        self.written.append(text)
        if text == "ZIA++HELLO" and self.answer_hello:
            asyncio.get_running_loop().call_soon(self.protocol.data_received, HELLO_ANSWER)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.protocol.connection_lost(None)

    def abort(self) -> None:
        self.close()

    def is_closing(self) -> bool:
        return self.closed

    def receive(self, line: str) -> None:
        """Injecte une ligne comme si elle venait du RFPlayer."""
        self.protocol.data_received((line + "\x00").encode("latin-1"))

    @property
    def orders(self) -> list[str]:
        """Commandes envoyées, sans préfixe ni initialisation."""
        return [
            w.removeprefix("ZIA++")
            for w in self.written
            if w not in ("ZIA++HELLO", "ZIA++FORMAT JSON")
        ]


class FakeSerial:
    """Fabrique de faux ports ; garde le dernier transport créé."""

    def __init__(self) -> None:
        self.transport: FakeTransport | None = None
        self.answer_hello = True
        self.fail_open = False

    async def create(self, loop, protocol_factory, url, **kwargs):
        if self.fail_open:
            raise OSError("port absent")
        protocol = protocol_factory()
        self.transport = FakeTransport(protocol, self.answer_hello)
        # Comme serial_asyncio_fast : connection_made() au tour de boucle suivant.
        loop.call_soon(protocol.connection_made, self.transport)
        return self.transport, protocol


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Autorise le chargement de custom_components."""
    return


@pytest.fixture
def fake_serial() -> Generator[FakeSerial]:
    """Remplace l'ouverture du port série par un faux RFPlayer."""
    fake = FakeSerial()
    with patch(
        "custom_components.rfplayer_ng.protocol.serial_asyncio_fast.create_serial_connection",
        side_effect=fake.create,
    ):
        yield fake
