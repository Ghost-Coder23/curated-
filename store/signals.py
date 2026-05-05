import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from .models import Order, OrderPaymentUpdate, OrderStatusUpdate, Product, Review

logger = logging.getLogger(__name__)


def _status_label(status):
    return dict(Order.STATUS_CHOICES).get(status, 'Unknown')


def _build_order_notification(order, previous_status, new_status, note, created):
    current_label = _status_label(new_status)
    previous_label = _status_label(previous_status) if previous_status else None
    customer_name = (order.first_name or '').strip() or 'Customer'

    if created:
        subject = f'Order confirmation for {order.tracking_number}'
        headline = 'Your order has been received and is now pending fulfillment.'
    else:
        subject = f'Your order {order.tracking_number} is now {current_label}'
        headline = f'Your order status has been updated to {current_label}.'

    lines = [
        f'Hello {customer_name},',
        '',
        headline,
    ]

    if previous_label and not created:
        lines.append(f'Previous status: {previous_label}')

    lines.extend([
        f'Current status: {current_label}',
    ])

    lines.extend([
        f'Payment method: {order.get_payment_method_display()}',
        f'Payment status: {order.get_payment_status_display()}',
    ])

    if note:
        lines.extend(['', note])

    lines.extend([
        '',
        f'Tracking number: {order.tracking_number}',
        f'Track your order: {reverse("order_tracking")}',
    ])

    return subject, '\n'.join(lines)


def _payment_status_label(status):
    return dict(Order.PAYMENT_STATUS_CHOICES).get(status, 'Unknown')


def _build_payment_notification(order, previous_status, new_status, note, created):
    current_label = _payment_status_label(new_status)
    previous_label = _payment_status_label(previous_status) if previous_status else None
    customer_name = (order.first_name or '').strip() or 'Customer'

    if created:
        subject = f'Payment request received for {order.tracking_number}'
        headline = 'Your order has been received and your mobile payment is pending verification.'
    else:
        subject = f'Your payment for {order.tracking_number} is now {current_label}'
        headline = f'Your payment status has been updated to {current_label}.'

    lines = [
        f'Hello {customer_name},',
        '',
        headline,
    ]

    if previous_label and not created:
        lines.append(f'Previous payment status: {previous_label}')

    lines.extend([
        f'Current payment status: {current_label}',
    ])

    if note:
        lines.extend(['', note])

    lines.extend([
        '',
        f'Tracking number: {order.tracking_number}',
        f'Track your order: {reverse("order_tracking")}',
    ])

    return subject, '\n'.join(lines)


@receiver(pre_save, sender=Order)
def cache_order_status(sender, instance, **kwargs):
    if not instance.pk:
        instance._old_status = None
        return

    original = sender.objects.only('status').filter(pk=instance.pk).first()
    instance._old_status = original.status if original else None


@receiver(pre_save, sender=Order)
def cache_order_payment_status(sender, instance, **kwargs):
    if not instance.pk:
        instance._old_payment_status = None
        return

    original = sender.objects.only('payment_status').filter(pk=instance.pk).first()
    instance._old_payment_status = original.payment_status if original else None


@receiver(post_save, sender=Order)
def record_order_status_update(sender, instance, created, **kwargs):
    old_status = getattr(instance, '_old_status', None)
    status_changed = created or old_status != instance.status

    if not status_changed:
        return

    actor = getattr(instance, '_status_actor', None)
    note = (getattr(instance, '_status_note', '') or '').strip()
    notify_customer = getattr(instance, '_notify_customer', True)
    previous_status = None if created else old_status
    default_note = 'Order placed at checkout.' if created else f'Status updated to {_status_label(instance.status)}.'

    history = OrderStatusUpdate.objects.create(
        order=instance,
        previous_status=previous_status,
        new_status=instance.status,
        note=note or default_note,
        changed_by=actor if getattr(actor, 'pk', None) else None,
    )

    if not notify_customer or not instance.email:
        return

    try:
        subject, body = _build_order_notification(
            instance,
            previous_status,
            instance.status,
            history.note,
            created,
        )
        send_mail(subject, body, getattr(settings, 'DEFAULT_FROM_EMAIL', None), [instance.email])
    except Exception:
        logger.exception('Failed to send order notification for %s', instance.tracking_number)
        return

    history.customer_notified_at = timezone.now()
    history.save(update_fields=['customer_notified_at'])


@receiver(post_save, sender=Order)
def record_order_payment_update(sender, instance, created, **kwargs):
    old_status = getattr(instance, '_old_payment_status', None)
    status_changed = created or old_status != instance.payment_status

    if not status_changed:
        return

    actor = getattr(instance, '_payment_actor', None)
    note = (getattr(instance, '_payment_note', '') or '').strip()
    notify_customer = getattr(instance, '_payment_notify_customer', True)
    previous_status = None if created else old_status
    default_note = 'Mobile payment request submitted.' if created else f'Payment status updated to {_payment_status_label(instance.payment_status)}.'

    history = OrderPaymentUpdate.objects.create(
        order=instance,
        previous_status=previous_status,
        new_status=instance.payment_status,
        note=note or default_note,
        changed_by=actor if getattr(actor, 'pk', None) else None,
    )

    if created or not notify_customer or not instance.email:
        return

    try:
        subject, body = _build_payment_notification(
            instance,
            previous_status,
            instance.payment_status,
            history.note,
            created,
        )
        send_mail(subject, body, getattr(settings, 'DEFAULT_FROM_EMAIL', None), [instance.email])
    except Exception:
        logger.exception('Failed to send payment notification for %s', instance.tracking_number)
        return

    history.customer_notified_at = timezone.now()
    history.save(update_fields=['customer_notified_at'])
