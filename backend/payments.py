"""Lemon Squeezy payment integration for subscription management."""

import hashlib
import hmac
import json
import logging

import httpx

from backend import config
from backend.database import update_user_tier

logger = logging.getLogger(__name__)


def verify_webhook_signature(payload: str, signature: str) -> bool:
    """Verify Lemon Squeezy webhook HMAC signature."""
    if not config.LEMONSQUEEZY_WEBHOOK_SECRET:
        logger.warning("LEMONSQUEEZY_WEBHOOK_SECRET not configured")
        return False

    expected = hmac.new(
        config.LEMONSQUEEZY_WEBHOOK_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected, signature)


async def handle_subscription_created(data: dict) -> bool:
    """Handle subscription_created webhook event."""
    try:
        attributes = data.get("attributes", {})
        user_email = attributes.get("user_email", "")
        subscription_id = str(data.get("id", ""))
        status = attributes.get("status", "")

        if not user_email:
            logger.error("subscription_created: missing user_email")
            return False

        tier = "pro" if status in ("active", "trialing", "past_due") else "free"
        success = await update_user_tier(user_email, tier, subscription_id)
        logger.info(f"subscription_created: {user_email} -> {tier}")
        return success
    except Exception as e:
        logger.error(f"Error handling subscription_created: {e}")
        return False


async def handle_subscription_updated(data: dict) -> bool:
    """Handle subscription_updated webhook event."""
    try:
        attributes = data.get("attributes", {})
        user_email = attributes.get("user_email", "")
        subscription_id = str(data.get("id", ""))
        status = attributes.get("status", "")

        if not user_email:
            logger.error("subscription_updated: missing user_email")
            return False

        tier = "pro" if status in ("active", "trialing") else "free"
        success = await update_user_tier(user_email, tier, subscription_id)
        logger.info(f"subscription_updated: {user_email} -> {tier} (status={status})")
        return success
    except Exception as e:
        logger.error(f"Error handling subscription_updated: {e}")
        return False


async def handle_subscription_cancelled(data: dict) -> bool:
    """Handle subscription_cancelled webhook event."""
    try:
        attributes = data.get("attributes", {})
        user_email = attributes.get("user_email", "")
        subscription_id = str(data.get("id", ""))

        if not user_email:
            logger.error("subscription_cancelled: missing user_email")
            return False

        success = await update_user_tier(user_email, "free", subscription_id)
        logger.info(f"subscription_cancelled: {user_email} -> free")
        return success
    except Exception as e:
        logger.error(f"Error handling subscription_cancelled: {e}")
        return False


async def create_checkout_url(user_email: str, user_name: str) -> str | None:
    """Create a Lemon Squeezy checkout URL for the given user."""
    if not config.LEMONSQUEEZY_API_KEY or not config.LEMONSQUEEZY_STORE_ID or not config.LEMONSQUEEZY_VARIANT_ID:
        logger.warning("Lemon Squeezy credentials not fully configured, returning static checkout URL")
        if config.LEMONSQUEEZY_CHECKOUT_URL:
            return config.LEMONSQUEEZY_CHECKOUT_URL
        return None

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.lemonsqueezy.com/v1/checkouts",
                headers={
                    "Authorization": f"Bearer {config.LEMONSQUEEZY_API_KEY}",
                    "Content-Type": "application/vnd.api+json",
                    "Accept": "application/vnd.api+json",
                },
                json={
                    "data": {
                        "type": "checkouts",
                        "attributes": {
                            "store_id": int(config.LEMONSQUEEZY_STORE_ID),
                            "variant_id": int(config.LEMONSQUEEZY_VARIANT_ID),
                            "checkout_data": {
                                "custom": {
                                    "user_email": user_email,
                                    "user_name": user_name,
                                }
                            },
                            "product_options": {
                                "enabled_variants": [int(config.LEMONSQUEEZY_VARIANT_ID)],
                            },
                            "checkout_options": {
                                "embed": True,
                            },
                        },
                    }
                },
                timeout=15.0,
            )
            response.raise_for_status()
            body = response.json()
            checkout_url = body.get("data", {}).get("attributes", {}).get("url")
            return checkout_url
    except Exception as e:
        logger.error(f"Error creating checkout URL: {e}")
        if config.LEMONSQUEEZY_CHECKOUT_URL:
            return config.LEMONSQUEEZY_CHECKOUT_URL
        return None
