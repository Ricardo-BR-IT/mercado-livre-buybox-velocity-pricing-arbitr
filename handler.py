import json
import hashlib
import hmac
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean
from urllib.parse import urlparse

def _calculate_net_margin(price: Decimal, cost: Decimal, marketplace_fee: Decimal = Decimal("0.16")) -> Decimal:
    """Calculates net margin after marketplace commission."""
    revenue = price * (1 - marketplace_fee)
    return (revenue - cost) / price if price > 0 else Decimal("0")

def _validate_mlb_id(mlb_id: str) -> bool:
    """Validates Mercado Livre item ID format (MLB + 9 digits)."""
    return bool(re.fullmatch(r"MLB\d{9}", mlb_id))

def _compute_velocity_loss(current_price: Decimal, competitor_price: Decimal, volume_avg: int) -> Decimal:
    """Estimates potential revenue loss based on price gap and historical velocity."""
    if competitor_price >= current_price:
        return Decimal("0")
    gap_ratio = (current_price - competitor_price) / current_price
    return (gap_ratio * volume_avg * current_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Executes core arbitrage logic for Mercado Livre Buybox monitoring."""
    if not _validate_mlb_id(payload.get("mlb_item_id", "")):
        raise ValueError("Invalid MLB Item ID format.")

    price = Decimal(str(payload.get("current_price", 100.0)))
    comp_prices = [Decimal(str(p)) for p in payload.get("competitor_prices", [])]
    min_margin = Decimal(str(payload.get("min_margin_threshold", 0.15)))
    
    if action == "track_buybox_ownership":
        winner = min(comp_prices) if comp_prices else price
        return {
            "status": "success",
            "buybox_owner": "competitor" if winner < price else "self",
            "price_delta": float(price - winner),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

    elif action == "calculate_competitor_price_gap":
        avg_comp = Decimal(str(mean(comp_prices))) if comp_prices else price
        loss = _compute_velocity_loss(price, avg_comp, payload.get("daily_velocity", 10))
        return {
            "action": "gap_analysis",
            "estimated_daily_loss": float(loss),
            "recommended_adjustment": float(price - avg_comp) if loss > 0 else 0.0,
            "margin_at_target": float(_calculate_net_margin(avg_comp, price * (1 - min_margin)))
        }

    elif action == "trigger_repricing_webhook":
        token = tenant_ctx.get("access_token")
        signature = hmac.new(b"secret", json.dumps(payload).encode(), hashlib.sha256).hexdigest()
        return {
            "webhook_triggered": True,
            "signature": signature,
            "authenticated": token is not None,
            "target": "apify_repricer_v1"
        }
    
    return {"status": "unknown_action", "action": action}

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes Apify/Marketplace webhook events."""
    valid_events = ["order.created", "price_change.detected", "payment_failed"]
    
    if event_type not in valid_events:
        return {"handled": False, "reason": "unsupported_event"}

    result = {}
    if event_type == "price_change.detected":
        result = execute_action("calculate_competitor_price_gap", payload, tenant_ctx)
    elif event_type == "order.created":
        result = {"status": "inventory_sync_queued", "item": payload.get("mlb_item_id")}
    
    return {
        "handled": True,
        "event_type": event_type,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "data": result
    }

def verify_request_signature(payload: str, signature: str, secret: str) -> bool:
    """Verifies HMAC signature for incoming webhooks."""
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def get_api_client(tenant_ctx: dict):
    """Returns a mockable client structure for Apify API interactions."""
    token = tenant_ctx.get("access_token")
    return {
        "base_url": "https://api.apify.com/v2",
        "headers": {"Authorization": f"Bearer {token}"} if token else {},
        "is_authenticated": token is not None
    }