"""Isolated simulator broker and synchronized MQTT observation."""

import asyncio
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Condition, Event, Thread
from time import monotonic, perf_counter_ns, sleep, time_ns

from gateway.bridge import BrokerSettings, MqttLink
from shared.coreiot import Publication, json_object


@dataclass(frozen=True)
class Observation:
    topic: str
    body: dict
    monotonic_ns: int
    wall_ns: int


class Observations:
    def __init__(self):
        self.events = []
        self.changed = Condition()

    def append(self, stage, topic, body, tick, wall):
        with self.changed:
            self.events.append((stage, Observation(topic, body, tick, wall)))
            self.changed.notify_all()

    def matching(self, stage, predicate=lambda event: True):
        with self.changed:
            return [event for name, event in self.events if name == stage and predicate(event)]

    def wait(self, stage, predicate, timeout):
        end = monotonic() + timeout
        with self.changed:
            while True:
                matches = self.matching(stage, predicate)
                if matches:
                    return matches[0]
                remaining = end - monotonic()
                if remaining <= 0:
                    return None
                self.changed.wait(remaining)


@contextmanager
def worker(run):
    stopped = Event()
    outcome = Future()

    def work():
        try:
            run(stopped)
        except Exception as error:
            outcome.set_exception(error)
        else:
            outcome.set_result(None)

    thread = Thread(target=work, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join(8)
        if thread.is_alive():
            raise RuntimeError("Benchmark worker did not shut down")
        outcome.result()


@contextmanager
def loopback_broker():
    from amqtt.broker import Broker

    port = Future()

    async def serve(stop):
        broker = Broker({
            "listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:0"}},
            "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
        })
        await broker.start()
        try:
            # aMQTT 0.11.3 keeps the bound asyncio server here.
            port.set_result(broker._servers["default"].instance.sockets[0].getsockname()[1])
            while not stop.is_set():
                await asyncio.sleep(0.025)
        finally:
            await broker.shutdown()

    def run(stop):
        try:
            asyncio.run(serve(stop))
        except Exception as error:
            if not port.done():
                port.set_exception(error)
            raise

    with worker(run):
        yield BrokerSettings("127.0.0.1", port.result(timeout=5))


def wait_ready(*links, timeout):
    deadline = monotonic() + timeout
    while not all(link.ready for link in links):
        if monotonic() >= deadline:
            raise RuntimeError("MQTT connection or subscription did not become ready")
        sleep(0.01)


@contextmanager
def peer(settings, topics, on_message, timeout):
    def receive(message):
        tick, wall = perf_counter_ns(), time_ns()
        if message.retain:
            return
        try:
            body = json_object(message.payload)
        except ValueError:
            return
        on_message(Observation(message.topic, body, tick, wall))

    link = MqttLink("Benchmark peer", settings, topics, receive)

    def run(stop):
        try:
            while not stop.is_set():
                link.pump()
                # Reconnect backoff in MqttLink can return without doing any I/O.
                sleep(0.001)
        finally:
            link.close()

    with worker(run):
        wait_ready(link, timeout=timeout)
        yield link


def publish(link, topic, payload, qos=1):
    return link.publish(Publication(topic, payload), qos=qos)
