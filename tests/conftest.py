import os
import sys
import types

os.environ.setdefault("SUPABASE_URL", "https://stub.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_KEY", "stub-key")
os.environ.setdefault("OUTBOUND_ENABLED", "false")

if "signalwire" not in sys.modules:
    _sw = types.ModuleType("signalwire")
    _rest = types.ModuleType("signalwire.rest")
    _rest.Client = object
    _sw.rest = _rest
    sys.modules["signalwire"] = _sw
    sys.modules["signalwire.rest"] = _rest


import pytest


@pytest.fixture(autouse=True)
def _no_live_geocoding(monkeypatch):
    """Scoring geocodes addresses; tests never call the Census API. Override per test to supply coordinates."""
    from backend.lib import geocoder
    monkeypatch.setattr(geocoder, "geocode", lambda *args, **kwargs: None)
