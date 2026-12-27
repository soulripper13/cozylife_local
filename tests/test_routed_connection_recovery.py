"""Connection refusal is a transport failure, including on routed networks."""

import asyncio
import json
import types
from unittest.mock import patch

import pytest

from test_sensor_transport import (
    _load_api,
    _load_config_flow,
    _load_coordinator,
    _manual_flow,
)


def test_powered_refusal_recovers_when_same_tcp_endpoint_returns_without_udp():
    Device = _load_api()
    Coordinator = _load_coordinator()

    async def exercise():
        tasks, writers = [], []
        report = asyncio.Event()
        received = []

        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            writers.append(writer)
            try:
                while raw := await reader.readline():
                    assert raw.endswith(b"\r\n")
                    request = json.loads(raw)
                    received.append(request)
                    assert request["cmd"] == 2
                    writer.write((json.dumps({
                        "cmd": 2, "res": 0, "sn": request["sn"],
                        "msg": {"data": {"1": 1, "29": 2300}}
                    }) + "\r\n").encode())
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        server.close()
        await server.wait_closed()

        device = Device("127.0.0.1", timeout=0.2)
        device.restore_from_cache("test-routed-device", "jOURNt", "00", ["1", "29"])
        c = object.__new__(Coordinator)
        c.device = device
        c.data, c.last_update_success = {}, False
        c._closed = c._uses_sensor_polling = False
        c._powered_report_count = 0
        c.classification = types.SimpleNamespace(
            is_environment_sensor=False, is_light=False,
            supports_switch_entities=False, supports_plug_metering=False)

        def publish(data):
            c.data = data
            c.last_update_success = True
            report.set()

        c.async_set_updated_data = publish
        device.set_message_listener(c._async_handle_device_message)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT", port):
                for _ in range(2):
                    with pytest.raises(RuntimeError, match="Failed to request state"):
                        await c._async_get_local_state()
                    assert device.last_transport_error == "ConnectionRefusedError"
                    assert not c.last_update_success
                    assert c.data == {}
                server = await asyncio.start_server(peer, "127.0.0.1", port)
                try:
                    await c._async_get_local_state()
                except RuntimeError as err:
                    assert str(err) == "No recent CozyLife device state"
                await asyncio.wait_for(report.wait(), 1)
                assert c.last_update_success
                assert c.data == {"1": 1, "29": 2300}
                assert device.last_transport_error is None
                assert device.is_connected
                assert received
                # No announcement or discovery service was used anywhere.
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            for writer in writers:
                writer.close()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_manual_ip_recovery_verifies_identity_and_delegates_existing_entry_update():
    """Exercise real TCP identity/inventory before HA's duplicate-entry guard."""
    Device = _load_api()
    module = _load_config_flow()

    class ExistingDevice(Exception):
        pass

    async def exercise():
        tasks, writers = [], []
        closed = asyncio.Event()
        did = "test-existing-device"

        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            writers.append(writer)
            try:
                while raw := await reader.readline():
                    assert raw.endswith(b"\r\n")
                    request = json.loads(raw)
                    if request["cmd"] == 0:
                        msg = {"did": did, "pid": "jOURNt", "dtp": "00"}
                    else:
                        assert request["cmd"] == 2
                        msg = {"attr": [1, 26, 27, 28, 29]}
                    writer.write((json.dumps({
                        "cmd": request["cmd"], "sn": request["sn"],
                        "res": 0, "msg": msg}) + "\r\n").encode())
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()
                closed.set()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        flow = _manual_flow(module)
        def existing_entry_guard(*, updates: dict):
            assert flow.unique_ids == [did]
            # HA applies these updates and schedules entry reload before aborting.
            # The core helper contract is checked separately against HA source.
            recorded = dict(updates)
            flow.abort_updates.append(recorded)
            raise ExistingDevice

        flow._abort_if_unique_id_configured = existing_entry_guard
        try:
            with patch.object(module, "CozyLifeDevice", Device), patch(
                "cozylife_local.cozylife_api.COZYLIFE_PORT",
                server.sockets[0].getsockname()[1],
            ):
                with pytest.raises(ExistingDevice):
                    await flow.async_step_manual({
                        "ip_address": "127.0.0.1", "sensor_pid": "auto"})
            await asyncio.wait_for(closed.wait(), 1)
            assert flow.abort_updates == [{"ip_address": "127.0.0.1"}]
            assert flow.entries == []  # Existing entry/registry identity is retained.
        finally:
            server.close()
            await server.wait_closed()
            for writer in writers:
                writer.close()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())
