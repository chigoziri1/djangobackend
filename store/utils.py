# utils.py
import logging
import uuid
from django.core.mail import send_mail
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.conf import settings
from typing import Any

import requests

logger = logging.getLogger(__name__)


FLW_PAYMENTS_URL = "https://api.flutterwave.com/v3/payments"


class PaymentInitializationError(Exception):
    """Raised when a Flutterwave hosted payment link cannot be created."""


def initialize_payment(order: Any, user: Any) -> dict:
    """
    Create a Flutterwave hosted-payment link for an order.

    Returns {"link": <checkout url>, "tx_ref": <unique reference>}.
    Raises PaymentInitializationError if the gateway is misconfigured or
    rejects the request.
    """
    if not settings.FLW_SECRET_KEY:
        raise PaymentInitializationError(
            "Payment gateway secret key is not configured."
        )

    tx_ref = f"order-{order.id}-{uuid.uuid4().hex[:10]}"
    redirect_url = settings.FLW_REDIRECT_URL

    payload = {
        "tx_ref": tx_ref,
        "amount": str(order.total_price),
        "currency": settings.FLW_CURRENCY,
        "redirect_url": redirect_url,
        "customer": {
            "email": user.email,
            "name": user.name or user.username or user.email,
            "phonenumber": user.phone or "",
        },
        "customizations": {
            "title": "Sneaker Store",
            "description": f"Payment for order #{order.id}",
        },
    }
    headers = {
        "Authorization": f"Bearer {settings.FLW_SECRET_KEY}",
        "Content-Type": "application/json",
    }

    try:
        response = requests.post(
            FLW_PAYMENTS_URL, json=payload, headers=headers, timeout=15
        )
    except requests.RequestException as exc:
        raise PaymentInitializationError(
            f"Could not reach the payment gateway: {exc}"
        ) from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise PaymentInitializationError(
            "The payment gateway returned an invalid response."
        ) from exc

    link = (data.get("data") or {}).get("link")
    if response.status_code != 200 or data.get("status") != "success" or not link:
        raise PaymentInitializationError(
            data.get("message", "Payment initialization failed.")
        )

    return {"link": link, "tx_ref": tx_ref}


def send_verification_email(user: Any) -> None:
    """
    Generates a token and sends a routing path redirecting
    directly to the customer's User Interface (Frontend).
    """
    # 1. Transform the User ID into a web-safe base64 string snippet
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    # 2. Compute the cryptographic hash token
    token = default_token_generator.make_token(user)

    # 3. Point directly to the live frontend (set via FRONTEND_DOMAIN on Render)
    frontend_domain = (getattr(settings, "FRONTEND_DOMAIN", "") or "").rstrip("/")
    frontend_verification_url = (
        f"{frontend_domain}/verify-account?uid={uid}&token={token}"
    )

    subject = "Verify Your Email Address"
    message = (
        f"Hi {user.name or user.username},\n\n"
        f"Thank you for registering! Please click the secure link below to verify your account:\n\n"
        f"{frontend_verification_url}\n\n"
        f"If you did not create an account, please disregard this email."
    )

    # Don't let a mail failure turn a successful registration into a 500
    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
    except Exception as exc:  # noqa: BLE001 - SMTP or HTTP API failure
        logger.error("Verification email to %s failed: %s", user.email, exc)


def send_password_reset_email(user: Any) -> None:
    """
    Generates a one-time reset token and emails a secure
    password reset link directly to the user's inbox.
    """
    # 1. Transform the User ID into a web-safe base64 string
    uid = urlsafe_base64_encode(force_bytes(user.pk))

    # 2. Compute the cryptographic one-time token
    token = default_token_generator.make_token(user)

    # 3. Point to the live frontend reset page
    frontend_domain = (getattr(settings, "FRONTEND_DOMAIN", "") or "").rstrip("/")
    frontend_reset_url = f"{frontend_domain}/reset-password?uid={uid}&token={token}"

    subject = "Reset Your Password"
    message = (
        f"Hi {user.name or user.username},\n\n"
        f"We received a request to reset your password. "
        f"Click the link below to set a new password:\n\n"
        f"{frontend_reset_url}\n\n"
        f"This link will expire after 24 hours.\n\n"
        f"If you did not request a password reset, please ignore this email."
    )

    # Don't let a mail failure turn the reset request into a 500
    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
    except Exception as exc:  # noqa: BLE001 - SMTP or HTTP API failure
        logger.error("Password reset email to %s failed: %s", user.email, exc)
