import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook

@pytest.fixture
def base_payload():
    return {
        "mlb_item_id": "MLB123456789",
        "current_price": 100.0,
        "competitor_prices": [90.0, 95.0],
        "min_margin_threshold": 0.15,
        "daily_velocity": 10
    }

def test_track_buybox_ownership_logic(base_payload):
    """Test buybox ownership logic with standard payload."""
    result = execute_action("track_buybox_ownership", base_payload, {})
    
    assert result["status"] == "success"
    assert result["buybox_owner"] == "competitor"
    assert result["price_delta"] == 10.0
    assert "timestamp" in result

def test_calculate_competitor_price_gap_edge_cases():
    """Test gap analysis with zero velocity and high competitor prices."""
    payload = {
        "mlb_item_id": "MLB987654321",
        "current_price": 50.0,
        "competitor_prices": [60.0, 70.0],
        "daily_velocity": 0
    }
    result = execute_action("calculate_competitor_price_gap", payload, {})
    
    assert result["estimated_daily_loss"] == 0.0
    assert result["recommended_adjustment"] == 0.0
    assert result["action"] == "gap_analysis"

def test_trigger_repricing_webhook_auth():
    """Test webhook trigger with and without tenant context."""
    payload = {"mlb_item_id": "MLB111222333"}
    ctx_auth = {"access_token": "secret_token_123"}
    
    res_auth = execute_action("trigger_repricing_webhook", payload, ctx_auth)
    res_no_auth = execute_action("trigger_repricing_webhook", payload, {})
    
    assert res_auth["authenticated"] is True
    assert res_no_auth["authenticated"] is False
    assert "signature" in res_auth

def test_handle_webhook_event_routing():
    """Test event classification and successful handling."""
    payload = {"mlb_item_id": "MLB123456789", "current_price": 100.0}
    
    # Test price change event
    res = handle_webhook("price_change.detected", payload, {})
    assert res["handled"] is True
    assert res["event_type"] == "price_change.detected"
    assert "data" in res
    
    # Test order created event
    res_order = handle_webhook("order.created", payload, {})
    assert res_order["handled"] is True
    assert res_order["data"]["status"] == "inventory_sync_queued"

def test_invalid_mlb_id_resilience():
    """Ensure invalid MLB IDs raise ValueError."""
    payload = {"mlb_item_id": "INVALID_ID"}
    with pytest.raises(ValueError, match="Invalid MLB Item ID format."):
        execute_action("track_buybox_ownership", payload, {})

def test_unsupported_webhook_event():
    """Verify unsupported events return handled False."""
    res = handle_webhook("unknown.event", {}, {})
    assert res["handled"] is False
    assert res["reason"] == "unsupported_event"

def test_boundary_price_calculations():
    """Test extreme price scenarios."""
    payload = {
        "mlb_item_id": "MLB000000001",
        "current_price": 0.01,
        "competitor_prices": [0.001],
        "daily_velocity": 1000
    }
    result = execute_action("calculate_competitor_price_gap", payload, {})
    assert result["estimated_daily_loss"] > 0
    assert isinstance(result["estimated_daily_loss"], float)