"""
payment_service.py
─────────────────────────────────────────────────────────────
Cashfree Payment Gateway integration.

Handles:
    - Creating payment orders (with Cashfree order ID)
    - Fetching order/payment status from Cashfree
    - Verifying webhook signatures (security)
    - Verifying payment after redirect (server-side)

Environment: Reads CASHFREE_APP_ID, CASHFREE_SECRET_KEY,
             CASHFREE_WEBHOOK_SECRET, CASHFREE_ENV from config.
"""

import hmac
import hashlib
import base64
import uuid
from datetime import datetime

from flask import current_app

# Cashfree SDK
try:
    from cashfree_pg.api_client import Cashfree
    from cashfree_pg.models.create_order_request import CreateOrderRequest
    from cashfree_pg.models.customer_details import CustomerDetails
    from cashfree_pg.models.order_meta import OrderMeta
    from cashfree_pg.models.terminate_order_request import TerminateOrderRequest
    CASHFREE_AVAILABLE = True
except ImportError:
    CASHFREE_AVAILABLE = False
    print("[PAYMENT WARNING] cashfree-pg SDK not installed. Run: pip install cashfree-pg==4.0.0")


# ══════════════════════════════════════════════════════════════
# INTERNAL: SDK INITIALIZATION
# ══════════════════════════════════════════════════════════════
def _get_cashfree_client():
    """
    Returns a configured Cashfree SDK client.
    Reads keys from app config (which reads from .env).
    """
    if not CASHFREE_AVAILABLE:
        raise RuntimeError(
            "cashfree-pg SDK not installed. "
            "Run: pip install cashfree-pg==4.0.0"
        )

    app_id = current_app.config.get('CASHFREE_APP_ID', '')
    secret_key = current_app.config.get('CASHFREE_SECRET_KEY', '')
    env = current_app.config.get('CASHFREE_ENV', 'sandbox')

    if not app_id or not secret_key:
        raise RuntimeError(
            "CASHFREE_APP_ID or CASHFREE_SECRET_KEY missing in .env. "
            "Add them and restart the app."
        )

    # Cashfree SDK uses 'SANDBOX' or 'PRODUCTION' (uppercase)
    x_environment = 'SANDBOX' if env == 'sandbox' else 'PRODUCTION'

    client = Cashfree(
        XClientId=app_id,
        XClientSecret=secret_key,
        XEnvironment=x_environment
    )
    return client


# ══════════════════════════════════════════════════════════════
# PUBLIC: Create a payment order
# ══════════════════════════════════════════════════════════════
def create_payment_order(
    shop,
    plan_key,
    plan_details,
    return_url,
    notify_url
):
    """
    Creates a Cashfree order for a subscription purchase.

    Args:
        shop:          Shop object (the buyer)
        plan_key:      e.g. 'starter', 'business'
        plan_details:  dict with 'name' and 'price'
        return_url:    Where Cashfree redirects user after payment
                       Example: https://yoursite.com/shopkeeper/subscription/verify
        notify_url:    Webhook URL (Cashfree POSTs payment events here)
                       Example: https://yoursite.com/shopkeeper/subscription/webhook

    Returns:
        dict with:
            'order_id'            → Cashfree order ID (e.g. "order_abc123")
            'payment_session_id'  → Used by frontend Cashfree Checkout JS
            'amount'              → Amount (float)
            'currency'            → 'INR'
        or raises RuntimeError on failure.
    """
    client = _get_cashfree_client()

    # Generate a unique order ID
    # Cashfree requires order_id to be ≤ 50 chars, alphanumeric + underscore
    order_id = f"LS_{shop.id}_{uuid.uuid4().hex[:16]}"

    amount = float(plan_details['price'])

    # Customer details (Cashfree requires at least id + phone or email)
    owner = shop.owner
    customer_id = f"user_{owner.id}" if owner else f"shop_{shop.id}"
    customer_phone = owner.phone if owner and owner.phone else "9999999999"
    customer_email = owner.email if owner and owner.email else f"shop{shop.id}@localshop.com"
    customer_name = owner.username if owner else shop.shop_name

    # Build request
    request = CreateOrderRequest(
        order_id=order_id,
        order_amount=amount,
        order_currency="INR",
        customer_details=CustomerDetails(
            customer_id=customer_id,
            customer_phone=customer_phone,
            customer_email=customer_email,
            customer_name=customer_name
        ),
        order_meta=OrderMeta(
            return_url=return_url,
            notify_url=notify_url
        ),
        order_note=f"LocalShop {plan_details['name']} subscription - {shop.shop_name}"
    )

    try:
        response = client.PGCreateOrder(request)
    except Exception as e:
        print(f"[CASHFREE ERROR] create_order failed: {e}")
        raise RuntimeError(f"Could not create payment order: {e}")

    # SDK returns a response object; extract what we need
    # Response attributes: cf_order_id, order_id, payment_session_id, order_amount, order_currency
    try:
        data = {
            'order_id': getattr(response, 'order_id', order_id),
            'cf_order_id': getattr(response, 'cf_order_id', None),
            'payment_session_id': getattr(response, 'payment_session_id', None),
            'amount': float(getattr(response, 'order_amount', amount)),
            'currency': getattr(response, 'order_currency', 'INR')
        }
    except Exception as e:
        print(f"[CASHFREE ERROR] parsing create_order response failed: {e}")
        raise RuntimeError(f"Unexpected response from Cashfree: {e}")

    if not data['payment_session_id']:
        raise RuntimeError("Cashfree did not return a payment_session_id")

    return data


# ══════════════════════════════════════════════════════════════
# PUBLIC: Fetch order status from Cashfree (server-side check)
# ══════════════════════════════════════════════════════════════
def fetch_order(order_id):
    """
    Fetches the current status of a Cashfree order.

    Args:
        order_id: The Cashfree order ID

    Returns:
        dict with:
            'order_status'      → 'PAID', 'ACTIVE', 'EXPIRED', 'TERMINATED', etc.
            'order_amount'      → float
            'payment_session_id'→ str
        or None on failure.
    """
    client = _get_cashfree_client()

    try:
        response = client.PGFetchOrder(order_id)
        return {
            'order_id': getattr(response, 'order_id', order_id),
            'order_status': getattr(response, 'order_status', 'UNKNOWN'),
            'order_amount': float(getattr(response, 'order_amount', 0)),
            'order_currency': getattr(response, 'order_currency', 'INR'),
        }
    except Exception as e:
        print(f"[CASHFREE ERROR] fetch_order({order_id}) failed: {e}")
        return None


# ══════════════════════════════════════════════════════════════
# PUBLIC: Fetch specific payment details from Cashfree
# ══════════════════════════════════════════════════════════════
def fetch_payment(order_id):
    """
    Fetches the list of payments for a Cashfree order.

    Returns:
        list of payment dicts (each with payment_status, cf_payment_id, etc.)
        or None on failure.
    """
    client = _get_cashfree_client()

    try:
        response = client.PGOrderFetchPayments(order_id)
        payments = []
        for p in (response or []):
            payments.append({
                'cf_payment_id': getattr(p, 'cf_payment_id', None),
                'payment_status': getattr(p, 'payment_status', 'UNKNOWN'),
                'payment_amount': float(getattr(p, 'payment_amount', 0)),
                'payment_currency': getattr(p, 'payment_currency', 'INR'),
                'payment_method': getattr(p, 'payment_group', None) or getattr(p, 'payment_method', None),
                'payment_time': getattr(p, 'payment_time', None),
            })
        return payments
    except Exception as e:
        print(f"[CASHFREE ERROR] fetch_payment({order_id}) failed: {e}")
        return None


# ══════════════════════════════════════════════════════════════
# PUBLIC: Verify webhook signature (CRITICAL for security)
# ══════════════════════════════════════════════════════════════
def verify_webhook_signature(raw_body, signature, timestamp):
    """
    Verifies that a webhook request genuinely came from Cashfree.

    Args:
        raw_body:   Raw request body as string (request.get_data(as_text=True))
        signature:  Value of header 'x-webhook-signature'
        timestamp:  Value of header 'x-webhook-timestamp'

    Returns:
        True if signature is valid, False otherwise.
    """
    secret = current_app.config.get('CASHFREE_WEBHOOK_SECRET', '')
    if not secret:
        print("[CASHFREE WARNING] CASHFREE_WEBHOOK_SECRET not set — webhook not verified!")
        return False

    if not signature or not timestamp or not raw_body:
        return False

    try:
        signature_data = timestamp + raw_body
        dig = hmac.new(
            secret.encode('utf-8'),
            msg=signature_data.encode('utf-8'),
            digestmod=hashlib.sha256
        ).digest()
        computed_signature = base64.b64encode(dig).decode()
        return hmac.compare_digest(computed_signature, signature)
    except Exception as e:
        print(f"[CASHFREE ERROR] Webhook signature verification failed: {e}")
        return False


# ══════════════════════════════════════════════════════════════
# PUBLIC: Verify user's return after payment (server-side)
# ══════════════════════════════════════════════════════════════
def verify_payment_on_return(order_id):
    """
    Called when Cashfree redirects the user back to our site after payment.
    Checks the actual order status from Cashfree (never trust client).

    Args:
        order_id: The Cashfree order ID

    Returns:
        dict:
            {
                'success': bool,
                'order_status': str,
                'payment_id': str or None,
                'payment_method': str or None,
                'amount': float,
                'message': str
            }
    """
    order = fetch_order(order_id)
    if not order:
        return {
            'success': False,
            'order_status': 'UNKNOWN',
            'payment_id': None,
            'payment_method': None,
            'amount': 0,
            'message': 'Could not fetch order from Cashfree.'
        }

    order_status = order.get('order_status', 'UNKNOWN')

    # If order is PAID, fetch payment details
    payment_id = None
    payment_method = None
    amount = order.get('order_amount', 0)

    if order_status == 'PAID':
        payments = fetch_payment(order_id)
        if payments:
            # Take the successful one
            for p in payments:
                if p.get('payment_status') == 'SUCCESS':
                    payment_id = p.get('cf_payment_id')
                    payment_method = p.get('payment_method')
                    amount = p.get('payment_amount') or amount
                    break

    success = (order_status == 'PAID')

    return {
        'success': success,
        'order_status': order_status,
        'payment_id': payment_id,
        'payment_method': payment_method,
        'amount': amount,
        'message': f"Order status: {order_status}"
    }


# ══════════════════════════════════════════════════════════════
# PUBLIC: Terminal state checker (for webhook)
# ══════════════════════════════════════════════════════════════
def is_terminal_webhook_event(event_type):
    """
    Returns True if the webhook event is a final payment event
    (success or failure) — i.e. we should act on it.

    Cashfree webhook types:
        PAYMENT_SUCCESS_WEBHOOK
        PAYMENT_FAILED_WEBHOOK
        PAYMENT_USER_DROPPED_WEBHOOK
        REFUND_STATUS_WEBHOOK
        ...
    """
    return event_type in (
        'PAYMENT_SUCCESS_WEBHOOK',
        'PAYMENT_FAILED_WEBHOOK',
        'PAYMENT_USER_DROPPED_WEBHOOK',
    )