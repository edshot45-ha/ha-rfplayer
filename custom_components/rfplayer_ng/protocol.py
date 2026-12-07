"""Communication série avec le RFPlayer (Ziblue / GCE Electronics RFP1000).

Ce module ne dépend pas de Home Assistant : il ouvre le port série, envoie
les commandes texte (préfixe ``ZIA++``) et décode les trames reçues au
format JSON (préfixe ``ZIA33``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import serial_asyncio_fast

_LOGGER = logging.getLogger(__name__)

BAUDRATE = 115200
COMMAND_PREFIX = "ZIA++"
ANSWER_PREFIX = "ZIA--"
JSON_FRAME_PREFIX = "ZIA33"
HELLO_SIGNATURE = "Welcome to Ziblue Dongle"
DEFAULT_TIMEOUT = 5.0

# Numéros de protocole des trames reçues (champ "protocol").
RX_PROTOCOLS: dict[int, str] = {
    1: "X10",
    2: "VISONIC",
    3: "BLYSS",
    4: "CHACON",
    5: "OREGON",
    6: "DOMIA",
    7: "OWL",
    8: "X2D",
    9: "RTS",
    10: "KD101",
    11: "PARROT",
    13: "TIC",
    14: "FS20",
    15: "JAMMING",
    16: "EDISIO",
}

# Sous-types des trames de type 1 (Chacon, X10 32 bits, Blyss...).
SUBTYPE_OFF = 0
SUBTYPE_ON = 1
SUBTYPE_ALL_OFF = 4
SUBTYPE_ALL_ON = 5
SUBTYPE_NAMES: dict[int, str] = {
    SUBTYPE_OFF: "off",
    SUBTYPE_ON: "on",
    SUBTYPE_ALL_OFF: "all_off",
    SUBTYPE_ALL_ON: "all_on",
}

_X10_ADDRESS = re.compile(r"^([A-P])(1[0-6]|[1-9])$")
_MAC = re.compile(r"Mac\s+(0x[0-9A-Fa-f]+)")
_FIRMWARE = re.compile(r"Firmware[\s=]+V?([0-9.]+)")


class RfplayerError(Exception):
    """Erreur générale de communication avec le RFPlayer."""


class RfplayerNotDetected(RfplayerError):
    """Le port série ne répond pas comme un RFPlayer."""


def parse_address(value: str | int) -> int:
    """Convertit une adresse (« A1 » à « P16 » ou 0 à 255) en entier.

    A1 = 0, A16 = 15, B1 = 16 … P16 = 255.
    """
    if isinstance(value, int):
        number = value
    else:
        text = value.strip().upper()
        match = _X10_ADDRESS.match(text)
        if match:
            house = ord(match.group(1)) - ord("A")
            unit = int(match.group(2)) - 1
            return house * 16 + unit
        if not text.isdigit():
            raise ValueError(f"Adresse invalide : {value!r}")
        number = int(text)
    if not 0 <= number <= 255:
        raise ValueError(f"Adresse hors limites (0 à 255) : {value!r}")
    return number


def format_address(number: int) -> str:
    """Convertit un entier 0-255 en adresse lisible « A1 » à « P16 »."""
    if not 0 <= number <= 255:
        raise ValueError(f"Adresse hors limites (0 à 255) : {number}")
    return f"{chr(ord('A') + number // 16)}{number % 16 + 1}"


def build_order(
    action: str,
    protocol: str,
    address: int,
    *,
    dim: int | None = None,
    burst: int | None = None,
    qualifier: int | None = None,
) -> str:
    """Construit une commande d'envoi d'ordre radio, ex. « ON CHACON ID 3 »."""
    parts = [action.upper(), protocol.upper(), "ID", str(parse_address(address))]
    if dim is not None:
        if not 0 <= dim <= 100:
            raise ValueError(f"Variation hors limites (0 à 100) : {dim}")
        parts.append(f"%{dim}")
    if burst:
        parts.extend(["BURST", str(burst)])
    if qualifier is not None:
        parts.extend(["QUALIFIER", str(qualifier)])
    return " ".join(parts)


# Mode Parrot : A1 à O16 enregistrables (P1-P16 réservés), seules les entrées
# A1 à B16 sont reconnues à la réception.
PARROT_MAX_ADDRESS = 239
PARROT_MAX_RX_ADDRESS = 31
_REMINDER_MAX = 30


def _reminder(text: str) -> str:
    """Texte mémo pour le dongle : ASCII, sans crochets, 30 caractères au plus."""
    ascii_text = (
        unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    )
    cleaned = re.sub(r"[\[\]\r\n\0]", " ", ascii_text)
    return " ".join(cleaned.split())[:_REMINDER_MAX].strip()


def build_parrot_learn(address: int, action: str = "ON", reminder: str | None = None) -> str:
    """Construit « PARROTLEARN ID x ON [mémo] » (capture d'une trame inconnue)."""
    number = parse_address(address)
    if number > PARROT_MAX_ADDRESS:
        raise ValueError(f"Adresse Parrot hors limites (A1 à O16) : {address!r}")
    action = action.upper()
    if action not in ("ON", "OFF"):
        raise ValueError(f"Action Parrot invalide : {action!r}")
    command = f"PARROTLEARN ID {number} {action}"
    if reminder and (text := _reminder(reminder)):
        command += f" [{text}]"
    return command


@dataclass(slots=True)
class RfplayerFrame:
    """Trame radio reçue et décodée."""

    protocol: int
    protocol_name: str
    info_type: int
    sub_type: int | None
    device_id: int | None
    frequency: int | None = None
    rf_level: int | None = None
    rf_quality: int | None = None
    infos: dict[str, Any] = field(default_factory=dict)

    @property
    def measures(self) -> dict[str, float]:
        """Mesures des sondes (Oregon, OWL…) : {"temperature": 21.3, "hygrometry": 55}."""
        result: dict[str, float] = {}
        raw = self.infos.get("measures")
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            return result
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                result[str(item.get("type", "")).lower()] = float(item.get("value"))
            except (TypeError, ValueError):
                continue
        return result

    @property
    def adr_channel(self) -> int | None:
        """Identifiant des sondes Oregon : adresse (octet haut) et canal (octet bas)."""
        return _as_int(self.infos.get("adr_channel"))

    @property
    def low_battery(self) -> bool | None:
        """Pile faible, si la trame le précise."""
        value = _as_int(self.infos.get("lowBatt"))
        return None if value is None else bool(value)

    @property
    def action(self) -> str | None:
        """Action lisible pour les trames de type marche/arrêt."""
        if self.info_type in (0, 1) and self.sub_type is not None:
            return SUBTYPE_NAMES.get(self.sub_type)
        return None


def _as_int(value: Any) -> int | None:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return None


def parse_json_frame(payload: str) -> RfplayerFrame | None:
    """Décode le contenu JSON d'une trame ``ZIA33``."""
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        _LOGGER.debug("Trame JSON illisible : %s", payload)
        return None
    frame = data.get("frame") if isinstance(data, dict) else None
    if not isinstance(frame, dict):
        return None
    header = frame.get("header") or {}
    infos = frame.get("infos") or {}
    protocol = _as_int(header.get("protocol"))
    if protocol is None:
        return None
    return RfplayerFrame(
        protocol=protocol,
        protocol_name=str(
            header.get("protocolMeaning") or RX_PROTOCOLS.get(protocol, protocol)
        ).upper(),
        info_type=_as_int(header.get("infoType")) or 0,
        sub_type=_as_int(infos.get("subType")),
        device_id=_as_int(infos.get("id")),
        frequency=_as_int(header.get("frequency")),
        rf_level=_as_int(header.get("rfLevel")),
        rf_quality=_as_int(header.get("rfQuality")),
        infos=infos,
    )


@dataclass(slots=True)
class DongleInfo:
    """Informations renvoyées par la commande HELLO."""

    raw: str
    mac: str | None
    firmware: str | None


def parse_hello(answer: str) -> DongleInfo:
    """Analyse la réponse à HELLO."""
    if HELLO_SIGNATURE not in answer:
        raise RfplayerNotDetected(f"Réponse inattendue : {answer!r}")
    mac = _MAC.search(answer)
    firmware = _FIRMWARE.search(answer)
    return DongleInfo(
        raw=answer.strip(),
        mac=mac.group(1).upper().replace("0X", "0x") if mac else None,
        firmware=firmware.group(1) if firmware else None,
    )


FrameCallback = Callable[[RfplayerFrame], None]


_TERMINATORS = ("\0", "\r", "\n")


class _SerialProtocol(asyncio.Protocol):
    """Découpe le flux série en lignes commençant par ``ZI``.

    Le RFPlayer termine ses réponses et ses trames par ``\\0`` (caractère nul)
    ou ``\\r`` ; ``\\n`` est aussi accepté.
    """

    def __init__(self, client: RfplayerClient) -> None:
        self._client = client
        self._buffer = ""
        self.transport: asyncio.Transport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def data_received(self, data: bytes) -> None:
        self._buffer += data.decode("latin-1")
        while True:
            positions = [
                p for p in (self._buffer.find(t) for t in _TERMINATORS) if p >= 0
            ]
            if not positions:
                break
            end = min(positions)
            line, self._buffer = self._buffer[:end], self._buffer[end + 1 :]
            start = line.find("ZI")
            if start >= 0:
                self._client.handle_line(line[start:])
        if len(self._buffer) > 8192:
            _LOGGER.warning("Tampon série saturé, données ignorées")
            self._buffer = ""

    def connection_lost(self, exc: Exception | None) -> None:
        self._client.handle_connection_lost(exc)


class RfplayerClient:
    """Client asynchrone du RFPlayer."""

    def __init__(self, port: str) -> None:
        self.port = port
        self._protocol: _SerialProtocol | None = None
        self._transport: asyncio.Transport | None = None
        self._answer: asyncio.Future[str] | None = None
        self._request_lock = asyncio.Lock()
        self._frame_listeners: list[FrameCallback] = []
        self._disconnect_listeners: list[Callable[[], None]] = []
        self.info: DongleInfo | None = None
        self.connected = False

    async def connect(self) -> DongleInfo:
        """Ouvre le port, vérifie le RFPlayer et active la réception JSON."""
        loop = asyncio.get_running_loop()
        try:
            transport, protocol = await serial_asyncio_fast.create_serial_connection(
                loop, lambda: _SerialProtocol(self), self.port, baudrate=BAUDRATE
            )
        except Exception as err:
            raise RfplayerError(f"Impossible d'ouvrir {self.port} : {err}") from err
        # Le transport renvoyé est utilisable tout de suite ; connection_made()
        # du protocole n'est appelé qu'au tour de boucle suivant.
        self._protocol = protocol
        self._transport = transport
        self.connected = True
        try:
            self.info = parse_hello(await self.request("HELLO"))
            await self.send("FORMAT JSON")
        except Exception:
            await self.disconnect()
            raise
        return self.info

    async def disconnect(self) -> None:
        """Ferme le port série."""
        self.connected = False
        if self._transport is not None:
            # abort() ferme tout de suite, même si des données attendent d'être
            # envoyées ; close() pourrait garder le port verrouillé indéfiniment.
            self._transport.abort()
        self._transport = None
        self._protocol = None

    async def send(self, command: str) -> None:
        """Envoie une commande sans attendre de réponse."""
        if not self.connected or self._transport is None:
            raise RfplayerError("RFPlayer non connecté")
        _LOGGER.debug("Envoi : %s%s", COMMAND_PREFIX, command)
        self._transport.write(f"{COMMAND_PREFIX}{command}\r".encode("latin-1"))

    async def request(self, command: str, timeout: float | None = None) -> str:
        """Envoie une commande qui renvoie une réponse (HELLO, STATUS, PING)."""
        if timeout is None:
            timeout = DEFAULT_TIMEOUT
        async with self._request_lock:
            self._answer = asyncio.get_running_loop().create_future()
            try:
                await self.send(command)
                async with asyncio.timeout(timeout):
                    return await self._answer
            except TimeoutError as err:
                raise RfplayerNotDetected(
                    f"Pas de réponse à {command} sur {self.port}"
                ) from err
            finally:
                self._answer = None

    async def send_order(
        self, action: str, protocol: str, address: int, **kwargs: Any
    ) -> None:
        """Envoie un ordre radio (ON, OFF, DIM, ASSOC…)."""
        await self.send(build_order(action, protocol, address, **kwargs))

    async def parrot_learn(
        self, address: int, action: str = "ON", reminder: str | None = None
    ) -> None:
        """Lance la capture Parrot : le dongle écoute pendant 2 minutes au plus."""
        await self.send(build_parrot_learn(address, action, reminder))

    def add_frame_listener(self, callback: FrameCallback) -> Callable[[], None]:
        """Abonne une fonction aux trames reçues ; renvoie la fonction de désabonnement."""
        self._frame_listeners.append(callback)
        return lambda: self._frame_listeners.remove(callback)

    def add_disconnect_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Abonne une fonction à la perte de connexion."""
        self._disconnect_listeners.append(callback)
        return lambda: self._disconnect_listeners.remove(callback)

    def handle_line(self, line: str) -> None:
        """Traite une ligne complète reçue du RFPlayer."""
        _LOGGER.debug("Reçu : %s", line)
        if line.startswith(ANSWER_PREFIX):
            if self._answer is not None and not self._answer.done():
                self._answer.set_result(line[len(ANSWER_PREFIX) :].strip())
            return
        if line.startswith(JSON_FRAME_PREFIX):
            frame = parse_json_frame(line[len(JSON_FRAME_PREFIX) :])
            if frame is None:
                return
            for listener in list(self._frame_listeners):
                try:
                    listener(frame)
                except Exception:
                    _LOGGER.exception("Erreur dans le traitement d'une trame")

    def handle_connection_lost(self, exc: Exception | None) -> None:
        """Signale la perte du port série."""
        was_connected = self.connected
        self.connected = False
        if self._answer is not None and not self._answer.done():
            self._answer.set_exception(RfplayerError("Connexion perdue"))
        if was_connected:
            _LOGGER.warning("Connexion au RFPlayer perdue : %s", exc)
            for listener in list(self._disconnect_listeners):
                listener()
