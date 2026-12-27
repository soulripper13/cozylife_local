"""Default-interface discovery must not depend only on limited broadcast."""
import asyncio
import types
from unittest.mock import AsyncMock, patch

from test_sensor_transport import _load_background_discovery


def test_default_only_adapter_gets_actual_subnet_broadcast():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        adapters = [
            {"enabled": True, "default": True,
             "ipv4": [{"address": "192.0.2.73", "network_prefix": 25}]},
            {"enabled": False, "default": False,
             "ipv4": [{"address": "198.51.100.2", "network_prefix": 24}]},
        ]
        # This is HA's real helper behavior for default-only selection.
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            return_value={"255.255.255.255"})), patch.object(
            module, "async_get_adapters", AsyncMock(return_value=adapters), create=True):
            await service._async_update_broadcast_addresses()
        assert service._broadcast_addresses == {"255.255.255.255", "192.0.2.127"}

    asyncio.run(exercise())


def test_default_network_masks_and_selection_refresh_without_assuming_slash24():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        samples = [
            [{"enabled": True, "ipv4": [
                {"address": "192.0.2.73", "network_prefix": 25},
                {"address": "198.51.100.33", "network_prefix": 27}]}],
            [{"enabled": True, "ipv4": [
                {"address": "203.0.113.9", "network_prefix": 28}]}],
        ]
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            return_value={"255.255.255.255"})), patch.object(
            module, "async_get_adapters", AsyncMock(side_effect=samples)):
            await service._async_update_broadcast_addresses()
            assert service._broadcast_addresses == {
                "255.255.255.255", "192.0.2.127", "198.51.100.63"}
            assert service.is_address_on_enabled_network("192.0.2.100")
            assert not service.is_address_on_enabled_network("192.0.2.150")
            await service._async_update_broadcast_addresses()
        assert service._broadcast_addresses == {"255.255.255.255", "203.0.113.15"}
        assert not service.is_address_on_enabled_network("192.0.2.73")

    asyncio.run(exercise())


def test_broadcast_avoids_disabled_loopback_and_point_to_point_peers():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        adapters = [
            {"enabled": False, "ipv4": [{"address": "192.0.2.1", "network_prefix": 24}]},
            {"enabled": True, "ipv4": [
                {"address": "127.0.0.1", "network_prefix": 8},
                {"address": "198.51.100.20", "network_prefix": 31},
                {"address": "203.0.113.7", "network_prefix": 32}]},
            {"enabled": True, "ipv4": []},
        ]
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            return_value={"255.255.255.255", "127.255.255.255",
                          "192.0.2.255", "198.51.100.21", "203.0.113.7"})), patch.object(
            module, "async_get_adapters", AsyncMock(return_value=adapters)):
            await service._async_update_broadcast_addresses()
        assert service._broadcast_addresses == {"255.255.255.255"}
        assert service.is_address_on_enabled_network("198.51.100.21")
        assert service.is_address_on_enabled_network("not-an-ip") is None

    asyncio.run(exercise())


def test_refused_old_address_recovers_via_subnet_announcement_and_verified_tcp():
    """Drop limited broadcasts, then run discovery, identity and state recovery."""
    import json
    from test_sensor_transport import _load_api, _load_coordinator

    Device = _load_api()
    Coordinator = _load_coordinator()
    module = _load_background_discovery()

    async def exercise():
        old_ip, new_ip = "192.0.2.41", "192.0.2.42"
        did, pid = "test-recovery-device", "jOURNt"
        tasks, peer_tasks, writers, requests = [], [], [], []
        recovered = asyncio.Event()
        connected = 0

        async def peer(reader, writer):
            nonlocal connected
            connected += 1
            peer_tasks.append(asyncio.current_task())
            writers.append(writer)
            try:
                while raw := await reader.readline():
                    assert raw.endswith(b"\r\n")
                    request = json.loads(raw)
                    requests.append(request)
                    if request["cmd"] == 0:
                        msg = {"did": did, "pid": pid, "dtp": "00"}
                    else:
                        assert request["cmd"] == 2
                        msg = {"data": {"1": 1}}
                    writer.write((json.dumps({
                        "cmd": request["cmd"], "sn": request["sn"],
                        "res": 0, "msg": msg}) + "\r\n").encode())
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        real_open_connection = asyncio.open_connection

        async def routed_open(ip, requested_port):
            assert requested_port == 5555
            if ip == old_ip:
                raise ConnectionRefusedError("old target refused")
            assert ip == new_ip
            return await real_open_connection("127.0.0.1", port)

        entry = types.SimpleNamespace(
            entry_id="entry", data={"device_id": did, "ip_address": old_ip})

        def create(coro, *_args):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task

        def persist(item, *, data):
            item.data = data

        hass = types.SimpleNamespace(
            async_create_task=create, async_create_background_task=create,
            config_entries=types.SimpleNamespace(async_update_entry=persist))
        device = Device(old_ip, timeout=0.2)
        device.restore_from_cache(did, pid, "00", ["1"])
        c = object.__new__(Coordinator)
        c.device, c.hass, c._entry = device, hass, entry
        c.data, c.last_update_success = {}, False
        c._closed = c._uses_sensor_polling = False
        c._powered_report_count = 0
        c._next_powered_udp_retry_at = 0.0
        c._address_task = c._candidate_ip = None
        c._sensor_status_task = c._identity_refresh_task = c._powered_followup_task = None
        c.classification = types.SimpleNamespace(
            is_environment_sensor=False, is_light=False,
            supports_switch_entities=False, supports_plug_metering=False)

        def publish(data):
            c.data = data
            c.last_update_success = True
            recovered.set()

        async def refresh():
            try:
                await c._async_get_local_state()
            except RuntimeError as err:
                # Asynchronous state can arrive just after the write completes.
                assert str(err) == "No recent CozyLife device state"

        c.async_set_updated_data = publish
        c.async_request_refresh = refresh
        device.set_message_listener(c._async_handle_device_message)
        service = module.CozyLifeBackgroundDiscovery(hass)
        service.register_device(did, entry.entry_id, c.async_handle_discovered_address)
        protocol = module._ApkUdpDiscoveryProtocol(service._handle_device)
        destinations = []

        def send(data, address):
            destinations.append(address)
            assert json.loads(data) == {
                "cmd": 0, "pv": 0, "sn": json.loads(data)["sn"], "msg": {}}
            if address == ("192.0.2.127", 6095):
                for _ in range(2):  # Duplicate replies must not race identity probes.
                    protocol.datagram_received((json.dumps({
                        "cmd": 0, "res": 0,
                        "msg": {"did": did, "pid": pid, "dtp": "00", "ip": new_ip}
                    }) + "\r\n").encode(), (new_ip, 6095))
            # The simulated network does not deliver the limited broadcast.

        service._transport = types.SimpleNamespace(sendto=send, close=lambda: None)
        try:
            with patch.object(asyncio, "open_connection", routed_open):
                try:
                    await c._async_get_local_state()
                except RuntimeError as err:
                    assert "Failed to request state" in str(err)
                else:
                    raise AssertionError("The stale address must initially fail")
                assert not c.last_update_success
                with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
                    return_value={"255.255.255.255"})), patch.object(
                    module, "async_get_adapters", AsyncMock(return_value=[
                        {"enabled": True, "default": True, "ipv4": [
                            {"address": "192.0.2.73", "network_prefix": 25}]}])):
                    await service._async_update_broadcast_addresses()
                service._send_broadcasts(1)
                await asyncio.wait_for(recovered.wait(), 1)
                await asyncio.gather(*tasks)
                assert device.ip_address == entry.data["ip_address"] == new_ip
                assert entry.data["device_id"] == did
                assert c.last_update_success and c.data == {"1": 1}
                assert sum(r["cmd"] == 0 for r in requests) == 1
                assert connected == 2  # Verified candidate, then retained state session.
                request_count = len(requests)
                service._send_broadcasts(1)
                await asyncio.gather(*tasks)
                assert len(requests) == request_count  # No healthy-device query storm.
                assert set(destinations) == {
                    ("192.0.2.127", 6095), ("255.255.255.255", 6095)}
        finally:
            await c.async_close()
            await service.async_stop()
            server.close()
            await server.wait_closed()
            for writer in writers:
                writer.close()
            await asyncio.gather(*peer_tasks)

    asyncio.run(exercise())


def test_downloaded_diagnostics_distinguish_routed_targets_without_private_values():
    import importlib
    import json
    import sys
    from test_sensor_transport import _load_api
    Device = _load_api()
    module = _load_background_discovery()
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules.pop("cozylife_local.diagnostics", None)
    diagnostics = importlib.import_module("cozylife_local.diagnostics")

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            return_value={"255.255.255.255"})), patch.object(
            module, "async_get_adapters", AsyncMock(return_value=[
                {"enabled": True, "ipv4": [
                    {"address": "172.18.0.2", "network_prefix": 16}]}])):
            await service._async_update_broadcast_addresses()
        device = Device("192.0.2.42")
        device.restore_from_cache("private-device-id", "jOURNt", "00", ["1"])
        entry = types.SimpleNamespace(entry_id="entry", data={
            "ip_address": device.ip_address, "device_id": device.device_id,
            "pid": "jOURNt"})
        hass = types.SimpleNamespace(data={diagnostics.DOMAIN: {
            "entry": types.SimpleNamespace(device=device),
            module.DATA_DISCOVERY_SERVICE: service}})
        result = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        assert result["discovery"]["target_on_enabled_ipv4_network"] is False
        assert result["discovery"]["enabled_ipv4_networks"] == 1
        assert result["transport"]["log_context"] == device.log_context
        assert result["discovery"]["running"] is False
        serialized = json.dumps(result)
        for private in ("192.0.2.42", "172.18.0.2", "private-device-id"):
            assert private not in serialized
        # No controller is created just because diagnostics are downloaded.
        hass.data[diagnostics.DOMAIN].pop(module.DATA_DISCOVERY_SERVICE)
        result = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        assert result["discovery"] is None
        assert len(hass.data[diagnostics.DOMAIN]) == 1

    asyncio.run(exercise())
