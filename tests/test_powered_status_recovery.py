"""APK powered refresh recovery with real CRLF TCP peers."""
import asyncio
import json
import types
import time

import pytest

from unittest.mock import patch
from test_sensor_transport import _load_api, _load_coordinator


@pytest.mark.parametrize("stale_available", [False, True])
def test_unavailable_powered_inventory_reply_recovers_without_power_cycle(stale_available):
    Device = _load_api()
    Coordinator = _load_coordinator()

    async def exercise():
        requests = []
        writers = []
        tasks = []
        reported = asyncio.Event()

        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            writers.append(writer)
            try:
                while raw := await reader.readline():
                    assert raw.endswith(b"\r\n")
                    message = json.loads(raw)
                    attr = message["msg"]["attr"]
                    requests.append(attr)
                    # A live session supplies inventory, but its status refresh
                    # is a separate APK operation. Reopening alone cannot help.
                    msg = {"attr": [1, 26, 28, 29]}
                    if attr == [1]:
                        msg["data"] = {"1": 1, "26": 904, "28": 133, "29": 2300}
                    writer.write((json.dumps({"cmd": 2, "res": 0, "msg": msg}) + "\r\n").encode())
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1", timeout=0.2)
        device.restore_from_cache("recovery-device", "jOURNt", "00", ["1", "26", "28", "29"])
        c = object.__new__(Coordinator)
        c.device = device
        c._powered_report_count = 0
        c._uses_sensor_polling = False
        c._closed = False
        c.data = {}
        c.last_update_success = stale_available
        c._powered_state_evidence_at = time.monotonic() - 61
        c.classification = types.SimpleNamespace(
            is_environment_sensor=False, supports_switch_entities=False,
            supports_plug_metering=False, is_light=False)

        def publish(data):
            c.data = data
            c.last_update_success = True
            reported.set()

        c.async_set_updated_data = publish
        device.set_message_listener(c._async_handle_device_message)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT", server.sockets[0].getsockname()[1]):
                try:
                    await c._async_get_local_state()
                except RuntimeError as err:
                    assert str(err) == "No recent CozyLife device state"
                await asyncio.wait_for(reported.wait(), 1)
                assert c.last_update_success
                assert c.data["29"] == 2300
                assert requests == [[0], [1]]
                assert len(writers) == 1
                # Healthy cycles keep their normal inventory request only.
                await c._async_get_local_state()
                while len(requests) < 3:
                    await asyncio.sleep(0)
                assert requests == [[0], [1], [0]]
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_inventory_only_recovery_is_bounded_and_keeps_original_deadline():
    Device = _load_api()

    async def exercise():
        requests = []
        tasks = []
        all_received = asyncio.Event()
        connections = 0

        async def peer(reader, writer):
            nonlocal connections
            connections += 1
            tasks.append(asyncio.current_task())
            try:
                while raw := await reader.readline():
                    request = json.loads(raw)
                    requests.append(request["msg"]["attr"])
                    writer.write(b'{"cmd":2,"res":0,"msg":{"attr":[1,26,28,29]}}\r\n')
                    await writer.drain()
                    if len(requests) == 8:
                        all_received.set()
            except ConnectionError:
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1")
        reports = []
        device.set_message_listener(lambda msg: reports.append(msg))
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT", server.sockets[0].getsockname()[1]):
                assert await device.async_request_properties(request_status=True)
                deadline = device._properties_requested_at
                assert deadline is not None
                for _ in range(3):
                    assert await device.async_request_properties(request_status=True)
                    assert device._properties_requested_at == deadline
                await asyncio.wait_for(all_received.wait(), 1)
                assert requests == [[0], [1]] * 4
                assert connections == 1
                assert reports == []
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())
