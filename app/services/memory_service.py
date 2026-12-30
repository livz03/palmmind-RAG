import json

from redis import Redis

from app.core.config import Settings


class RedisChatMemory:
    """Redis-backed bounded chat history and temporary booking state."""

    def __init__(self, settings: Settings) -> None:
        self.client = Redis.from_url(settings.redis_url, decode_responses=True)
        self.ttl_seconds = settings.redis_chat_ttl_seconds
        self.max_messages = settings.chat_history_max_messages

    @staticmethod
    def _history_key(session_id: str) -> str:
        return f"palmmind:chat:{session_id}:history"

    @staticmethod
    def _booking_key(session_id: str) -> str:
        return f"palmmind:chat:{session_id}:pending_booking"

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        raw_messages = self.client.lrange(self._history_key(session_id), -self.max_messages, -1)
        history: list[dict[str, str]] = []
        for raw_message in raw_messages:
            try:
                parsed = json.loads(raw_message)
                if parsed.get("role") in {"user", "assistant"} and isinstance(
                    parsed.get("content"), str
                ):
                    history.append(parsed)
            except (json.JSONDecodeError, AttributeError):
                continue
        return history

    def append_turn(self, session_id: str, user_message: str, assistant_message: str) -> None:
        key = self._history_key(session_id)
        self.client.rpush(
            key,
            json.dumps({"role": "user", "content": user_message}),
            json.dumps({"role": "assistant", "content": assistant_message}),
        )
        self.client.ltrim(key, -self.max_messages, -1)
        self.client.expire(key, self.ttl_seconds)

    def get_pending_booking(self, session_id: str) -> dict[str, str | None] | None:
        value = self.client.get(self._booking_key(session_id))
        if value is None:
            return None
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None

    def save_pending_booking(self, session_id: str, fields: dict[str, str | None]) -> None:
        self.client.set(
            self._booking_key(session_id),
            json.dumps(fields),
            ex=self.ttl_seconds,
        )

    def clear_pending_booking(self, session_id: str) -> None:
        self.client.delete(self._booking_key(session_id))

    def health_check(self) -> bool:
        return bool(self.client.ping())
