from app.services.mock_triage import mock_triage


def test_vpn_ticket_is_network():
    assert mock_triage("Cannot connect to VPN", "VPN times out from home")["category"] == "network"


def test_password_ticket_is_account():
    assert mock_triage("Forgot my password", "Please reset it")["category"] == "account"


def test_outage_is_urgent():
    result = mock_triage("Internet down", "Nobody can reach any website, whole floor affected")
    assert result["priority"] == "urgent"
    assert result["category"] == "network"


def test_unknown_text_is_other_with_low_confidence():
    result = mock_triage("Hello", "Just saying hi")
    assert result["category"] == "other"
    assert result["confidence"] < 0.6
