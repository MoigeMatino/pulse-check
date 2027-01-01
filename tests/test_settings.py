import pytest
from pydantic import ValidationError

from app.core.config import Settings


def settings(**values):
    return Settings(secret_key="t", encryption_algo="HS256", **values)


@pytest.mark.parametrize(
    "sender",
    [
        "PulseCheck <alerts@pulsecheck.local>",  # the default
        "PulseCheck <owner@gmail.com>",
        "owner@gmail.com",
        "<owner@gmail.com>",
        "Pulse Check alerts <a.b+pc@mail.example.co.ke>",
        "  PulseCheck <owner@gmail.com> ",  # spaces around are trimmed
    ],
)
def test_good_senders_are_accepted(sender):
    assert settings(smtp_from=sender).smtp_from == sender.strip()


@pytest.mark.parametrize(
    "sender",
    [
        "PulseCheck owner@gmail.com",  # no angle brackets: Brevo said "451 Invalid from"
        '"PulseCheck <owner@gmail.com>"',  # quotes copied into Render
        "PulseCheck <owner>",
        "PulseCheck",
        "",
    ],
)
def test_malformed_senders_stop_startup_with_the_expected_format(sender):
    with pytest.raises(ValidationError, match="PulseCheck <you@example.com>"):
        settings(smtp_from=sender)
