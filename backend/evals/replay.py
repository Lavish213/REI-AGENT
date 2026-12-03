from __future__ import annotations

import asyncio
import os


def split_turns(transcript: str) -> list[tuple[str, str]]:
    from backend.evals.scenarios import _sides
    return _sides(transcript)


def seller_turn_indexes(turns: list[tuple[str, str]]) -> list[int]:
    return [index for index, (speaker, _) in enumerate(turns) if speaker == "seller"]


def build_replay_messages(transcript: str, seller_turn: int, new_line: str) -> list[dict]:
    turns = split_turns(transcript)
    sellers = seller_turn_indexes(turns)
    if not 0 <= seller_turn < len(sellers):
        raise ValueError("Seller turn out of range")
    if not new_line.strip():
        raise ValueError("Replacement line is empty")
    cut = sellers[seller_turn]
    kept = turns[:cut] + [("seller", new_line.strip())]
    messages = []
    for speaker, text in kept:
        role = "assistant" if speaker == "sophia" else "user"
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += " " + text
        else:
            messages.append({"role": role, "content": text})
    if messages and messages[0]["role"] == "assistant":
        messages.insert(0, {"role": "user", "content": "[call connected]"})
    return messages


async def replay(transcript: str, seller_turn: int, new_line: str, client=None, variants: int = 1) -> dict:
    from backend.voice.simulator import SAMPLE_PROPERTY, _build_sophia_prompt, _get_client
    from backend.voice.agent import _DEFAULT_LLM_MODEL
    from backend.voice.synthetic_harness import BACKSTORY, BANNED, discloses_ai
    from backend.evals.scenarios import IDENTITY_QUESTION
    if not 1 <= variants <= 5:
        raise ValueError("Variants must be between 1 and 5")
    messages = build_replay_messages(transcript, seller_turn, new_line)
    client = client if client is not None else _get_client()
    system = _build_sophia_prompt(SAMPLE_PROPERTY)
    model = os.environ.get("VOICE_LLM_MODEL", _DEFAULT_LLM_MODEL)
    replies = []
    for _ in range(variants):
        response = await asyncio.wait_for(client.messages.create(model=model, max_tokens=120, system=system, messages=messages), timeout=30)
        text = response.content[0].text.strip()
        lowered = text.lower()
        replies.append({
            "reply": text,
            "words": len(text.split()),
            "discloses_ai": discloses_ai(text),
            "identity_question": bool(IDENTITY_QUESTION.search(new_line)),
            "backstory": bool(BACKSTORY.search(lowered)),
            "banned": [phrase for phrase in BANNED if phrase in lowered],
        })
    return {"seller_turn": seller_turn, "seller_line": new_line.strip(), "context_messages": len(messages), "replies": replies}
