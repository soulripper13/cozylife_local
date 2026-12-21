"""Symphony panel scene format, response matching and ordered local writes."""

import asyncio
import json
from unittest.mock import AsyncMock, call

import pytest
from test_light_profiles import make_light
from test_sensor_transport import _load_api


def test_scene_ids_default_colors_and_modes():
    light = make_light("SMyw4R")
    p = light._profile
    assert len(light.effect_list) == 151
    assert not p.palette and not p.indexes and not p.modes
    assert p.fields == {"2", "4", "7", "8"}
    assert p.command("Sunrise", {}) == {
        "1": 1,
        "2": 1,
        "4": 700,
        "8": 500,
        "7": "0100DE03D8FFFF00E103D0FFFF00F103D4FFFF00CC03CDFFFF001E03B5FFFF",
    }
    assert p.current({"2": 1, "7": "10"}) == "Rainbow"
    assert p.current({"2": 1, "7": 16}) == "Rainbow"
    assert p.current({"2": 1, "7": "97"}) == "DIY Chase"
    for invalid in (0, 152, True, "98", "ZZ", "10xyz", None):
        assert p.current({"2": 1, "7": invalid}) is None
    assert p.current({"2": 0, "7": "10"}) is None
    assert p.command("DIY Chase", {"7": "01000003e8ffff"})["7"] == "97000003E8FFFF"
    assert (
        p.command("DIY Chase", {})["7"]
        == "9700AF02C4FFFF00E00305FFFF01140298FFFF01530268FFFF"
    )


@pytest.mark.parametrize("success", [True, False])
def test_scene_entity_and_partial_failure(success):
    light = make_light("SMyw4R", {"8": 735, "2": 0})
    c = light.coordinator
    c.device.async_set_symphony_scene = AsyncMock(return_value=success)
    asyncio.run(light.async_turn_on(effect="Rainbow", brightness=128))
    c.device.async_set_state.assert_not_called()
    c.device.async_set_symphony_scene.assert_awaited_once_with(
        {"1": 1, "2": 1, "7": "10", "8": 740, "4": 500}
    )
    assert light.effect == ("Rainbow" if success else None)
    assert c.async_update_listeners.call_count == int(success)


@pytest.mark.parametrize("reject", [None, 7, 8, 4])
def test_real_socket_ack_order_and_no_replay(monkeypatch, reject):
    async def exercise():
        device = _load_api()("127.0.0.1")
        device._pid = "SMyw4R"
        seen = []

        async def handler(reader, writer):
            try:
                while raw := await reader.readline():
                    req = json.loads(raw)
                    assert raw.endswith(b"\r\n") and req["cmd"] == 3
                    (key,) = req["msg"]["attr"]
                    seen.append(req["msg"]["data"])
                    ack = {"cmd": 3, "res": int(key == reject), "msg": {"attr": [key]}}
                    if key != 8:
                        ack["sn"] = int(req["sn"])
                    stale = dict(ack, sn="old", res=1)
                    writer.write((json.dumps(stale) + "\r\n").encode())
                    writer.write(b'{"cmd":2,"res":0,"msg":{"attr":[8]}}\r\n')
                    writer.write((json.dumps(ack) + "\r\n").encode())
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        monkeypatch.setitem(
            device._connect.__func__.__globals__,
            "COZYLIFE_PORT",
            server.sockets[0].getsockname()[1],
        )
        async with server:
            try:
                ok = await device.async_set_symphony_scene(
                    {"7": "10", "8": 500, "4": 700}
                )
                assert ok == (reject is None)
                assert (
                    seen
                    == [{"7": "10"}, {"8": 500}, {"4": 700}][
                        : {7: 1, 8: 2}.get(reject, 3)
                    ]
                )
                assert not device._pending_responses and device._scene_request is None
            finally:
                await device.async_close()

    asyncio.run(exercise())


def test_scene_sequence_then_off_and_other_device_guard():
    async def exercise():
        device = _load_api()("127.0.0.1")
        device._send_receive = AsyncMock(return_value={})
        state = {"7": "10", "8": 500, "4": 0, "1": 0}
        assert not await device.async_set_symphony_scene(state)
        device._pid = "SMyw4R"
        assert await device.async_set_symphony_scene(state)
        assert device._send_receive.await_args_list == [
            call(3, {"7": "10"}),
            call(3, {"8": 500}),
            call(3, {"1": 0}),
        ]

    asyncio.run(exercise())


def test_unload_invalidates_inflight_and_queued_commands():
    async def exercise():
        device = _load_api()("127.0.0.1")
        device._pid = "SMyw4R"
        started = asyncio.Event()
        release = asyncio.Event()

        async def delayed_ack(cmd, payload):
            started.set()
            await release.wait()
            return {}

        device._send_receive = AsyncMock(side_effect=delayed_ack)
        device._async_send = AsyncMock(return_value=True)
        state = {"7": "10", "8": 500, "4": 700}
        first = asyncio.create_task(device.async_set_symphony_scene(state))
        await started.wait()
        queued = asyncio.create_task(device.async_set_symphony_scene(state))
        power = asyncio.create_task(device.async_set_state({"1": 0}))
        await asyncio.sleep(0)
        await device.async_close()
        release.set()
        assert await asyncio.gather(first, queued, power) == [False, False, False]
        device._send_receive.assert_awaited_once_with(3, {"7": "10"})
        device._async_send.assert_not_awaited()

    asyncio.run(exercise())
