"""Creates data/usage_events.jsonl: made-up usage of the course assistant.

No real students are involved. The events have the format of
contracts/asyncapi.yaml, so the notebook would also work with real events.
The mess is deliberate, because real event data has it too: repeated events,
topics typed in different ways, and ratings for unknown answers.

Run: python make_usage_data.py
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

random.seed(5107)  # the same data every time
FIRST_DAY = datetime(2026, 10, 26, tzinfo=timezone(timedelta(hours=3)))  # Addis Ababa
DAYS = 56
EXAM_DAY = 30  # the made-up exam everyone studies for

# topic: (share of questions, chance the answer is found, chance a rating is helpful)
TOPICS = {
    "Component design": (30, 0.95, 0.88),
    "Interfaces and contracts": (26, 0.93, 0.84),
    "Reuse and repositories": (14, 0.88, 0.76),
    "Configuration management": (12, 0.90, 0.80),
    "Networks": (18, 0.84, 0.62),
}
# Most questions come in the evening
HOURS = [1, 0, 0, 0, 0, 0, 1, 2, 4, 5, 6, 5, 3, 4, 5, 6, 6, 5, 7, 10, 13, 13, 9, 4]
MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen2.5:7b"]


def new_id() -> str:
    return str(UUID(int=random.getrandbits(128), version=4))


def event(kind: str, when: datetime, data: dict) -> dict:
    return {
        "event_id": new_id(),
        "type": kind,
        "occurred_at": when.astimezone(timezone.utc).isoformat(),
        "data": data,
    }


def questions_on(day: int) -> int:
    """More questions on weekdays, and many more just before the exam."""
    weekday = (FIRST_DAY + timedelta(days=day)).weekday()
    average = 9 if weekday < 5 else 5
    days_left = EXAM_DAY - day
    if 0 <= days_left <= 7:
        average += 30 - 3.5 * days_left
    return max(0, round(random.gauss(average, 2.5)))


def typed_differently(topic: str) -> str:
    return random.choice([topic] * 8 + [topic.lower(), f" {topic} ", topic.upper()])


def make_events() -> list[dict]:
    events = []
    names, shares = list(TOPICS), [values[0] for values in TOPICS.values()]
    for day in range(DAYS):
        for _ in range(questions_on(day)):
            when = FIRST_DAY + timedelta(
                days=day,
                hours=random.choices(range(24), HOURS)[0],
                seconds=random.randrange(3600),
            )
            topic = random.choices(names, shares)[0]
            _, chance_found, chance_helpful = TOPICS[topic]
            uses_tool = random.random() < 0.16
            found = uses_tool or random.random() < chance_found
            tools = random.choices(["get_events", "list_files"], [75, 25]) if uses_tool else []
            answer_id = new_id()
            data = {
                "answer_id": answer_id,
                # Like the real system: a topic only if a page was cited
                "topic": typed_differently(topic) if found and not uses_tool else None,
                "found": found,
                "tools_used": tools,
                "model": random.choices(MODELS, [82, 14, 4])[0],
                "retriever": "qdrant",
            }
            events.append(event("question.answered", when, data))
            if random.random() < 0.45:
                helpful = random.random() < (chance_helpful if found else 0.12)
                rating = "helpful" if helpful else "not_helpful"
                later = when + timedelta(seconds=random.randrange(10, 300))
                data = {"answer_id": answer_id, "rating": rating}
                events.append(event("answer.rated", later, data))
    events += random.sample(events, len(events) * 3 // 100)  # delivered twice
    for _ in range(4):  # the question event was lost
        data = {"answer_id": new_id(), "rating": "helpful"}
        events.append(event("answer.rated", FIRST_DAY + timedelta(days=10), data))
    return sorted(events, key=lambda item: item["occurred_at"])


if __name__ == "__main__":
    target = Path(__file__).with_name("data") / "usage_events.jsonl"
    lines = [json.dumps(item) for item in make_events()]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(lines)} events to {target}")
