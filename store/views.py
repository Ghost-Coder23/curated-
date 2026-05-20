import json
from decimal import Decimal
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Prefetch, Q
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .forms import CheckoutForm, ContactMessageForm, SavedAddressForm, SupportLookupForm, SupportReplyForm, SupportStartForm
from .models import (
    Category,
    ContactMessage,
    Order,
    OrderItem,
    OrderPaymentUpdate,
    OrderStatusUpdate,
    Product,
    Review,
    SavedAddress,
    SupportReply,
    WishlistItem,
)
from paynow import Paynow


def _get_checkout_defaults(user):
    defaults = {
        'email': '',
        'phone_number': '',
        'payment_method': 'ecocash',
    }

    if user.is_authenticated:
        defaults['email'] = user.email or ''

    return defaults


def _normalize_mobile_number(phone_number):
    digits = ''.join(ch for ch in (phone_number or '').strip() if ch.isdigit())

    if digits.startswith('0'):
        digits = '263' + digits[1:]
    elif not digits.startswith('263'):
        raise ValidationError('Enter a valid Zimbabwe mobile number, like 0771234567 or 263771234567.')

    if len(digits) != 12:
        raise ValidationError('Enter a valid Zimbabwe mobile number, like 0771234567 or 263771234567.')

    return digits


def _build_paynow_urls(request, reference):
    return_url = request.build_absolute_uri(reverse('paynow_return'))
    result_url = request.build_absolute_uri(reverse('paynow_ipn'))
    query = urlencode({'reference': reference})
    return f'{return_url}?{query}', result_url


def _get_paynow_merchant_email():
    merchant_email = getattr(settings, 'PAYNOW_MERCHANT_EMAIL', '').strip()
    if not merchant_email:
        raise ValueError(
            'PayNow merchant email is not configured. Set PAYNOW_MERCHANT_EMAIL to the email address '
            'registered with your PayNow integration.'
        )
    return merchant_email


def _safe_next_url(request, value):
    if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return value
    return ''


def _support_thread_queryset():
    return ContactMessage.objects.select_related('user').prefetch_related(
        Prefetch('replies', queryset=SupportReply.objects.select_related('sender_user'))
    )


def _support_threads_for_user(user):
    user_email = (user.email or '').strip()
    query = Q(user=user)
    if user_email:
        query |= Q(user__isnull=True, email__iexact=user_email)
    return _support_thread_queryset().filter(query).order_by('-updated_at')


def _support_active_thread_for_user(user):
    return _support_threads_for_user(user).exclude(status='resolved').first()


def _get_support_thread(reference_code):
    return _support_thread_queryset().filter(reference_code__iexact=reference_code.strip()).first()


def _support_thread_access(request, thread, lookup_email=''):
    if request.user.is_staff:
        return True

    if request.user.is_authenticated:
        if thread.user_id == request.user.id:
            return True
        if thread.user_id is None and request.user.email and thread.email.lower() == request.user.email.lower():
            return True
        return False

    if lookup_email and thread.email.lower() == lookup_email.lower():
        return True

    return False


def _support_thread_path(thread, lookup_email=''):
    url = reverse('support_thread', args=[thread.reference_code])
    if lookup_email:
        return f"{url}?{urlencode({'email': lookup_email})}"
    return url


def _support_display_name(user, fallback_name=''):
    if user and getattr(user, 'pk', None):
        return user.get_full_name() or user.username
    return fallback_name


def _create_support_reply(thread, *, sender_role, message, sender_user=None, sender_name=''):
    reply = SupportReply.objects.create(
        thread=thread,
        sender_user=sender_user if getattr(sender_user, 'pk', None) else None,
        sender_name=sender_name,
        sender_role=sender_role,
        message=message,
    )

    if sender_role == 'admin':
        if thread.status != 'waiting_customer':
            thread.status = 'waiting_customer'
        if thread.responded_at is None:
            thread.responded_at = timezone.now()
        thread.save(update_fields=['status', 'responded_at', 'updated_at'])
    else:
        if thread.status != 'open':
            thread.status = 'open'
        thread.save(update_fields=['status', 'updated_at'])

    return reply


def _notify_support_staff(thread, reply):
    send_mail(
        subject=f"[Curated Support] {thread.reference_code} - {thread.subject}",
        message=(
            f"Conversation: {thread.reference_code}\n"
            f"Customer: {thread.name} <{thread.email}>\n"
            f"Subject: {thread.subject}\n"
            f"Status: {thread.get_status_display()}\n\n"
            f"Latest message from {reply.sender_name}:\n{reply.message}\n\n"
            f"Open chat: {reverse('admin:index')}"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[settings.CONTACT_RECEIVER_EMAIL],
        fail_silently=True,
    )


def _notify_support_customer(thread, reply):
    send_mail(
        subject=f"Curated support update for {thread.reference_code}",
        message=(
            f"Hello {thread.name},\n\n"
            f"We replied to your support chat #{thread.reference_code}.\n\n"
            f"{reply.message}\n\n"
            f"Continue the conversation here: {reverse('support_thread', args=[thread.reference_code])}\n"
            f"If you are not logged in, use the same email address: {thread.email}\n"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[thread.email],
        fail_silently=True,
    )


# ─── Template Views ──────────────────────────────────────────────────────────

def home(request):
    featured = Product.objects.all()[:8]
    deals = Product.objects.filter(is_deal=True)[:4]
    return render(request, 'store/home.html', {'featured': featured, 'deals': deals})


def shop(request):
    products = Product.objects.all()
    category_slug = request.GET.get('category', 'all')
    search = request.GET.get('search', '')
    price_range = request.GET.get('price', 'all')
    sort_by = request.GET.get('sort', 'default')

    if category_slug and category_slug != 'all':
        products = products.filter(category__slug=category_slug)

    if search:
        products = products.filter(name__icontains=search)

    if price_range == 'under10':
        products = products.filter(price__lt=10)
    elif price_range == '10to30':
        products = products.filter(price__gte=10, price__lte=30)
    elif price_range == 'over30':
        products = products.filter(price__gt=30)

    if sort_by == 'price-asc':
        products = products.order_by('price')
    elif sort_by == 'price-desc':
        products = products.order_by('-price')
    elif sort_by == 'rating':
        products = products.order_by('-rating')

    categories = Category.objects.all()
    return render(request, 'store/shop.html', {
        'products': products,
        'categories': categories,
        'current_category': category_slug,
        'search': search,
        'price_range': price_range,
        'sort_by': sort_by,
        'count': products.count(),
    })


def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    reviews = Review.objects.filter(product=product).order_by('-created_at')
    related = Product.objects.filter(category=product.category).exclude(pk=pk)[:4]
    user_review = None
    review_rating = '5'
    review_comment = ''

    if request.user.is_authenticated:
        user_review = Review.objects.filter(product=product, user=request.user).first()
        if user_review:
            review_rating = str(user_review.rating)
            review_comment = user_review.comment
    
    if request.method == 'POST':
        if request.user.is_authenticated:
            review_rating = request.POST.get('rating', review_rating).strip()
            review_comment = request.POST.get('comment', '').strip()

            try:
                rating = int(review_rating)
            except (TypeError, ValueError):
                rating = None

            if rating not in range(1, 6):
                messages.error(request, 'Please choose a rating from 1 to 5.')
            elif not review_comment:
                messages.error(request, 'Please add a comment to submit a review.')
            else:
                if user_review:
                    if user_review.rating == rating and user_review.comment == review_comment:
                        messages.info(request, 'Your review is already up to date.')
                    else:
                        user_review.rating = rating
                        user_review.comment = review_comment
                        user_review.user_name = request.user.get_full_name() or request.user.username
                        user_review.save()
                        messages.success(request, 'Review updated!')
                    return redirect('product_detail', pk=pk)

                Review.objects.create(
                    product=product,
                    user=request.user,
                    user_name=request.user.get_full_name() or request.user.username,
                    rating=rating,
                    comment=review_comment,
                )
                messages.success(request, 'Review submitted!')
                return redirect('product_detail', pk=pk)
        else:
            messages.error(request, 'Please sign in to leave a review.')

    return render(request, 'store/product_detail.html', {
        'product': product,
        'reviews': reviews,
        'related': related,
        'user_review': user_review,
        'review_rating': review_rating,
        'review_comment': review_comment,
    })


def cart_page(request):
    cart = request.session.get('cart', {})
    items = list(cart.values())
    total_price = sum(float(item['price']) * item['quantity'] for item in items)
    return render(request, 'store/cart.html', {
        'items': items,
        'total_price': total_price,
        'grand_total': total_price,
    })
 
 
def checkout(request):
    cart = request.session.get('cart', {})
    if not cart:
        return redirect('cart')

    items = list(cart.values())
    total_price = sum(float(item['price']) * item['quantity'] for item in items)
    grand_total = total_price
    initial_values = _get_checkout_defaults(request.user)
    form = CheckoutForm(initial=initial_values)

    if request.method == 'POST':
        form = CheckoutForm(request.POST, initial=initial_values)
        if form.is_valid():
            email = form.cleaned_data['email'].strip()
            phone_number = form.cleaned_data['phone_number']
            payment_method = form.cleaned_data['payment_method']

            # Create the order and hand the customer off to PayNow mobile checkout.
            order = Order(
                user=request.user if request.user.is_authenticated else None,
                email=email,
                first_name='',
                last_name='',
                address='',
                city='',
                zip_code='',
                country='',
                total=Decimal(str(grand_total)),
                payment_method=payment_method,
                payment_status='pending',
                payment_phone=phone_number,
                payment_reference='',
            )
            order._status_actor = request.user if request.user.is_authenticated else None
            order._status_note = f'Payment prompt sent via {dict(Order.PAYMENT_METHOD_CHOICES).get(payment_method, "mobile money")} checkout.'
            order._payment_actor = request.user if request.user.is_authenticated else None
            order._payment_note = f'Payment prompt sent to {phone_number} via {dict(Order.PAYMENT_METHOD_CHOICES).get(payment_method, "mobile money")}.'
            order.save()  # Save FIRST to get PK!

            # Create order items once the order has a primary key.
            for item in items:
                try:
                    product = Product.objects.get(pk=item['id'])
                except Product.DoesNotExist:
                    product = None
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    product_name=item['name'],
                    price=Decimal(str(item['price'])),
                    quantity=item['quantity'],
                )

            return_url, result_url = _build_paynow_urls(request, order.tracking_number)
            pn = Paynow(
                settings.PAYNOW_INTEGRATION_ID,
                settings.PAYNOW_INTEGRATION_KEY,
                return_url,
                result_url,
            )
            try:
                merchant_email = _get_paynow_merchant_email()
            except ValueError as exc:
                order.delete()
                messages.error(request, str(exc))
                return render(request, 'store/checkout.html', {
                    'items': items,
                    'total_price': total_price,
                    'grand_total': grand_total,
                    'form': form,
                })

            payment = pn.create_payment(order.tracking_number, merchant_email)
            payment.add('Order Items', float(grand_total))
            payment.auth_email = merchant_email

            try:
                response = pn.send_mobile(payment, phone_number, payment_method)
            except Exception as exc:
                order.delete()
                messages.error(request, f'Could not send the payment prompt: {exc}')
            else:
                if response.success:
                    order.paynow_poll_url = response.poll_url
                    order.payment_reference = order.tracking_number
                    order.save(update_fields=['paynow_poll_url', 'payment_reference'])
                    request.session['cart'] = {}
                    request.session['last_order_id'] = order.id
                    return redirect(f"{reverse('paynow_return')}?{urlencode({'reference': order.tracking_number})}")

                order.delete()
                response_data = getattr(response, 'data', {}) if hasattr(response, 'data') else {}
                error_message = response_data.get('error') if isinstance(response_data, dict) else None
                if not error_message:
                    error_message = getattr(response, 'status', 'unknown error')
                messages.error(request, f'Could not send the payment prompt: {error_message}')

    return render(request, 'store/checkout.html', {
        'items': items,
        'total_price': total_price,
        'grand_total': grand_total,
        'form': form,
    })


def order_success(request):
    order_id = request.session.get('last_order_id')
    order = None
    if order_id:
        try:
            order = Order.objects.get(pk=order_id)
        except Order.DoesNotExist:
            pass
    return render(request, 'store/order_success.html', {'order': order})


def _build_tracking_steps(status):
    status_order = ['pending', 'processing', 'delivered']
    current_idx = status_order.index(status) if status in status_order else 0
    return [
        {'label': label.capitalize(), 'active': i <= current_idx}
        for i, label in enumerate(status_order)
    ]


def order_tracking(request):
    order = None
    error = None
    tracking_number = request.GET.get('tracking_number', '').strip() if request.method == 'GET' else ''
    lookup_email = request.GET.get('email', '').strip() if request.method == 'GET' else ''
    order_steps = []
    is_cancelled = False
    can_view_sensitive_details = False

    if request.method == 'POST':
        tracking_number = request.POST.get('tracking_number', '').strip()
        lookup_email = request.POST.get('email', '').strip()
        if not tracking_number:
            error = 'Please enter a tracking number.'

    if tracking_number and not error:
        status_updates_prefetch = Prefetch(
            'status_updates',
            queryset=OrderStatusUpdate.objects.select_related('changed_by'),
        )
        payment_updates_prefetch = Prefetch(
            'payment_updates',
            queryset=OrderPaymentUpdate.objects.select_related('changed_by'),
        )
        order = Order.objects.prefetch_related('items', status_updates_prefetch, payment_updates_prefetch).filter(tracking_number=tracking_number).first()

        if not order:
            error = 'No order found with those details.'
        else:
            if request.user.is_authenticated:
                owns_order = order.user_id == request.user.id
                matching_guest_order = (
                    order.user_id is None
                    and request.user.email
                    and order.email.lower() == request.user.email.lower()
                )
                if owns_order or matching_guest_order:
                    can_view_sensitive_details = True
                else:
                    order = None
                    error = 'No order found with those details.'
            else:
                if not lookup_email:
                    order = None
                    error = 'Please enter the email used for the order.'
                elif order.email.lower() == lookup_email.lower():
                    can_view_sensitive_details = False
                else:
                    order = None
                    error = 'No order found with those details.'

    if order:
        is_cancelled = order.status == 'cancelled'
        if not is_cancelled:
            order_steps = _build_tracking_steps(order.status)

    status_updates = order.status_updates.all() if order else []
    payment_updates = order.payment_updates.all() if order else []

    return render(request, 'store/order_tracking.html', {
        'order': order,
        'error': error,
        'order_steps': order_steps,
        'status_updates': status_updates,
        'payment_updates': payment_updates,
        'tracking_number': tracking_number,
        'lookup_email': lookup_email,
        'is_cancelled': is_cancelled,
        'can_view_sensitive_details': can_view_sensitive_details,
    })


def deals(request):
    products = Product.objects.filter(is_deal=True)
    return render(request, 'store/deals.html', {'products': products})


def contact(request):
    if request.user.is_authenticated:
        support_threads = _support_threads_for_user(request.user)
        current_thread = _support_active_thread_for_user(request.user)
        support_start_form = SupportStartForm()
        reply_form = SupportReplyForm()

        if request.method == 'POST':
            action = request.POST.get('action', 'reply' if current_thread else 'start_chat')

            if action == 'reply' and current_thread:
                reply_form = SupportReplyForm(request.POST)
                if reply_form.is_valid():
                    sender_name = _support_display_name(
                        request.user,
                        request.user.get_full_name() or request.user.username,
                    )
                    reply = _create_support_reply(
                        current_thread,
                        sender_role='customer',
                        sender_user=request.user,
                        sender_name=sender_name,
                        message=reply_form.cleaned_data['message'].strip(),
                    )
                    _notify_support_staff(current_thread, reply)
                    messages.success(request, 'Reply sent.')
                    return redirect('support')
            else:
                support_start_form = SupportStartForm(request.POST)
                if support_start_form.is_valid():
                    thread = ContactMessage.objects.create(
                        user=request.user,
                        name=request.user.get_full_name() or request.user.username,
                        email=request.user.email or '',
                        subject=support_start_form.cleaned_data['subject'],
                        message=support_start_form.cleaned_data['message'].strip(),
                        status='open',
                    )
                    initial_reply = _create_support_reply(
                        thread,
                        sender_role='customer',
                        sender_user=request.user,
                        sender_name=thread.name,
                        message=thread.message,
                    )
                    _notify_support_staff(thread, initial_reply)
                    messages.success(request, 'Your support chat is open.')
                    return redirect('support')

        return render(request, 'store/contact.html', {
            'support_mode': 'direct',
            'current_thread': current_thread,
            'current_messages': current_thread.replies.all() if current_thread else [],
            'support_start_form': support_start_form,
            'reply_form': reply_form,
            'support_total_count': support_threads.count(),
            'support_open_count': support_threads.exclude(status='resolved').count(),
            'support_resolved_count': support_threads.filter(status='resolved').count(),
        })

    contact_form = ContactMessageForm()
    lookup_form = SupportLookupForm(initial={
        'reference_code': request.GET.get('reference_code', ''),
        'email': request.GET.get('email', ''),
    })

    if request.method == 'POST':
        action = request.POST.get('action', 'start_chat')

        if action == 'lookup_chat':
            lookup_form = SupportLookupForm(request.POST)
            if lookup_form.is_valid():
                reference_code = lookup_form.cleaned_data['reference_code']
                email = lookup_form.cleaned_data['email']
                thread = _get_support_thread(reference_code)
                if not thread or thread.email.lower() != email.lower():
                    messages.error(request, 'No support chat found for those details.')
                else:
                    return redirect(_support_thread_path(thread, lookup_email=email))
        else:
            contact_form = ContactMessageForm(request.POST)
            if contact_form.is_valid():
                thread = contact_form.save(commit=False)
                thread.user = None
                thread.status = 'open'
                thread.save()

                initial_reply = _create_support_reply(
                    thread,
                    sender_role='customer',
                    sender_user=None,
                    sender_name=thread.name,
                    message=thread.message,
                )
                _notify_support_staff(thread, initial_reply)

                messages.success(request, f'Your support chat {thread.reference_code} is open.')
                return redirect(_support_thread_path(thread, lookup_email=thread.email))

    return render(request, 'store/contact.html', {
        'contact_form': contact_form,
        'lookup_form': lookup_form,
    })


def support_thread(request, reference_code):
    thread = get_object_or_404(_support_thread_queryset(), reference_code__iexact=reference_code)
    lookup_email = request.GET.get('email', '').strip() if request.method == 'GET' else request.POST.get('email', '').strip()
    can_access = _support_thread_access(request, thread, lookup_email)
    access_form = SupportLookupForm(initial={'reference_code': thread.reference_code, 'email': lookup_email})
    reply_form = SupportReplyForm()
    messages_list = thread.replies.all()

    if request.method == 'POST':
        action = request.POST.get('action', 'reply')

        if not can_access and action == 'lookup_chat':
            access_form = SupportLookupForm(request.POST)
            if access_form.is_valid():
                lookup_reference = access_form.cleaned_data['reference_code']
                lookup_email = access_form.cleaned_data['email']
                lookup_thread = _get_support_thread(lookup_reference)
                if lookup_thread and lookup_thread.email.lower() == lookup_email.lower():
                    return redirect(_support_thread_path(lookup_thread, lookup_email=lookup_email))
                messages.error(request, 'No support chat found for those details.')
        elif can_access and action == 'reply':
            reply_form = SupportReplyForm(request.POST)
            if reply_form.is_valid():
                sender_role = 'admin' if request.user.is_staff else 'customer'
                sender_user = request.user if request.user.is_authenticated else None
                sender_name = _support_display_name(sender_user, thread.name if sender_role == 'customer' else 'Curated Support')
                reply = _create_support_reply(
                    thread,
                    sender_role=sender_role,
                    sender_user=sender_user,
                    sender_name=sender_name,
                    message=reply_form.cleaned_data['message'].strip(),
                )

                if sender_role == 'admin':
                    _notify_support_customer(thread, reply)
                else:
                    _notify_support_staff(thread, reply)

                messages.success(request, 'Reply sent.')
                return redirect(_support_thread_path(thread, lookup_email=lookup_email if not request.user.is_authenticated else ''))
        elif not can_access:
            messages.error(request, 'Please verify the email address for this chat before replying.')

    return render(request, 'store/support_thread.html', {
        'thread': thread,
        'messages_list': messages_list,
        'can_access': can_access,
        'access_form': access_form,
        'reply_form': reply_form,
        'lookup_email': lookup_email,
        'is_guest': not request.user.is_authenticated,
    })


def faqs(request):
    faqs = [
        {"q": "How quickly is my order processed?", "a": "Orders move forward as soon as your mobile payment is confirmed."},
        {"q": "What is your return policy?", "a": "We offer 30-day returns on all items. Items must be in original condition with tags attached."},
        {"q": "Do I need shipping details?", "a": "No. Checkout only needs your email, phone number, and mobile wallet choice."},
        {"q": "How do I track my order?", "a": "Use your tracking number with your checkout email on the Order Tracking page to see payment and order updates."},
        {"q": "Can I change or cancel my order?", "a": "Orders can be modified or cancelled within 1 hour of placing. Contact us immediately for changes."},
        {"q": "What payment methods do you accept?", "a": "We use PayNow mobile checkout. You can choose EcoCash, OneMoney, InnBucks, or O'mari and enter your phone number to receive a payment prompt."},
    ]
    return render(request, 'store/faqs.html', {'faqs': faqs})


@login_required
def account(request):
    orders = Order.objects.filter(user=request.user).order_by('-created_at')[:5]
    wishlist_count = WishlistItem.objects.filter(user=request.user).count()
    address_qs = SavedAddress.objects.filter(user=request.user).order_by('-is_default', '-updated_at')
    support_threads = _support_thread_queryset().filter(
        Q(user=request.user) | Q(user__isnull=True, email__iexact=request.user.email or '')
    ).order_by('-updated_at')[:5]
    return render(request, 'store/account_dashboard.html', {
        'orders': orders,
        'wishlist_count': wishlist_count,
        'address_count': address_qs.count(),
        'saved_addresses': address_qs[:3],
        'support_threads': support_threads,
        'support_count': support_threads.count(),
    })


@login_required
def orders(request):
    user_orders = (
        Order.objects.filter(user=request.user)
        .prefetch_related('items')
        .order_by('-created_at')
    )
    return render(request, 'store/orders.html', {'orders': user_orders})


@login_required
def wishlist(request):
    wishlist_items = (
        WishlistItem.objects.filter(user=request.user)
        .select_related('product', 'product__category')
        .order_by('-created_at')
    )
    return render(request, 'store/wishlist.html', {'wishlist_items': wishlist_items})


@login_required
@require_POST
def wishlist_toggle(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    wishlist_item, created = WishlistItem.objects.get_or_create(user=request.user, product=product)

    if created:
        messages.success(request, f'{product.name} added to your wishlist.')
    else:
        wishlist_item.delete()
        messages.success(request, f'{product.name} removed from your wishlist.')

    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or ''
    return redirect(next_url or 'wishlist')


@login_required
def addresses(request):
    address_qs = SavedAddress.objects.filter(user=request.user).order_by('-is_default', '-updated_at', '-created_at')
    address_form = SavedAddressForm()

    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        address_id = request.POST.get('address_id')

        if action == 'delete' and address_id:
            address = get_object_or_404(SavedAddress, pk=address_id, user=request.user)
            address.delete()
            messages.success(request, 'Address removed.')
            return redirect('addresses')

        if action == 'default' and address_id:
            address = get_object_or_404(SavedAddress, pk=address_id, user=request.user)
            address_qs.update(is_default=False)
            address.is_default = True
            address.save(update_fields=['is_default'])
            messages.success(request, f'{address.label} is now your default address.')
            return redirect('addresses')

        address_form = SavedAddressForm(request.POST)
        if address_form.is_valid():
            address = address_form.save(commit=False)
            address.user = request.user
            should_be_default = address.is_default or not address_qs.exists()
            if should_be_default:
                address_qs.update(is_default=False)
                address.is_default = True
            address.save()
            messages.success(request, 'Address saved.')
            return redirect('addresses')

    return render(request, 'store/addresses.html', {
        'address_form': address_form,
        'saved_addresses': address_qs,
    })


def login_view(request):
    if request.user.is_authenticated:
        return redirect('account')
    login_username = (request.POST.get('username') or '').strip() if request.method == 'POST' else ''
    next_url = _safe_next_url(request, request.POST.get('next') or request.GET.get('next'))
    if request.method == 'POST':
        username = login_username
        password = request.POST.get('password') or ''
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect(next_url or 'account')
        else:
            messages.error(request, 'Invalid username or password.')
    return render(request, 'store/login.html', {'next_url': next_url, 'login_username': login_username})


def register_view(request):
    if request.user.is_authenticated:
        return redirect('account')
    register_full_name = (request.POST.get('full_name') or '').strip() if request.method == 'POST' else ''
    register_username = (request.POST.get('username') or '').strip() if request.method == 'POST' else ''
    register_email = (request.POST.get('email') or '').strip() if request.method == 'POST' else ''
    next_url = _safe_next_url(request, request.POST.get('next') or request.GET.get('next'))
    if request.method == 'POST':
        username = register_username
        email = register_email
        password = request.POST.get('password') or ''
        errors = False

        if not username:
            messages.error(request, 'Please choose a username.')
            errors = True
        if not email:
            messages.error(request, 'Email address is required so we can help with password resets and order updates.')
            errors = True
        else:
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, 'Enter a valid email address.')
                errors = True
        if not password:
            messages.error(request, 'Please choose a password.')
            errors = True

        if not errors and User.objects.filter(username=username).exists():
            messages.error(request, 'Username already taken.')
        elif not errors:
            user = User.objects.create_user(username=username, email=email, password=password)
            if register_full_name:
                parts = register_full_name.split(' ', 1)
                user.first_name = parts[0]
                user.last_name = parts[1] if len(parts) > 1 else ''
                user.save()
            login(request, user)
            return redirect(next_url or 'account')
    return render(request, 'store/register.html', {
        'next_url': next_url,
        'register_full_name': register_full_name,
        'register_username': register_username,
        'register_email': register_email,
    })


@require_POST
def logout_view(request):
    logout(request)
    return redirect('home')


# ─── Cart API ────────────────────────────────────────────────────────────────

@require_POST
def cart_add(request):
    data = json.loads(request.body)
    product_id = str(data.get('id'))
    cart = request.session.get('cart', {})

    try:
        product = Product.objects.get(pk=product_id)
    except Product.DoesNotExist:
        return JsonResponse({'error': 'Product not found'}, status=404)

    if product_id in cart:
        cart[product_id]['quantity'] += 1
    else:
        cart[product_id] = {
            'id': product.id,
            'name': product.name,
            'price': str(product.price),
            'image': product.get_image_url,
            'quantity': 1,
        }

    request.session['cart'] = cart
    total_items = sum(item['quantity'] for item in cart.values())
    return JsonResponse({'success': True, 'total_items': total_items, 'product_name': product.name})


@require_POST
def cart_update(request):
    data = json.loads(request.body)
    product_id = str(data.get('id'))
    qty = int(data.get('quantity', 1))
    cart = request.session.get('cart', {})

    if product_id in cart:
        if qty <= 0:
            del cart[product_id]
        else:
            cart[product_id]['quantity'] = qty

    request.session['cart'] = cart
    return JsonResponse({'success': True})


@require_POST
def cart_remove(request):
    data = json.loads(request.body)
    product_id = str(data.get('id'))
    cart = request.session.get('cart', {})
    cart.pop(product_id, None)
    request.session['cart'] = cart
    total_items = sum(item['quantity'] for item in cart.values())
    total_price = sum(float(item['price']) * item['quantity'] for item in cart.values())
    return JsonResponse({'success': True, 'total_items': total_items, 'total_price': total_price})


# ─── Mobile Payment Views ──────────────────────────────────────────────────

def paynow_return(request):
    tracking_number = (
        request.GET.get('reference', '')
        or request.GET.get('merchant_reference', '')
        or request.POST.get('reference', '')
        or request.POST.get('merchant_reference', '')
    ).strip()
    order = None
    if tracking_number:
        order = get_object_or_404(Order, tracking_number=tracking_number)
    elif request.session.get('last_order_id'):
        order = Order.objects.filter(pk=request.session['last_order_id']).first()

    if order:
        request.session['last_order_id'] = order.id

    return render(request, 'store/paynow_return.html', {'order': order})


def paynow_ipn(request):
    if request.method != 'POST':
        return HttpResponse('OK', status=405)

    poll_url = request.POST.get('pollurl')
    if not poll_url:
        return HttpResponse('Missing pollurl', status=400)

    paynow = Paynow(
        settings.PAYNOW_INTEGRATION_ID,
        settings.PAYNOW_INTEGRATION_KEY,
        settings.PAYNOW_RETURN_URL,
        settings.PAYNOW_RESULT_URL
    )
    status_response = paynow.check_transaction_status(poll_url)

    if getattr(status_response, 'paid', False):
        order = Order.objects.filter(paynow_poll_url=poll_url).first()
        if order:
            order.mark_payment_paid(actor=None, note=f'{order.get_payment_method_display()} IPN: {status_response.status}')
        return HttpResponse('OK')
    return HttpResponse('OK', status=400)

@api_view(['GET'])
def paynow_status_api(request, tracking_number):
    order = get_object_or_404(Order, tracking_number=tracking_number)
    if not order.paynow_poll_url:
        return Response({
            'status': order.payment_status,
            'paid': order.payment_status == 'paid',
            'order_status': order.payment_status,
        }, status=404)

    paynow = Paynow(
        settings.PAYNOW_INTEGRATION_ID,
        settings.PAYNOW_INTEGRATION_KEY,
        settings.PAYNOW_RETURN_URL,
        settings.PAYNOW_RESULT_URL
    )
    status_response = paynow.check_transaction_status(order.paynow_poll_url)

    if getattr(status_response, 'paid', False):
        if status_response.paid and order.payment_status != 'paid':
            order.mark_payment_paid(actor=None, note=f'{order.get_payment_method_display()} status: {status_response.status}')
        payload = {
            'status': status_response.status,
            'paid': status_response.paid,
            'order_status': order.payment_status,
        }
        if status_response.paid:
            payload['redirect'] = reverse('order_success')
        return Response(payload)
    return Response({'status': order.payment_status, 'paid': False, 'order_status': order.payment_status})


# ─── REST API ────────────────────────────────────────────────────────────────

@api_view(['GET'])
def api_products(request):
    products = Product.objects.select_related('category').all()
    data = [
        {
            'id': p.id,
            'name': p.name,
            'price': str(p.price),
            'original_price': str(p.original_price) if p.original_price else None,
            'category': p.category.slug,
            'rating': str(p.rating),
            'reviews': p.reviews_count,
            'image': p.get_image_url,
            'description': p.description,
            'is_deal': p.is_deal,
        }
        for p in products
    ]
    return Response(data)


@api_view(['GET'])
def api_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    reviews = Review.objects.filter(product=product).order_by('-created_at')
    return Response({
        'id': product.id,
        'name': product.name,
        'price': str(product.price),
        'original_price': str(product.original_price) if product.original_price else None,
        'category': product.category.slug,
        'rating': str(product.rating),
        'reviews': product.reviews_count,
        'image': product.get_image_url,
        'description': product.description,
        'is_deal': product.is_deal,
        'reviews_data': [{'user': r.user_name, 'rating': r.rating, 'comment': r.comment, 'date': r.created_at.strftime('%Y-%m-%d')} for r in reviews],
    })
