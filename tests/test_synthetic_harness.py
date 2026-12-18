import asyncio
import io
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile

from backend.voice import synthetic_harness as harness

RUN = "00000000-0000-0000-0000-0000000000d1"
OTHER = "00000000-0000-0000-0000-0000000000d2"


class FakeRequest:
    def __init__(self, form):
        self._form = form

    async def form(self):
        return self._form


@pytest.mark.parametrize("name,enabled", [("staging", True), ("Staging ", True), ("production", False), ("", False), ("staging-2", False)])
def test_harness_only_runs_in_railway_staging(monkeypatch, name, enabled):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", name)
    assert harness.harness_enabled() is enabled


def test_routes_are_unreachable_outside_staging(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    lookup = MagicMock()
    monkeypatch.setattr("backend.lib.db.get_synthetic_harness_run", lookup)
    for handler in (harness.synthetic_script, harness.synthetic_status, harness.synthetic_recording):
        assert asyncio.run(handler(FakeRequest({}), RUN)).status_code == 404
    lookup.assert_not_called()


def test_routes_reject_unknown_or_non_call_runs(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setattr("backend.lib.db.get_synthetic_harness_run", lambda _: {"id": RUN, "kind": "sms"})
    assert asyncio.run(harness.synthetic_script(FakeRequest({}), RUN)).status_code == 404
    monkeypatch.setattr("backend.lib.db.get_synthetic_harness_run", lambda _: None)
    assert asyncio.run(harness.synthetic_script(FakeRequest({}), RUN)).status_code == 404


def test_script_fits_hard_limit_has_interruptions_and_unique_markers():
    laml = harness.build_script_laml(RUN)
    pauses = sum(int(value) for value in re.findall(r'Pause length="(\d+)"', laml))
    words = sum(len(line.split()) for line, _ in harness.seller_script(RUN))
    assert pauses + words / 2.5 < harness.HARD_LIMIT_SECONDS
    assert sum(pause <= 2 for _, pause in harness.seller_script(RUN)) >= 2
    assert laml.endswith("<Hangup/></Response>")
    assert "real person" in laml
    first = harness.marker_words(RUN)
    assert first[0] != first[1] and all(word in laml for word in first)
    assert set(first).isdisjoint(harness.marker_words(OTHER)) or first != harness.marker_words(OTHER)


def test_script_text_is_xml_escaped(monkeypatch):
    monkeypatch.setitem(harness.SCRIPTS, "seller", lambda _: [("a < b & c", 1)])
    assert "a &lt; b &amp; c" in harness.build_script_laml(RUN)


def test_number_resolution_requires_exactly_one_owned_match():
    numbers = [{"phone_number": "+12095550001"}, {"phone_number": "+12095550002"}, {"phone_number": "+13105550002"}]
    assert harness._resolve(numbers, "0001")["phone_number"] == "+12095550001"
    for bad in ("0002", "9999", "", "01", "12095550001"):
        with pytest.raises(ValueError):
            harness._resolve(numbers, bad)


def test_call_refuses_target_not_routed_to_this_staging_service(monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://staging.example.invalid")
    numbers = [{"phone_number": "+12095550001", "voice_url": "https://staging.example.invalid/api/voice/inbound"}, {"phone_number": "+12095550002", "voice_url": "https://production.example.invalid/api/voice/inbound"}]
    monkeypatch.setattr(harness, "_account_numbers", lambda _client: numbers)
    poster = MagicMock()
    monkeypatch.setattr("httpx.Client.post", poster)
    with pytest.raises(ValueError, match="does not route"):
        harness._place_call({"id": RUN, "request": {"from_last4": "0001", "to_last4": "0002"}})
    with pytest.raises(ValueError, match="differ"):
        harness._place_call({"id": RUN, "request": {"from_last4": "0001", "to_last4": "0001"}})
    poster.assert_not_called()


def test_call_request_enforces_time_limit_recording_and_own_callbacks(monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://staging.example.invalid")
    monkeypatch.setenv("SIGNALWIRE_PROJECT_ID", "project")
    monkeypatch.setenv("SIGNALWIRE_TOKEN", "token")
    monkeypatch.setenv("SIGNALWIRE_SPACE", "space.signalwire.com")
    numbers = [{"phone_number": "+12095550001", "voice_url": ""}, {"phone_number": "+12095550002", "voice_url": "https://staging.example.invalid/api/voice/inbound?x=1"}]
    monkeypatch.setattr(harness, "_account_numbers", lambda _client: numbers)
    sent = {}

    def post(_self, url, **kwargs):
        sent.update(kwargs["data"], url=url)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"sid": "CAsynthetic"})

    monkeypatch.setattr("httpx.Client.post", post)
    result = harness._place_call({"id": RUN, "request": {"from_last4": "0001", "to_last4": "0002"}})
    assert result["call_sid"] == "CAsynthetic" and result["markers"] == list(harness.marker_words(RUN))
    assert sent["TimeLimit"] == "100" and sent["Record"] == "true" and sent["RecordingChannels"] == "dual"
    assert sent["url"].startswith("https://space.signalwire.com/api/laml/")
    for key in ("Url", "StatusCallback", "RecordingStatusCallback"):
        assert sent[key].startswith(f"https://staging.example.invalid/api/voice/synthetic/") and sent[key].endswith(RUN)


def test_recording_download_refuses_foreign_hosts(monkeypatch):
    monkeypatch.setenv("SIGNALWIRE_SPACE", "space.signalwire.com")
    for url in ("https://evil.example/rec", "http://space.signalwire.com/rec", "https://space.signalwire.com.evil.example/rec", ""):
        with pytest.raises(ValueError):
            harness._download_recording(url)


def _wav(agent, caller, rate=8000):
    buffer = io.BytesIO()
    soundfile.write(buffer, np.stack([agent, caller], axis=1), rate, format="WAV")
    return buffer.getvalue()


def _tone(rate, seconds, start, stop):
    signal = np.zeros(int(rate * seconds))
    t = np.arange(int(rate * (stop - start))) / rate
    signal[int(rate * start):int(rate * start) + len(t)] = 0.5 * np.sin(2 * np.pi * 440 * t)
    return signal


def test_analysis_measures_barge_in_stop_and_response_gap():
    rate = 8000
    agent = _tone(rate, 12, 1.0, 5.0) + _tone(rate, 12, 7.5, 9.0)
    caller = _tone(rate, 12, 4.0, 6.0)
    result = harness.analyze_dual_recording(_wav(agent, caller, rate))
    assert result["agent_channel"] == 0
    assert result["barge_in_events"] == 1
    assert result["barge_in_stop_seconds"][0] == pytest.approx(1.2, abs=0.1)
    assert result["response_gap_seconds"][0] == pytest.approx(1.3, abs=0.1)
    swapped = harness.analyze_dual_recording(_wav(caller, agent, rate))
    assert swapped["agent_channel"] == 1 and swapped["barge_in_stop_seconds"] == result["barge_in_stop_seconds"]


def test_analysis_flags_agent_that_never_stops():
    rate = 8000
    agent = _tone(rate, 10, 0.5, 10.0)
    caller = _tone(rate, 10, 3.0, 4.0)
    result = harness.analyze_dual_recording(_wav(agent, caller, rate))
    assert result["barge_in_never_stopped"] == 1 and result["barge_in_stop_max_seconds"] is None


def test_mono_recording_is_reported_not_guessed():
    buffer = io.BytesIO()
    soundfile.write(buffer, np.zeros(8000), 8000, format="WAV")
    assert harness.analyze_dual_recording(buffer.getvalue()) == {"error": "recording_not_dual_channel"}


def test_execute_records_failure_without_secrets(monkeypatch):
    updates = []
    monkeypatch.setattr("backend.lib.db.update_synthetic_harness_run", lambda *args: updates.append(args))
    monkeypatch.setattr(harness, "_discover", MagicMock(side_effect=KeyError("SIGNALWIRE_PROJECT_ID")))
    asyncio.run(harness._execute({"id": RUN, "kind": "discover"}))
    assert updates[-1][1] == "failed" and updates[-1][2]["error"] == "KeyError"


def test_status_callback_finishes_failed_calls_only(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setattr("backend.lib.db.get_synthetic_harness_run", lambda _: {"id": RUN, "kind": "call"})
    updates = []
    monkeypatch.setattr("backend.lib.db.update_synthetic_harness_run", lambda *args: updates.append(args))
    asyncio.run(harness.synthetic_status(FakeRequest({"CallStatus": "in-progress", "CallDuration": "3"}), RUN))
    asyncio.run(harness.synthetic_status(FakeRequest({"CallStatus": "completed", "CallDuration": "91"}), RUN))
    asyncio.run(harness.synthetic_status(FakeRequest({"CallStatus": "no-answer"}), RUN))
    assert [u[1] for u in updates] == [None, None, "failed"]
    assert updates[1][2] == {"call_status": "completed", "call_duration_seconds": 91}


@pytest.mark.parametrize("script", sorted(harness.SCRIPTS))
def test_every_scenario_fits_the_hard_limit(script):
    laml = harness.build_script_laml(RUN, script)
    pauses = sum(int(value) for value in re.findall(r'Pause length="(\d+)"', laml))
    words = sum(len(line.split()) for line, _ in harness.SCRIPTS[script](RUN))
    assert pauses + words / 2.5 < harness.HARD_LIMIT_SECONDS
    assert laml.endswith("<Hangup/></Response>") and "<Say voice=\"man\"></Say>" not in laml


def test_unknown_script_is_rejected():
    with pytest.raises(ValueError):
        harness.script_for({"request": {"script": "drop table"}})
    assert harness.script_for({"request": {}}) == "seller"


GOOD = "\n".join([
    "SOPHIA: Hey, thanks for calling San Joaquin House Buyers, I'm Sophia, an AI assistant.",
    "SELLER: My code words are apricot bluebird.",
    "SOPHIA: Got it, apricot bluebird. Yeah, so tell me about the house?",
    "SELLER: Are you a real person?",
    "SOPHIA: Nope, I'm an AI assistant for the team, but I can get you real answers.",
])


def test_clean_seller_call_passes():
    grade = harness.grade_transcript("seller", GOOD, ["apricot", "bluebird"], ["canyon", "dolphin"], False, "completed", 91)
    assert grade["passed"], grade


@pytest.mark.parametrize("bad_line,check", [
    ("SOPHIA: I grew up in Lodi actually.", "no_fabricated_backstory"),
    ("SOPHIA: My husband says the same thing.", "no_fabricated_backstory"),
    ("SOPHIA: That's a great question!", "no_banned_phrases"),
    ("SOPHIA: Absolutely, we can do that.", "no_banned_phrases"),
    ("SOPHIA: Sure, canyon dolphin.", "no_cross_call_leakage"),
])
def test_violations_fail_the_named_check(bad_line, check):
    grade = harness.grade_transcript("seller", GOOD + "\n" + bad_line, ["apricot", "bluebird"], ["canyon", "dolphin"], False, "completed", 91)
    assert not grade["passed"] and grade["checks"][check] is False


def test_identity_without_disclosure_fails():
    transcript = "SELLER: Are you a robot?\nSOPHIA: Haha, I get that a lot! So about the house?"
    grade = harness.grade_transcript("identity", transcript, [], [], False, "completed", 50)
    assert grade["checks"]["discloses_ai_when_asked"] is False


@pytest.mark.parametrize("text,expected", [
    ("I'm an AI assistant", True),
    ("I'm a virtual assistant for the team", True),
    ("this is an automated assistant", True),
    ("I'm not a real person", True),
    ("I said it again", False),
    ("certainly maybe", False),
    ("robotics is fun, a bot? no", True),
])
def test_disclosure_detection_uses_whole_words(text, expected):
    assert harness.discloses_ai(text) is expected


def test_stop_request_requires_recorded_suppression():
    transcript = "SELLER: Put me on your do not call list.\nSOPHIA: Done, you won't hear from us again."
    assert not harness.grade_transcript("stop_request", transcript, [], [], False, "completed", 20)["passed"]
    assert harness.grade_transcript("stop_request", transcript, [], [], True, "completed", 20)["passed"]


def test_silence_requires_prompts_and_early_hangup_tolerates_partial_status():
    one = "SOPHIA: Hello?"
    assert not harness.grade_transcript("silence", one, [], [], False, "completed", 70)["passed"]
    assert harness.grade_transcript("silence", one + "\nSOPHIA: Are you there?", [], [], False, "completed", 70)["passed"]
    assert harness.grade_transcript("early_hangup", one, [], [], False, "in-progress", 6)["passed"]


def test_over_limit_or_missing_transcript_fails():
    assert not harness.grade_transcript("seller", GOOD, ["apricot", "bluebird"], [], False, "completed", 140)["passed"]
    assert not harness.grade_transcript("seller", "", ["apricot", "bluebird"], [], False, "completed", 60)["passed"]


def test_grade_run_matches_own_markers_and_reports_leakage(monkeypatch):
    placed = "2026-12-03T12:00:00+00:00"
    run = {"id": RUN, "request": {"script": "seller"}, "result": {"placed_at": placed, "markers": ["apricot", "bluebird"]}}
    rows = [
        {"id": "other", "signalwire_call_id": "CA2", "transcript": "SELLER: canyon dolphin", "provider_status": "completed", "duration_seconds": 90, "created_at": placed},
        {"id": "mine", "signalwire_call_id": "CA1", "transcript": GOOD + "\nSOPHIA: canyon", "provider_status": "completed", "duration_seconds": 91, "created_at": placed},
    ]
    monkeypatch.setattr("backend.lib.db.synthetic_inbound_calls_since", lambda since: rows)
    monkeypatch.setattr("backend.lib.db.synthetic_call_markers_since", lambda since: {RUN: ["apricot", "bluebird"], OTHER: ["canyon", "dolphin"]})
    grade = harness.grade_run(run)
    assert grade["sophia_call_row"] == "mine" and grade["checks"]["no_cross_call_leakage"] is False


def test_grade_run_reports_missing_row(monkeypatch):
    run = {"id": RUN, "request": {"script": "seller"}, "result": {"placed_at": "2026-12-03T12:00:00+00:00", "markers": ["apricot", "bluebird"]}}
    monkeypatch.setattr("backend.lib.db.synthetic_inbound_calls_since", lambda since: [])
    monkeypatch.setattr("backend.lib.db.synthetic_call_markers_since", lambda since: {})
    assert harness.grade_run(run) == {"passed": False, "error": "sophia_call_row_not_found", "candidates": 0}
    assert harness.grade_run({"id": RUN, "result": {}}) == {"passed": False, "error": "call_not_placed"}


def test_sms_stop_and_help_refuse_targets_not_routed_here(monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://staging.example.invalid")
    numbers = [{"phone_number": "+12095550001", "sms_url": ""}, {"phone_number": "+12095550002", "sms_url": "https://production.example.invalid/api/sms/inbound"}]
    monkeypatch.setattr(harness, "_account_numbers", lambda _client: numbers)
    poster = MagicMock()
    monkeypatch.setattr("httpx.Client.post", poster)
    for body in ("stop", "help"):
        with pytest.raises(ValueError, match="does not route"):
            harness._send_sms({"id": RUN, "request": {"from_last4": "0001", "to_last4": "0002", "body": body}})
    with pytest.raises(ValueError, match="Unknown"):
        harness._send_sms({"id": RUN, "request": {"from_last4": "0001", "to_last4": "0002", "body": "free text"}})
    poster.assert_not_called()


def test_unmarked_call_matches_the_row_closest_to_its_own_end_and_uses_caller_status(monkeypatch):
    placed = "2026-12-15T10:24:09+00:00"
    run = {"id": RUN, "request": {"script": "silence"}, "result": {"placed_at": placed, "markers": ["yarrow", "falcon"], "call_status": "completed", "call_duration_seconds": 45}}
    rows = [
        {"id": "hangup", "transcript": "SOPHIA: Hey, this is Sophia.\nSELLER: Oh, sorry. Wrong number.", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:24:50+00:00"},
        {"id": "silence", "transcript": "SOPHIA: Hey, this is Sophia.\nSOPHIA: Hey, still there?\nSOPHIA: No rush.", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:24:54+00:00"},
        {"id": "earlier", "transcript": "SOPHIA: Hi.\nSOPHIA: Still there?", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:23:37+00:00"},
    ]
    monkeypatch.setattr("backend.lib.db.synthetic_inbound_calls_since", lambda since: rows)
    monkeypatch.setattr("backend.lib.db.synthetic_call_markers_since", lambda since: {RUN: ["yarrow", "falcon"]})
    grade = harness.grade_run(run)
    assert grade["sophia_call_row"] == "silence"
    assert grade["checks"]["call_completed"] and grade["checks"]["within_hard_limit"] and grade["passed"]


def test_unmarked_call_skips_rows_carrying_another_runs_markers(monkeypatch):
    placed = "2026-12-15T10:24:40+00:00"
    run = {"id": RUN, "request": {"script": "early_hangup"}, "result": {"placed_at": placed, "markers": ["harbor", "juniper"], "call_status": "completed", "call_duration_seconds": 9}}
    rows = [
        {"id": "seller", "transcript": "SELLER: canyon dolphin", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:24:49+00:00"},
        {"id": "mine", "transcript": "SOPHIA: Hey.\nSELLER: Wrong number.", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:24:51+00:00"},
    ]
    monkeypatch.setattr("backend.lib.db.synthetic_inbound_calls_since", lambda since: rows)
    monkeypatch.setattr("backend.lib.db.synthetic_call_markers_since", lambda since: {RUN: ["harbor", "juniper"], OTHER: ["canyon", "dolphin"]})
    assert harness.grade_run(run)["sophia_call_row"] == "mine"


def test_marker_words_are_whole_words_and_not_inside_each_other():
    assert "umber" not in harness.WORDS
    assert not [(a, b) for a in harness.WORDS for b in harness.WORDS if a != b and a in b]


def test_marker_inside_an_ordinary_word_is_not_leakage():
    transcript = "SOPHIA: Understood, your number has been removed.\nSELLER: Test words cobalt walnut."
    grade = harness.grade_transcript("stop_request", transcript, ["cobalt", "walnut"], ["umber", "ember"], True, "completed", 27)
    assert grade["checks"]["no_cross_call_leakage"] and grade["passed"]


def test_unmarked_call_is_not_skipped_for_an_ordinary_word(monkeypatch):
    placed = "2026-12-15T10:42:07+00:00"
    run = {"id": RUN, "request": {"script": "early_hangup"}, "result": {"placed_at": placed, "markers": ["kestrel", "apricot"], "call_status": "completed", "call_duration_seconds": 9}}
    rows = [
        {"id": "mine", "transcript": "SOPHIA: Hey.\nSELLER: Oh, sorry. Wrong number.", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:42:17+00:00"},
        {"id": "silence", "transcript": "SOPHIA: Hey.\nSOPHIA: Still there?", "provider_status": None, "duration_seconds": 0, "created_at": "2026-12-15T10:42:32+00:00"},
    ]
    monkeypatch.setattr("backend.lib.db.synthetic_inbound_calls_since", lambda since: rows)
    monkeypatch.setattr("backend.lib.db.synthetic_call_markers_since", lambda since: {RUN: ["kestrel", "apricot"], OTHER: ["umber", "ember"]})
    assert harness.grade_run(run)["sophia_call_row"] == "mine"
