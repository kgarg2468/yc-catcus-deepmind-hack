import pytest
from pydantic import ValidationError

from bridge.wda_proxy.models import (
    TapReq, TapByIdReq, SwipeReq, TypeReq, KeyReq, LaunchReq, WaitReq,
)


def test_tap_req_accepts_ints():
    req = TapReq(x=100, y=200)
    assert req.x == 100 and req.y == 200


def test_tap_req_accepts_floats_and_coerces_downstream():
    req = TapReq(x=100.5, y=200.25)
    assert req.x == 100.5


def test_tap_req_rejects_negatives():
    with pytest.raises(ValidationError):
        TapReq(x=-1, y=0)


def test_swipe_req_requires_all_coords():
    with pytest.raises(ValidationError):
        SwipeReq(x1=0, y1=0)  # missing x2/y2


def test_swipe_req_default_duration():
    r = SwipeReq(x1=0, y1=0, x2=100, y2=100)
    assert r.duration_ms == 400


def test_type_req_nonempty():
    with pytest.raises(ValidationError):
        TypeReq(text="")


def test_key_enum_only():
    KeyReq(which="home")
    KeyReq(which="back")
    KeyReq(which="enter")
    with pytest.raises(ValidationError):
        KeyReq(which="volume_up")  # dropped — iOS controller has no volume primitives


def test_launch_req_requires_dotted():
    LaunchReq(bundle_id="com.apple.calculator")
    with pytest.raises(ValidationError):
        LaunchReq(bundle_id="no-dots")


def test_wait_req_positive_bounded():
    WaitReq(ms=500)
    with pytest.raises(ValidationError):
        WaitReq(ms=0)
    with pytest.raises(ValidationError):
        WaitReq(ms=600_000)


def test_tap_by_id_nonempty():
    TapByIdReq(accessibility_id="foo")
    with pytest.raises(ValidationError):
        TapByIdReq(accessibility_id="")
