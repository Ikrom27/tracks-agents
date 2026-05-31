"""Обёртка над RabbitMQ (Pub/Sub через topic exchange)."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Optional

import pika
from pika.adapters.blocking_connection import BlockingChannel

from common.config import settings


class MessageBroker:
    """Клиент брокера сообщений для агентов и сервисов."""

    def __init__(self, retries: int = 15, retry_delay: float = 2.0) -> None:
        cfg = settings()["rabbitmq"]
        self.exchange = cfg["exchange"]
        credentials = pika.PlainCredentials(cfg["user"], cfg["password"])
        params = pika.ConnectionParameters(
            host=cfg["host"],
            port=cfg["port"],
            credentials=credentials,
            heartbeat=600,
            blocked_connection_timeout=300,
        )
        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                self.connection = pika.BlockingConnection(params)
                break
            except (pika.exceptions.AMQPConnectionError, pika.exceptions.IncompatibleProtocolError) as exc:
                last_err = exc
                if attempt < retries:
                    time.sleep(retry_delay)
                else:
                    raise
        else:
            raise last_err  # type: ignore[misc]

        self.channel: BlockingChannel = self.connection.channel()
        self.channel.exchange_declare(
            exchange=self.exchange, exchange_type="topic", durable=False
        )
        self._consumer_tag: Optional[str] = None

    def publish(self, routing_key: str, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.channel.basic_publish(
            exchange=self.exchange,
            routing_key=routing_key,
            body=body,
            properties=pika.BasicProperties(content_type="application/json"),
        )

    def subscribe(
        self,
        routing_keys: list[str],
        callback: Callable[[str, dict[str, Any]], None],
        queue_name: str = "",
    ) -> str:
        # auto_delete: очередь удаляется при отключении consumer — без конфликтов при перезапуске
        if queue_name:
            result = self.channel.queue_declare(
                queue=queue_name, exclusive=False, durable=False, auto_delete=True
            )
        else:
            result = self.channel.queue_declare(queue="", exclusive=True, auto_delete=True)
        queue = result.method.queue
        for key in routing_keys:
            self.channel.queue_bind(
                exchange=self.exchange, queue=queue, routing_key=key
            )

        def _on_message(ch, method, _props, body: bytes) -> None:
            try:
                data = json.loads(body.decode("utf-8"))
            except json.JSONDecodeError:
                ch.basic_ack(method.delivery_tag)
                return
            callback(method.routing_key, data)
            ch.basic_ack(method.delivery_tag)

        self._consumer_tag = self.channel.basic_consume(
            queue=queue, on_message_callback=_on_message, auto_ack=False
        )
        return queue

    def start_consuming(self) -> None:
        self.channel.start_consuming()

    def stop_consuming(self) -> None:
        if self._consumer_tag:
            self.channel.basic_cancel(self._consumer_tag)
        self.channel.stop_consuming()

    def process_data_events(self, time_limit: float = 0) -> None:
        self.connection.process_data_events(time_limit=time_limit)

    def close(self) -> None:
        if self.connection.is_open:
            self.connection.close()


class AsyncConsumer:
    """Фоновый потребитель сообщений в отдельном потоке."""

    def __init__(
        self,
        routing_keys: list[str],
        callback: Callable[[str, dict[str, Any]], None],
        queue_name: str = "",
    ) -> None:
        self._broker = MessageBroker()
        self._broker.subscribe(routing_keys, callback, queue_name)
        self._thread = threading.Thread(target=self._broker.start_consuming, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._broker.stop_consuming()
        self._broker.close()
