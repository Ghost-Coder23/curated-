from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.admin import AdminSite
from django.db.models import Count, Prefetch, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.utils import timezone

from .models import ContactMessage, Order, SupportReply


def _support_thread_queryset():
    return ContactMessage.objects.select_related('user').prefetch_related(
        Prefetch('replies', queryset=SupportReply.objects.select_related('sender_user'))
    )


class CuratedAdminSite(AdminSite):
    site_header = 'Curated Admin'
    site_title = 'Curated Admin'
    index_title = 'Operations Dashboard'
    index_template = 'admin/curated_index.html'
    enable_nav_sidebar = True

    def _build_dashboard_context(self):
        today = timezone.localdate()
        start_date = today - timedelta(days=6)
        trend_days = [start_date + timedelta(days=offset) for offset in range(7)]

        order_day_counts = {
            row['day']: row['count']
            for row in (
                Order.objects.filter(created_at__date__gte=start_date, created_at__date__lte=today)
                .annotate(day=TruncDate('created_at'))
                .values('day')
                .annotate(count=Count('id'))
            )
        }
        support_day_counts = {
            row['day']: row['count']
            for row in (
                ContactMessage.objects.filter(created_at__date__gte=start_date, created_at__date__lte=today)
                .annotate(day=TruncDate('created_at'))
                .values('day')
                .annotate(count=Count('id'))
            )
        }

        peak_daily = max(
            (
                max(order_day_counts.get(day, 0), support_day_counts.get(day, 0))
                for day in trend_days
            ),
            default=0,
        ) or 1

        dashboard_trend = []
        for day in trend_days:
            orders_count = order_day_counts.get(day, 0)
            support_count = support_day_counts.get(day, 0)
            dashboard_trend.append({
                'label': day.strftime('%a'),
                'date_label': day.strftime('%b %d'),
                'orders': orders_count,
                'support': support_count,
                'orders_height': max(0, round((orders_count / peak_daily) * 100)) if orders_count else 0,
                'support_height': max(0, round((support_count / peak_daily) * 100)) if support_count else 0,
            })

        order_stats = Order.objects.aggregate(
            total_orders=Count('id'),
            total_revenue=Sum('total'),
            delivered_orders=Count('id', filter=Q(status='delivered')),
            pending_orders=Count('id', filter=Q(status='pending')),
            processing_orders=Count('id', filter=Q(status='processing')),
            shipped_orders=Count('id', filter=Q(status='shipped')),
            cancelled_orders=Count('id', filter=Q(status='cancelled')),
            payment_pending_orders=Count('id', filter=Q(payment_status='pending')),
            payment_paid_orders=Count('id', filter=Q(payment_status='paid')),
            payment_failed_orders=Count('id', filter=Q(payment_status='failed')),
            payment_refunded_orders=Count('id', filter=Q(payment_status='refunded')),
        )
        total_orders = order_stats['total_orders'] or 0
        total_revenue = order_stats['total_revenue'] or Decimal('0')
        average_order_value = (total_revenue / total_orders).quantize(Decimal('0.01')) if total_orders else Decimal('0')
        delivered_orders = order_stats['delivered_orders'] or 0
        fulfillment_rate = round((delivered_orders / total_orders) * 100) if total_orders else 0

        order_status_counts = {
            'pending': order_stats['pending_orders'] or 0,
            'processing': order_stats['processing_orders'] or 0,
            'shipped': order_stats['shipped_orders'] or 0,
            'delivered': order_stats['delivered_orders'] or 0,
            'cancelled': order_stats['cancelled_orders'] or 0,
        }
        payment_status_counts = {
            'pending': order_stats['payment_pending_orders'] or 0,
            'paid': order_stats['payment_paid_orders'] or 0,
            'failed': order_stats['payment_failed_orders'] or 0,
            'refunded': order_stats['payment_refunded_orders'] or 0,
        }

        order_status_palette = {
            'pending': '#f59e0b',
            'processing': '#2d9c47',
            'shipped': '#0f766e',
            'delivered': '#3b82f6',
            'cancelled': '#ef4444',
        }
        payment_status_palette = {
            'pending': '#f59e0b',
            'paid': '#2d9c47',
            'failed': '#ef4444',
            'refunded': '#3b82f6',
        }

        def build_status_rows(choices, counts, palette):
            rows = []
            for value, label in choices:
                count = counts.get(value, 0)
                width = round((count / total_orders) * 100) if total_orders else 0
                rows.append({
                    'slug': value.replace('_', '-'),
                    'label': label,
                    'value': count,
                    'width': max(0, width if count else 0),
                    'color': palette.get(value, '#737373'),
                })
            return rows

        dashboard_order_status = build_status_rows(Order.STATUS_CHOICES, order_status_counts, order_status_palette)
        dashboard_payment_status = build_status_rows(Order.PAYMENT_STATUS_CHOICES, payment_status_counts, payment_status_palette)

        support_stats = ContactMessage.objects.aggregate(
            total_support=Count('id'),
            open_support=Count('id', filter=Q(status='open')),
            waiting_support=Count('id', filter=Q(status='waiting_customer')),
            resolved_support=Count('id', filter=Q(status='resolved')),
        )
        support_total_count = support_stats['total_support'] or 0
        support_open_count = support_stats['open_support'] or 0
        support_waiting_customer_count = support_stats['waiting_support'] or 0
        support_resolved_count = support_stats['resolved_support'] or 0
        support_active_count = support_total_count - support_resolved_count
        orders_today = order_day_counts.get(today, 0)
        support_today = support_day_counts.get(today, 0)
        pending_orders = order_stats['pending_orders'] or 0
        processing_orders = order_stats['processing_orders'] or 0
        pending_payments = order_stats['payment_pending_orders'] or 0
        paid_payments = order_stats['payment_paid_orders'] or 0

        recent_orders = Order.objects.select_related('user').order_by('-created_at')[:8]
        active_threads = _support_thread_queryset().exclude(status='resolved').order_by('-updated_at')[:8]

        dashboard_metrics = [
            {
                'label': 'Total Orders',
                'value': total_orders,
                'meta': f'{processing_orders} processing right now',
            },
            {
                'label': 'Total Revenue',
                'value': f'${total_revenue:,.2f}',
                'meta': 'All orders, all time',
            },
            {
                'label': 'Pending Orders',
                'value': pending_orders,
                'meta': 'Waiting to move through the workflow',
            },
            {
                'label': 'Pending Payments',
                'value': pending_payments,
                'meta': 'Mobile payment confirmations still needed',
            },
            {
                'label': 'Open Chats',
                'value': support_active_count,
                'meta': f'{support_open_count} waiting on you',
            },
            {
                'label': 'Waiting on Customer',
                'value': support_waiting_customer_count,
                'meta': 'Threads that need a customer reply',
            },
        ]

        return {
            'dashboard_trend': dashboard_trend,
            'dashboard_order_status': dashboard_order_status,
            'dashboard_payment_status': dashboard_payment_status,
            'dashboard_metrics': dashboard_metrics,
            'dashboard_today_orders': orders_today,
            'dashboard_today_support': support_today,
            'dashboard_average_order_value': f'${average_order_value:,.2f}',
            'dashboard_fulfillment_rate': fulfillment_rate,
            'dashboard_total_orders': total_orders,
            'dashboard_total_revenue': f'${total_revenue:,.2f}',
            'dashboard_orders_today': orders_today,
            'dashboard_support_today': support_today,
            'dashboard_support_total_count': support_total_count,
            'dashboard_support_open_count': support_open_count,
            'dashboard_support_waiting_customer_count': support_waiting_customer_count,
            'dashboard_support_resolved_count': support_resolved_count,
            'dashboard_support_active_count': support_active_count,
            'dashboard_pending_orders': pending_orders,
            'dashboard_processing_orders': processing_orders,
            'dashboard_pending_payments': pending_payments,
            'dashboard_paid_payments': paid_payments,
            'dashboard_recent_orders': recent_orders,
            'dashboard_active_threads': active_threads,
        }

    def index(self, request, extra_context=None):
        if request.method == 'POST':
            action = request.POST.get('action')
            thread_id = request.POST.get('thread_id')
            if action == 'resolve_chat' and thread_id:
                support_thread = get_object_or_404(ContactMessage, pk=thread_id)
                if support_thread.status != 'resolved':
                    support_thread.status = 'resolved'
                    if support_thread.responded_at is None:
                        support_thread.responded_at = timezone.now()
                    support_thread.save(update_fields=['status', 'responded_at', 'updated_at'])
                    messages.success(request, 'Support chat marked as resolved.')
                return redirect('admin:index')

        context = {
            **self.each_context(request),
            'title': self.index_title,
            'subtitle': None,
            'app_list': self.get_app_list(request),
            **self._build_dashboard_context(),
            **(extra_context or {}),
        }

        request.current_app = self.name
        return TemplateResponse(
            request,
            self.index_template or 'admin/index.html',
            context,
        )


curated_admin_site = CuratedAdminSite(name='admin')
