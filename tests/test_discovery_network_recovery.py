"""Discovery recovery when routing or a local network socket changes."""
import asyncio
import errno
import json
import types
from unittest.mock import AsyncMock, patch

from test_sensor_transport import _load_background_discovery


def test_broadcast_reaches_home_assistant_enabled_networks():
    module = _load_background_discovery()

    async def exercise():
        sent = []
        service = module.CozyLifeBackgroundDiscovery(object())
        service._transport = types.SimpleNamespace(sendto=lambda data, address: sent.append((data, address)))
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            return_value={"255.255.255.255", "192.0.2.255"})):
            await service._async_update_broadcast_addresses()
        service._send_broadcasts(1)
        assert {address for _, address in sent} == {
            ("255.255.255.255", 6095), ("192.0.2.255", 6095)}
        assert len(sent) == 2
        assert len({json.loads(data)["sn"] for data, _ in sent}) == 1
        assert all(data.endswith(b"\r\n") for data, _ in sent)

    asyncio.run(exercise())


def test_send_error_does_not_kill_discovery_loop():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        attempts = 0
        sleep_calls = 0

        async def tick(_delay):
            nonlocal sleep_calls
            sleep_calls += 1
            if sleep_calls == 3:
                raise asyncio.CancelledError

        def broadcast(_count):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError(errno.ENETUNREACH, "network down")

        with patch.object(module.asyncio, "sleep", tick), patch.object(
            service, "_send_broadcasts", broadcast), patch.object(
            service, "_async_open_receive_socket", AsyncMock(side_effect=lambda: broadcast(1))
        ), patch.object(service, "_async_update_broadcast_addresses", AsyncMock()):
            try:
                await service._async_broadcast_loop()
            except asyncio.CancelledError:
                pass
        assert attempts == 2

    asyncio.run(exercise())


def test_unreachable_network_does_not_suppress_other_broadcast_targets():
    module = _load_background_discovery()
    service = module.CozyLifeBackgroundDiscovery(object())
    service._broadcast_addresses = {"192.0.2.255", "198.51.100.255"}
    sent = []

    def send(data, address):
        if address[0] == "192.0.2.255":
            raise OSError(errno.ENETUNREACH, "network unavailable")
        sent.append((data, address))

    service._transport = types.SimpleNamespace(sendto=send)
    service._send_broadcasts(1)
    assert len(sent) == 1
    assert sent[0][1] == ("198.51.100.255", 6095)


def test_async_udp_error_reopens_endpoint_and_ignores_retired_errors():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        old = types.SimpleNamespace(close=lambda: closed.append(True), is_closing=lambda: False)
        replacement = types.SimpleNamespace(close=lambda: None, is_closing=lambda: False)
        closed = []
        old_protocol = module._ApkUdpDiscoveryProtocol(service._handle_device)
        replacement_protocol = module._ApkUdpDiscoveryProtocol(service._handle_device)
        service._transport = old
        service._protocol = old_protocol
        service._handle_socket_error(old_protocol, OSError("interface removed"))
        assert service._receive_error

        async def reopen():
            service._transport = replacement
            service._protocol = replacement_protocol
            service._receive_error = False

        ticks = 0
        async def tick(_delay):
            nonlocal ticks
            ticks += 1
            if ticks > 1:
                raise asyncio.CancelledError

        with patch.object(module.asyncio, "sleep", tick), patch.object(
            service, "_async_update_broadcast_addresses", AsyncMock()
        ), patch.object(service, "_async_open_receive_socket", AsyncMock(side_effect=reopen)) as opened:
            try:
                await service._async_broadcast_loop()
            except asyncio.CancelledError:
                pass
        assert closed == [True]
        opened.assert_awaited_once()
        assert service._transport is replacement
        service._handle_socket_error(old_protocol, OSError("late old endpoint failure"))
        assert not service._receive_error

    asyncio.run(exercise())


def test_discovery_startup_socket_failure_is_retried_and_unloads_cleanly():
    module = _load_background_discovery()

    async def exercise():
        created = []

        def create(coro, _name):
            task = asyncio.create_task(coro)
            created.append(task)
            return task

        service = module.CozyLifeBackgroundDiscovery(types.SimpleNamespace(
            async_create_background_task=create))
        ready = asyncio.Event()
        closed = []

        async def open_socket():
            if opened.await_count == 1:
                raise OSError(errno.ENETDOWN, "network down at startup")
            service._transport = types.SimpleNamespace(
                close=lambda: closed.append(True), is_closing=lambda: False)
            ready.set()

        with patch.object(service, "_async_open_receive_socket", AsyncMock(side_effect=open_socket)) as opened, patch.object(
            service, "_async_update_broadcast_addresses", AsyncMock()
        ), patch.object(module, "DISCOVERY_BROADCAST_INTERVAL_SECONDS", 0):
            await service.async_start()
            await asyncio.wait_for(ready.wait(), 1)
            await service.async_stop()
        assert opened.await_count == 2
        assert service._transport is None
        assert service._broadcast_task is None
        assert all(task.done() for task in created)
        assert closed == [True]

    asyncio.run(exercise())


def test_network_selection_is_refreshed_without_duplicate_default_broadcasts():
    module = _load_background_discovery()

    async def exercise():
        service = module.CozyLifeBackgroundDiscovery(object())
        sent = []
        service._transport = types.SimpleNamespace(sendto=lambda data, addr: sent.append(addr))
        with patch.object(module, "async_get_ipv4_broadcast_addresses", AsyncMock(
            side_effect=[{"255.255.255.255", "192.0.2.255"},
                         {"255.255.255.255", "198.51.100.255"}])):
            await service._async_update_broadcast_addresses()
            service._send_broadcasts(1)
            await service._async_update_broadcast_addresses()
            service._send_broadcasts(1)
        assert sent.count(("255.255.255.255", 6095)) == 2
        assert sent.count(("192.0.2.255", 6095)) == 1
        assert sent.count(("198.51.100.255", 6095)) == 1

    asyncio.run(exercise())


def test_transport_log_labels_correlate_without_publishing_local_identity(caplog):
    import logging
    from test_sensor_transport import _load_api
    Device = _load_api()
    first = Device("192.0.2.40")
    first.restore_from_cache("private-device-one", "jOURNt", "00", ["1"])
    other = Device("192.0.2.41")
    other.restore_from_cache("private-device-two", "jOURNt", "00", ["1"])
    assert first.log_context != other.log_context
    before = first.log_context
    first._ip_address = "198.51.100.42"
    after = first.log_context
    assert before.split()[0] == after.split()[0]
    assert before.split()[1] != after.split()[1]
    with caplog.at_level(logging.DEBUG):
        first._raw_logger.debug("Opening persistent CozyLife socket")
        first._logger.debug("Connection failed: TimeoutError")
    assert caplog.text.count(after) == 2
    for private in ("192.0.2.40", "192.0.2.41", "198.51.100.42",
                    "private-device-one", "private-device-two"):
        assert private not in caplog.text
    assert "address=" in caplog.text and "device=" in caplog.text


def test_udp_diagnostic_counts_separate_missing_and_rejected_packets():
    module = _load_background_discovery()
    accepted = []
    protocol = module._ApkUdpDiscoveryProtocol(accepted.append)
    protocol.datagram_received(b"not JSON", ("192.0.2.40", 6095))
    protocol.datagram_received(
        b'{"msg":{"did":"private-device","ip":"192.0.2.40"}}',
        ("192.0.2.41", 6095))
    protocol.datagram_received(
        b'{"msg":{"did":"private-device","ip":"192.0.2.40"}}',
        ("192.0.2.40", 6095))
    assert protocol.datagrams_received == 3
    assert protocol.announcements_accepted == 1
    assert protocol.address_mismatches == 1
    assert len(accepted) == 1
