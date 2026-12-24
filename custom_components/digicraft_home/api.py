from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from enum import IntEnum
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any

import aiohttp
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)
PING_TIMEOUT = aiohttp.ClientTimeout(total=3)
COMMAND_INTERVAL = 1.1

IV_LEN = 12
TAG_LEN = 16

KEY_PATTERN = re.compile(r"[!-~]{8,32}")
NONCE_PATTERN = re.compile(r"0|[1-9][0-9]{0,19}")
MAC_PATTERN = re.compile(r"[0-9a-f]{12}")


class SecurityLevel(IntEnum):
    KEY = 1
    HMAC = 2
    ENCRYPTED = 3


class HubError(Exception):
    pass


class HubConnectionError(HubError):
    pass


class HubAuthError(HubError):
    pass


class HubBusyError(HubError):
    pass


class HubCommandCancelledError(HubError):
    pass


@dataclass(frozen=True, slots=True)
class HubInfo:
    mac: str
    model: str
    firmware: str
    hardware: str | None


def normalize_mac(value: str) -> str | None:
    mac = re.sub(r"[:\-. ]", "", value).lower()
    return mac if MAC_PATTERN.fullmatch(mac) else None


def default_key(mac: str) -> str:
    return f"digicraft-{mac}"


def is_key_valid(key: str) -> bool:
    return KEY_PATTERN.fullmatch(key) is not None


def sign(key: str, nonce: str, path: str, body: bytes) -> str:
    message = f"{nonce}\n{path}\n".encode() + body
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def _cipher(key: str) -> AESGCM:
    return AESGCM(hashlib.sha256(key.encode()).digest())


def encrypt(key: str, message: dict[str, Any]) -> dict[str, str]:
    iv = os.urandom(IV_LEN)
    encrypted = _cipher(key).encrypt(iv, _dump(message), None)
    parts = {"iv": iv, "data": encrypted[:-TAG_LEN], "tag": encrypted[-TAG_LEN:]}
    return {name: base64.b64encode(value).decode() for name, value in parts.items()}


def decrypt(key: str, envelope: dict[str, Any]) -> dict[str, Any]:
    try:
        iv, data, tag = (
            base64.b64decode(envelope[name], validate=True)
            for name in ("iv", "data", "tag")
        )
        if len(iv) != IV_LEN or len(tag) != TAG_LEN:
            raise ValueError("wrong IV or tag length")
        message = json.loads(_cipher(key).decrypt(iv, data + tag, None))
    except (InvalidTag, KeyError, TypeError, ValueError) as err:
        raise HubConnectionError("The encrypted reply is invalid") from err
    if not isinstance(message, dict):
        raise HubConnectionError("The encrypted reply is invalid")
    return message


def _dump(value: dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


class DigicraftHub:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        key: str,
        level: SecurityLevel = SecurityLevel.ENCRYPTED,
    ) -> None:
        self.host = host
        self.key = key
        self.level = level
        self._session = session
        self._command_lock = asyncio.Lock()
        self._last_command = float("-inf")
        self._stop_count = 0
        self._ready = asyncio.Event()
        self._ready.set()

    async def _http(
        self,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT,
    ) -> tuple[int, dict[str, Any]]:
        all_headers = {"Connection": "close", **(headers or {})}
        if body is not None:
            all_headers["Content-Type"] = "application/json"
        try:
            async with self._session.request(
                "GET" if body is None else "POST",
                f"http://{self.host}/api/v1/{path}",
                data=body,
                headers=all_headers,
                timeout=timeout,
                allow_redirects=False,
            ) as response:
                reply = await response.json(content_type=None)
                status = response.status
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise HubConnectionError(
                f"No valid reply from the hub: {err or type(err).__name__}"
            ) from err
        if not isinstance(reply, dict):
            raise HubConnectionError("Unexpected reply from the hub")
        return status, reply

    async def _nonce(self) -> str:
        status, reply = await self._http("nonce")
        nonce = reply.get("nonce")
        if status == 429:
            raise HubBusyError(str(reply.get("message", "Too many requests")))
        if (
            status != 200
            or not isinstance(nonce, str)
            or not NONCE_PATTERN.fullmatch(nonce)
        ):
            raise HubConnectionError("The hub did not return a nonce")
        return nonce

    async def _call(
        self,
        path: str,
        payload: dict[str, Any] | None,
        key: str,
        level: SecurityLevel,
    ) -> dict[str, Any]:
        body = None if payload is None else _dump(payload)
        if level is SecurityLevel.KEY:
            status, reply = await self._http(path, body, {"x-c-key": key})
        elif level is SecurityLevel.HMAC:
            nonce = await self._nonce()
            headers = {"HMAC": sign(key, nonce, path, body or b""), "nonce": nonce}
            status, reply = await self._http(path, body, headers)
        else:
            nonce = await self._nonce()
            message: dict[str, Any] = {"nonce": nonce, "path": path}
            if payload is not None:
                message["payload"] = payload
            status, reply = await self._http("send", _dump(encrypt(key, message)))
            if "data" in reply:
                decrypted = decrypt(key, reply)
                reply = decrypted.get("payload")
                if decrypted.get("nonce") != nonce or not isinstance(reply, dict):
                    raise HubConnectionError("The encrypted reply is invalid")
            elif status == 200:
                raise HubConnectionError("The reply is not encrypted")

        if status == 200:
            return reply
        error = str(reply.get("message", f"HTTP status {status}"))
        raise HubAuthError(error) if status == 401 else HubError(error)

    async def _request(
        self, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        await self._ready.wait()
        try:
            return await self._call(path, payload, self.key, self.level)
        except HubAuthError:
            await self._ready.wait()
        try:
            return await self._call(path, payload, self.key, self.level)
        except HubAuthError:
            for level in (SecurityLevel.ENCRYPTED, SecurityLevel.HMAC):
                if level is not self.level and await self._accepts(self.key, level):
                    _LOGGER.info("The hub now uses security level %d", level)
                    self.level = level
                    return await self._call(path, payload, self.key, level)
            raise

    async def _accepts(self, key: str, level: SecurityLevel) -> bool:
        try:
            await self._call("info", None, key, level)
        except HubAuthError:
            return False
        return True

    async def detect_level(self) -> None:
        status, _ = await self._http("send", b"-")
        if status == 400:
            level = SecurityLevel.ENCRYPTED
            await self._call("info", None, self.key, level)
        elif status == 401:
            level = SecurityLevel.HMAC
            try:
                await self._call("info", None, self.key, level)
            except HubAuthError as err:
                if "HMAC" in str(err):
                    raise
                level = SecurityLevel.KEY
                await self._call("info", None, self.key, level)
        else:
            raise HubConnectionError("The device is not a hub with the local API on")
        self.level = level

    async def ping(self) -> None:
        status, _ = await self._http("info", timeout=PING_TIMEOUT)
        if status != 401:
            raise HubConnectionError("The local API of the hub is off")

    async def get_info(self) -> HubInfo:
        reply = await self._request("info")
        mac = normalize_mac(str(reply.get("mac", "")))
        if mac is None:
            raise HubConnectionError("The hub did not return its MAC address")
        hardware = [reply.get("hwVersion1"), reply.get("hwVersion2")]
        return HubInfo(
            mac=mac,
            model=str(reply.get("model", "IoTHub v2")),
            firmware=str(reply.get("fwVersion", "")),
            hardware=None if None in hardware else ".".join(map(str, hardware)),
        )

    async def _command(self, device: str, action: str) -> None:
        stop_count = self._stop_count
        async with self._command_lock:
            delay = self._last_command + COMMAND_INTERVAL - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            if device == "gate" and stop_count != self._stop_count:
                raise HubCommandCancelledError("Cancelled by a stop command")
            try:
                await self._request(f"control/{device}", {"action": action})
            finally:
                self._last_command = time.monotonic()

    async def control(self, device: str, action: str) -> None:
        if (device, action) != ("gate", "stop"):
            await self._command(device, action)
            return
        self._stop_count += 1
        await self._request("control/gate", {"action": "stop"})

    async def apply_security(
        self, level: SecurityLevel, new_key: str | None = None
    ) -> None:
        self._ready.clear()
        try:
            if new_key is not None and new_key != self.key:
                await self._set_level(SecurityLevel.ENCRYPTED)
                await self._change(
                    "settings/confirmation_key", {"newKey": new_key}, new_key, self.level
                )
            await self._set_level(level)
        finally:
            self._ready.set()

    async def _set_level(self, level: SecurityLevel) -> None:
        if level is not self.level:
            await self._change("settings/mode", {"mode": int(level)}, self.key, level)

    async def _change(
        self, path: str, payload: dict[str, Any], key: str, level: SecurityLevel
    ) -> None:
        try:
            try:
                await self._call(path, payload, self.key, self.level)
            except HubAuthError:
                await self._call(path, payload, self.key, self.level)
        except HubConnectionError, HubAuthError:
            if not await self._accepts(key, level):
                raise
        self.key = key
        self.level = level
