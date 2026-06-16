"""
billing_service.py — Stripe subscription management for LooperVoice IVR.

Billing model:
  - One Stripe Customer per Club (created on first IVR activation)
  - One Stripe Subscription per active Course IVR ($29/month)
  - Subscriptions are created with proration so the first charge covers
    only the remaining days in the current billing period
  - Cancellation is set to cancel_at_period_end=True so service runs
    until the already-paid period ends

Stripe API references:
  Customers:     https://stripe.com/docs/api/customers
  Subscriptions: https://stripe.com/docs/api/subscriptions
  PaymentMethods:https://stripe.com/docs/api/payment_methods
  Setup Intents: https://stripe.com/docs/api/setup_intents
  Billing Portal:https://stripe.com/docs/api/customer_portal
"""

from datetime import datetime, timezone
from loguru import logger

import stripe

from config import settings

stripe.api_key = settings.STRIPE_SECRET_KEY


class BillingError(Exception):
    def __init__(self, message: str, stripe_code: str | None = None):
        super().__init__(message)
        self.stripe_code = stripe_code


class BillingService:

    # ── Customer ──────────────────────────────────────────────────────────────

    def get_or_create_customer(self, club_name: str, billing_email: str) -> str:
        """Create a Stripe Customer for the club if one doesn't exist yet.

        The caller is responsible for persisting the returned customer_id
        to club.stripe_customer_id in the DB.

        Stripe docs: https://stripe.com/docs/api/customers/create
        """
        logger.info(f"Stripe: creating customer for club '{club_name}'")
        try:
            customer = stripe.Customer.create(
                name=club_name,
                email=billing_email,
                metadata={"source": "loopervoice"},
            )
            logger.info(f"Stripe: created customer {customer.id}")
            return customer.id
        except stripe.StripeError as e:
            raise BillingError(f"Failed to create Stripe customer: {e.user_message}", stripe_code=e.code)

    def get_payment_method(self, stripe_customer_id: str) -> dict | None:
        """Return the default card details for a customer, or None if no card on file.

        Used to populate card_last4 and card_brand in billing preview responses.
        Stripe docs: https://stripe.com/docs/api/payment_methods/list
        """
        try:
            methods = stripe.PaymentMethod.list(
                customer=stripe_customer_id,
                type="card",
                limit=1,
            )
            if not methods.data:
                return None
            pm = methods.data[0]
            return {
                "card_last4": pm.card.last4,
                "card_brand": pm.card.brand,
                "payment_method_id": pm.id,
            }
        except stripe.StripeError as e:
            logger.warning(f"Stripe: could not fetch payment method: {e.user_message}")
            return None

    def has_payment_method(self, stripe_customer_id: str) -> bool:
        """Return True if the customer has at least one card on file."""
        return self.get_payment_method(stripe_customer_id) is not None

    # ── Subscriptions ─────────────────────────────────────────────────────────

    def create_subscription(self, stripe_customer_id: str, course_name: str) -> dict:
        """Create a $29/month subscription for one course IVR.

        Uses the pre-created LOOPERVOICE_PRICE_ID from the Stripe dashboard.
        proration_behavior='create_prorations' ensures the first invoice
        only charges for the remaining days in the current month.

        Returns: { subscription_id, prorated_charge, next_billing_date }
        Stripe docs: https://stripe.com/docs/api/subscriptions/create
        """
        if not settings.LOOPERVOICE_PRICE_ID:
            logger.warning("LOOPERVOICE_PRICE_ID not set — skipping Stripe subscription")
            return {
                "subscription_id": None,
                "prorated_charge": _calculate_proration(29.00),
                "next_billing_date": _next_billing_date(),
            }

        logger.info(f"Stripe: creating subscription for course '{course_name}' (customer={stripe_customer_id})")
        try:
            sub = stripe.Subscription.create(
                customer=stripe_customer_id,
                items=[{"price": settings.LOOPERVOICE_PRICE_ID}],
                proration_behavior="create_prorations",
                metadata={"course_name": course_name, "source": "loopervoice"},
                payment_behavior="default_incomplete",
                expand=["latest_invoice.payment_intent"],
            )
            period_end = datetime.fromtimestamp(sub.current_period_end, tz=timezone.utc)
            logger.info(f"Stripe: subscription {sub.id} created, period ends {period_end.date()}")
            return {
                "subscription_id": sub.id,
                "prorated_charge": _calculate_proration(29.00),
                "next_billing_date": period_end.strftime("%Y-%m-%d"),
            }
        except stripe.CardError as e:
            raise BillingError(f"Card declined: {e.user_message}", stripe_code=e.code)
        except stripe.StripeError as e:
            raise BillingError(f"Stripe error: {e.user_message}", stripe_code=e.code)

    def cancel_subscription(self, subscription_id: str) -> str:
        """Cancel a subscription at the end of the current billing period.

        The course IVR remains active until the period ends (already paid for).
        Returns the service_end_date as a YYYY-MM-DD string.

        Stripe docs: https://stripe.com/docs/api/subscriptions/update
        """
        if not subscription_id:
            return _next_billing_date()

        logger.info(f"Stripe: cancelling subscription {subscription_id} at period end")
        try:
            sub = stripe.Subscription.modify(
                subscription_id,
                cancel_at_period_end=True,
            )
            period_end = datetime.fromtimestamp(sub.current_period_end, tz=timezone.utc)
            logger.info(f"Stripe: subscription {subscription_id} will end {period_end.date()}")
            return period_end.strftime("%Y-%m-%d")
        except stripe.StripeError as e:
            logger.error(f"Stripe cancel failed: {e.user_message}")
            raise BillingError(f"Failed to cancel subscription: {e.user_message}", stripe_code=e.code)

    # ── Billing Setup Portal ──────────────────────────────────────────────────

    def create_billing_setup_url(self, stripe_customer_id: str, return_url: str) -> str:
        """Create a Stripe Customer Portal session URL.

        The Angular POS redirects to this URL when the admin needs to add/update
        their payment method. After completing, Stripe redirects back to return_url.

        Stripe docs: https://stripe.com/docs/api/customer_portal/sessions/create
        """
        logger.info(f"Stripe: creating billing portal session for customer {stripe_customer_id}")
        try:
            session = stripe.billing_portal.Session.create(
                customer=stripe_customer_id,
                return_url=return_url,
            )
            return session.url
        except stripe.StripeError as e:
            raise BillingError(f"Failed to create billing portal: {e.user_message}", stripe_code=e.code)


# ── Module-level singleton ────────────────────────────────────────────────────

billing_service = BillingService()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _calculate_proration(monthly_cost: float) -> float:
    today = datetime.utcnow()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    days_in_month = (next_month - today.replace(day=1)).days
    days_remaining = (next_month - today).days
    return round((monthly_cost / days_in_month) * days_remaining, 2)


def _next_billing_date() -> str:
    today = datetime.utcnow()
    if today.month == 12:
        next_bill = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_bill = today.replace(month=today.month + 1, day=1)
    return next_bill.strftime("%Y-%m-%d")
