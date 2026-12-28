"""Retain evidence for disconnected local TCP sessions and setup retries."""
import asyncio
import ast
import importlib
import json
import socket
import struct
import sys
import types
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest

from test_sensor_transport import COMPONENT_DIR, _load_api, _load_background_discovery


@pytest.mark.parametrize("reset", [False, True])
def test_reader_records_peer_close_before_first_frame(reset):
    Device = _load_api()

    async def exercise():
        tasks = []

        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            await reader.readline()
            if reset:
                writer.get_extra_info("socket").setsockopt(
                    socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionError:
                pass

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1", timeout=0.3)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT",
                       server.sockets[0].getsockname()[1]):
                assert await device._send_receive(0, {}) is None
                await asyncio.wait_for(device._reader_task, 1)
            assert not device.is_connected
            assert device.last_frame_received_at is None
            assert device.last_transport_error == (
                "ConnectionResetError" if reset else "EOFError")
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_setup_retry_diagnostics_retain_discarded_connect_failure():
    Device = _load_api()
    bg = _load_background_discovery()
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules.pop("cozylife_local.diagnostics", None)
    diagnostics = importlib.import_module("cozylife_local.diagnostics")

    class NotReady(Exception):
        pass

    tree = ast.parse((COMPONENT_DIR / "__init__.py").read_text())
    functions = [node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                 and node.name in {"_async_load_entry", "_async_setup_device_entry"}]
    module = ast.Module(body=[
        ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
        *functions], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = dict(
        DOMAIN=diagnostics.DOMAIN, DATA_DISCOVERY_SERVICE=bg.DATA_DISCOVERY_SERVICE,
        DISCOVERY_CONTROLLER_ENTRY_TYPE="discovery_controller",
        ConfigEntryNotReady=NotReady, CozyLifeDevice=Device,
        async_load_model_catalog=AsyncMock(), _LOGGER=Mock(),
        _remove_debug_entry=Mock(), DATA_SETUP_FAILURES="setup_failures",
        time=time)
    exec(compile(module, "actual-entry-setup", "exec"), namespace)

    async def exercise():
        service = types.SimpleNamespace(is_running=True,
            get_diagnostic_data=lambda _ip, **_kwargs: {"running": True},
            unregister_address=Mock())
        hass = types.SimpleNamespace(data={diagnostics.DOMAIN: {
            bg.DATA_DISCOVERY_SERVICE: service}})
        entry = types.SimpleNamespace(entry_id="failed-entry",
            data={"ip_address": "192.0.2.42"}, state=types.SimpleNamespace(value="setup_retry"))

        async def refuse(*_args, **_kwargs):
            raise ConnectionRefusedError("test peer refused")

        with patch("asyncio.open_connection", refuse):
            with pytest.raises(NotReady):
                await namespace["_async_load_entry"](hass, entry)
        assert entry.entry_id not in hass.data[diagnostics.DOMAIN]
        result = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        assert result["transport"]["last_error"] == "ConnectionRefusedError"

    asyncio.run(exercise())


def test_cached_powered_start_requests_state_without_udp_or_entity_listener():
    from test_sensor_transport import _load_coordinator
    Coordinator = _load_coordinator()

    async def exercise():
        tasks = []
        def create(coro, _name):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task
        c = object.__new__(Coordinator)
        c._closed = c._uses_sensor_polling = False
        c._initial_refresh_task = None
        c.hass = types.SimpleNamespace(async_create_background_task=create)
        c.async_request_refresh = AsyncMock()
        await c.async_start_discovery()
        await c.async_start_discovery()
        await asyncio.gather(*tasks)
        c.async_request_refresh.assert_awaited_once()
        assert len(tasks) == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("operation", ["control", "identity", "properties"])
def test_write_failures_record_safe_stage_without_replaying_control(operation):
    Device = _load_api()

    class Writer:
        closed = False
        writes = 0
        def is_closing(self):
            return self.closed
        def write(self, _data):
            self.writes += 1
        async def drain(self):
            raise TimeoutError("private endpoint 192.0.2.42 secret-state=123")
        def close(self):
            self.closed = True

    async def exercise():
        device = Device("192.0.2.42")
        writer = Writer()
        device._writer = writer
        if operation == "control":
            assert not await device.async_set_state({"1": 1})
        elif operation == "identity":
            assert await device._send_receive(0, {}) is None
        else:
            assert not await device.async_request_properties()
        snapshot = device.get_transport_diagnostics()
        assert snapshot["last_error"] == "TimeoutError"
        assert snapshot["last_error_stage"] == "write"
        assert snapshot["last_error_at"] is not None
        assert writer.writes == 1
        assert not device.is_connected
        serialized = json.dumps(snapshot)
        assert "192.0.2.42" not in serialized
        assert "secret-state" not in serialized
        await device.async_close()

    asyncio.run(exercise())


def test_response_timeout_is_retained_and_next_identity_query_recovers():
    Device = _load_api()

    async def exercise():
        connections = 0
        tasks = []

        async def peer(reader, writer):
            nonlocal connections
            connections += 1
            number = connections
            tasks.append(asyncio.current_task())
            try:
                request = json.loads(await reader.readline())
                if number > 1:
                    writer.write((json.dumps({
                        "sn": request["sn"], "cmd": 0, "res": 0,
                        "msg": {"did": "test-device", "pid": "test-pid", "dtp": "00"}
                    }) + "\r\n").encode())
                    await writer.drain()
                await reader.read()
            finally:
                writer.close()

        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1", timeout=0.1)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT",
                       server.sockets[0].getsockname()[1]):
                assert await device._send_receive(0, {}) is None
                snapshot = device.get_transport_diagnostics()
                assert snapshot["last_error"] == "TimeoutError"
                assert snapshot["last_error_stage"] == "response"
                assert snapshot["connection_attempts"] == 1
                assert snapshot["last_connection_attempt_at"] is not None
                device.set_timeout(1)
                assert (await device._send_receive(0, {}))["did"] == "test-device"
                assert device.last_transport_error is None
                assert device.get_transport_diagnostics()["connection_attempts"] == 2
                assert device.last_frame_received_at is not None
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_old_reader_failure_cannot_poison_replacement_diagnostics():
    Device = _load_api()

    async def exercise():
        started = asyncio.Event()
        fail = asyncio.Event()
        class Reader:
            async def readline(self):
                started.set()
                await fail.wait()
                raise ConnectionResetError("old session ended")
        class Writer:
            closed = False
            def is_closing(self):
                return self.closed
            def close(self):
                self.closed = True
        device = Device("192.0.2.42")
        old_reader, old_writer = Reader(), Writer()
        device._reader, device._writer = old_reader, old_writer
        task = asyncio.create_task(device._read_frames(old_reader, old_writer))
        await started.wait()
        new_writer = Writer()
        device._reader, device._writer = object(), new_writer
        fail.set()
        await task
        assert device.is_connected
        assert device.last_transport_error is None
        assert not new_writer.closed
        await device.async_close()

    asyncio.run(exercise())


def test_initial_refresh_is_cancelled_on_unload():
    from test_sensor_transport import _load_coordinator
    Coordinator = _load_coordinator()

    async def exercise():
        started = asyncio.Event()
        cancelled = asyncio.Event()
        async def refresh():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        c = object.__new__(Coordinator)
        c._closed = c._uses_sensor_polling = False
        c._initial_refresh_task = None
        c._sensor_status_task = c._identity_refresh_task = None
        c._powered_followup_task = c._address_task = None
        c.hass = types.SimpleNamespace(
            async_create_background_task=lambda coro, _name: asyncio.create_task(coro))
        c.device = types.SimpleNamespace(async_close=AsyncMock())
        c.async_request_refresh = refresh
        await c.async_start_discovery()
        await started.wait()
        await c.async_close()
        assert cancelled.is_set()
        assert c._initial_refresh_task is None
        c.device.async_close.assert_awaited_once()
        await c.async_start_discovery()
        assert c._initial_refresh_task is None

    asyncio.run(exercise())


def test_missing_coordinator_is_distinct_from_a_healthy_transport():
    _load_background_discovery()
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules.pop("cozylife_local.diagnostics", None)
    module = importlib.import_module("cozylife_local.diagnostics")

    async def exercise():
        hass = types.SimpleNamespace(data={module.DOMAIN: {}})
        entry = types.SimpleNamespace(entry_id="missing",
            data={"device_id": "private-id", "ip_address": "192.0.2.42"},
            state=types.SimpleNamespace(value="setup_retry"))
        result = await module.async_get_config_entry_diagnostics(hass, entry)
        assert result["transport_source"] == "not_loaded"
        assert not result["coordinator_available"]
        assert result["setup_state"] == "setup_retry"
        assert "192.0.2.42" not in json.dumps(result)
        assert "private-id" not in json.dumps(result)

    asyncio.run(exercise())


def test_oversized_frame_does_not_leave_unobserved_reader_exception():
    Device = _load_api()

    async def exercise():
        tasks = []
        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            await reader.readline()
            writer.write(b"x" * 70000 + b"\r\n")
            try:
                await writer.drain()
                await reader.read()
            except ConnectionError:
                pass
            finally:
                writer.close()
        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1", timeout=1)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT",
                       server.sockets[0].getsockname()[1]):
                assert await device._send_receive(0, {}) is None
                await asyncio.wait_for(device._reader_task, 1)
                assert device.last_transport_error == "ValueError"
                assert device.get_transport_diagnostics()["last_error_stage"] == "read"
            await device.async_close()
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_cached_setup_reads_real_tcp_before_any_udp_or_entity_subscription():
    from test_sensor_transport import _load_coordinator
    Device = _load_api()
    Coordinator = _load_coordinator()
    tree = ast.parse((COMPONENT_DIR / "__init__.py").read_text())
    setup = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)
                 and n.name == "_async_setup_device_entry")
    scope = {"DOMAIN": "cozylife_local", "PLATFORMS": [], "_LOGGER": Mock(),
             "_async_remove_obsolete_schedule_entities": Mock()}

    async def exercise():
        tasks, peers, writers, coordinators = [], [], [], []
        reported = asyncio.Event()
        device = Device("127.0.0.1", timeout=1)
        async def peer(reader, writer):
            peers.append(asyncio.current_task())
            writers.append(writer)
            try:
                while raw := await reader.readline():
                    assert json.loads(raw)["cmd"] == 2
                    state = {dpid: 0 for dpid in device.dpid}
                    state["1"] = 1
                    writer.write((json.dumps({"cmd": 2, "res": 0,
                        "msg": {"data": state}}) + "\r\n").encode())
                    await writer.drain()
            except ConnectionError:
                pass
            finally:
                writer.close()

        def create(coro, _name):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task

        def coordinator_factory(hass, device, entry):
            c = Coordinator(hass, device, entry)
            publish = c.async_set_updated_data
            def report(data):
                publish(data)
                reported.set()
            async def refresh():
                try:
                    await c._async_get_local_state()
                except RuntimeError as err:
                    assert str(err) == "No recent CozyLife device state"
            c.async_request_refresh = refresh
            c.async_set_updated_data = report
            coordinators.append(c)
            return c

        scope["CozyLifeCoordinator"] = coordinator_factory
        exec(compile(ast.Module(body=[setup], type_ignores=[]), "cached-setup", "exec"), scope)
        hass = types.SimpleNamespace(data={"cozylife_local": {}},
            async_create_background_task=create,
            config_entries=types.SimpleNamespace(async_forward_entry_setups=AsyncMock()))
        entry = types.SimpleNamespace(entry_id="cached", options={}, data={
            "ip_address": "127.0.0.1", "device_id": "test-powered",
            "pid": "h38t1p", "device_type_code": "00", "dpids": ["1"]})
        # Register the callback but never invoke it. No platform adds a listener.
        discovery = types.SimpleNamespace(register_device=Mock())
        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT",
                       server.sockets[0].getsockname()[1]):
                assert await scope["_async_setup_device_entry"](hass, entry, device, discovery)
                await asyncio.wait_for(reported.wait(), 1)
                await asyncio.gather(*tasks)
            c = coordinators[0]
            assert c.last_update_success
            assert c.data["1"] == 1
            assert device.last_frame_received_at is not None
            assert device.get_transport_diagnostics()["connection_attempts"] == 1
            assert len(tasks) == 1
        finally:
            for c in coordinators:
                await c.async_close()
            await device.async_close()
            server.close()
            await server.wait_closed()
            for writer in writers:
                writer.close()
            await asyncio.gather(*peers)

    asyncio.run(exercise())


def test_peer_eof_after_valid_state_does_not_discard_state_or_force_unavailable():
    from test_sensor_transport import _load_coordinator
    Device = _load_api()
    Coordinator = _load_coordinator()

    async def exercise():
        tasks = []
        async def peer(reader, writer):
            tasks.append(asyncio.current_task())
            await reader.readline()
            writer.write(b'{"cmd":2,"res":0,"msg":{"data":{"1":1,"29":2300}}}\r\n')
            await writer.drain()
            writer.close()
        server = await asyncio.start_server(peer, "127.0.0.1", 0)
        device = Device("127.0.0.1", timeout=1)
        c = object.__new__(Coordinator)
        c.device = device
        c._uses_sensor_polling = False
        c._powered_report_count = 0
        c.data = {}
        c.last_update_success = False
        c.classification = types.SimpleNamespace(
            is_environment_sensor=False, is_light=False,
            supports_switch_entities=False, supports_plug_metering=False)
        device.set_message_listener(c._async_handle_device_message)
        try:
            with patch("cozylife_local.cozylife_api.COZYLIFE_PORT",
                       server.sockets[0].getsockname()[1]):
                await device.async_request_properties()
                await asyncio.wait_for(device._reader_task, 1)
            assert c.last_update_success
            assert c.data == {"1": 1, "29": 2300}
            assert not device.is_connected
            assert device.last_transport_error == "EOFError"
            assert device.last_frame_received_at is not None
        finally:
            await device.async_close()
            server.close()
            await server.wait_closed()
            await asyncio.gather(*tasks)

    asyncio.run(exercise())


def test_immediate_reader_eof_is_not_erased_by_eager_task_start():
    Device = _load_api()

    async def exercise():
        class Writer:
            def is_closing(self):
                return False
            def close(self):
                pass
        reader = asyncio.StreamReader()
        reader.feed_eof()
        async def connected(*_args, **_kwargs):
            return reader, Writer()
        device = Device("192.0.2.42")
        loop = asyncio.get_running_loop()
        previous = loop.get_task_factory()
        loop.set_task_factory(asyncio.eager_task_factory)
        try:
            with patch("asyncio.open_connection", connected):
                assert await device._send_receive(0, {}) is None
            assert not device.is_connected
            assert device.last_frame_received_at is None
            assert device.last_transport_error == "EOFError"
        finally:
            await device.async_close()
            loop.set_task_factory(previous)

    asyncio.run(exercise())


def test_controller_diagnostics_do_not_claim_a_failed_device_connection():
    bg = _load_background_discovery()
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules.pop("cozylife_local.diagnostics", None)
    module = importlib.import_module("cozylife_local.diagnostics")

    async def exercise():
        service = bg.CozyLifeBackgroundDiscovery(object())
        hass = types.SimpleNamespace(data={module.DOMAIN: {bg.DATA_DISCOVERY_SERVICE: service}})
        entry = types.SimpleNamespace(entry_id="controller", data={
            "entry_type": module.DISCOVERY_CONTROLLER_ENTRY_TYPE},
            state=types.SimpleNamespace(value="loaded"))
        result = await module.async_get_config_entry_diagnostics(hass, entry)
        assert result["transport_source"] == "discovery_controller"
        assert not result["device_transport_expected"]
        assert result["transport"] is None
        assert result["setup_state"] == "loaded"

    asyncio.run(exercise())


def test_global_udp_activity_does_not_claim_the_failed_device_announced():
    bg = _load_background_discovery()

    async def exercise():
        tasks = []
        def create(coro):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task
        service = bg.CozyLifeBackgroundDiscovery(types.SimpleNamespace(async_create_task=create))
        service.register_device("healthy-device", "healthy-entry", AsyncMock())
        service.register_device("failed-device", "failed-entry", AsyncMock())
        protocol = bg._ApkUdpDiscoveryProtocol(service._handle_device)
        protocol.datagram_received(
            b'{"cmd":0,"msg":{"did":"healthy-device","ip":"192.0.2.41"}}',
            ("192.0.2.41", 6095))
        await asyncio.gather(*tasks)
        evidence = service.get_diagnostic_data("192.0.2.42", device_id="failed-device")
        assert evidence["accepted_announcements"] == 1
        assert evidence["device_announcement"]["received"] is False
        protocol.datagram_received(
            b'{"cmd":0,"msg":{"did":"failed-device","ip":"192.0.2.43"}}',
            ("192.0.2.43", 6095))
        await asyncio.gather(*tasks)
        evidence = service.get_diagnostic_data("192.0.2.42", device_id="failed-device")
        assert evidence["device_announcement"]["received"] is True
        assert evidence["device_announcement"]["matches_configured_address"] is False
        assert evidence["device_announcement"]["age_seconds"] >= 0
        serialized = json.dumps(evidence)
        assert "192.0.2." not in serialized
        assert "failed-device" not in serialized
        assert "healthy-device" not in serialized

    asyncio.run(exercise())


def test_candidate_probe_errors_are_visible_without_poisoning_saved_transport():
    Device = _load_api()

    async def exercise():
        device = Device("192.0.2.41")
        device.restore_from_cache("private-id", "h38t1p", "00", ["1"])
        async def refuse(*_args, **_kwargs):
            raise ConnectionRefusedError("private endpoint 192.0.2.42")
        with patch("asyncio.open_connection", refuse):
            assert not await device.async_update_ip_address("192.0.2.42")
        evidence = device.get_transport_diagnostics()
        assert device.ip_address == "192.0.2.41"
        assert evidence["last_error"] is None  # The saved target was not dialed.
        assert evidence["connection_attempts"] == 0
        probe = evidence["address_verification"]
        assert probe["last_error"] == "ConnectionRefusedError"
        assert probe["last_error_stage"] == "connect"
        assert probe["attempts"] == 1 and not probe["pending"]
        assert "192.0.2." not in json.dumps(evidence)
        assert "private-id" not in json.dumps(evidence)
        await device.async_close()

    asyncio.run(exercise())


def test_removing_entry_clears_only_its_setup_snapshot():
    source = ast.parse((COMPONENT_DIR / "__init__.py").read_text())
    remove = next(n for n in source.body if isinstance(n, ast.AsyncFunctionDef)
                  and n.name == "async_remove_entry")
    remove.returns = None
    for arg in remove.args.args:
        arg.annotation = None
    scope = {"DOMAIN": "cozylife_local", "DATA_SETUP_FAILURES": "setup_failures"}
    exec(compile(ast.Module(body=[remove], type_ignores=[]), "remove-entry", "exec"), scope)

    async def exercise():
        snapshots = {"removed": {"last_error": "EOFError"}, "other": {"last_error": "TimeoutError"}}
        hass = types.SimpleNamespace(data={"cozylife_local": {"setup_failures": snapshots}})
        await scope["async_remove_entry"](hass, types.SimpleNamespace(entry_id="removed"))
        assert snapshots == {"other": {"last_error": "TimeoutError"}}

    asyncio.run(exercise())


def test_successful_retry_clears_previous_setup_failure_snapshot():
    Device = _load_api()
    source = ast.parse((COMPONENT_DIR / "__init__.py").read_text())
    setup = next(n for n in source.body if isinstance(n, ast.AsyncFunctionDef)
                 and n.name == "_async_load_entry")
    setup.returns = None
    for arg in setup.args.args:
        arg.annotation = None
    device = Device("192.0.2.42")
    scope = {
        "DOMAIN": "cozylife_local", "DATA_DISCOVERY_SERVICE": "discovery",
        "DATA_SETUP_FAILURES": "setup_failures",
        "DISCOVERY_CONTROLLER_ENTRY_TYPE": "discovery_controller",
        "async_load_model_catalog": AsyncMock(),
        "CozyLifeDevice": lambda _ip: device,
        "_async_setup_device_entry": AsyncMock(return_value=True),
        "_register_legacy_options_listener": Mock(),
    }
    exec(compile(ast.Module(body=[setup], type_ignores=[]), "setup-success", "exec"), scope)

    async def exercise():
        failures = {"entry": {"error_type": "ConfigEntryNotReady"}}
        hass = types.SimpleNamespace(data={"cozylife_local": {
            "discovery": types.SimpleNamespace(is_running=True), "setup_failures": failures}})
        entry = types.SimpleNamespace(entry_id="entry", data={"ip_address": "192.0.2.42"})
        assert await scope["_async_load_entry"](hass, entry)
        assert failures == {}
        await device.async_close()

    asyncio.run(exercise())
