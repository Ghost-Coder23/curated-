from django.conf import settings

from .models import WishlistItem

def cart_context(request):
    cart = request.session.get('cart', {})
    total_items = sum(item['quantity'] for item in cart.values())
    total_price = sum(float(item['price']) * item['quantity'] for item in cart.values())
    return {
        'cart_total_items': total_items,
        'cart_total_price': total_price,
        'cart_items': list(cart.values()),
    }


def site_context(request):
    return {
        'support_email': getattr(settings, 'SUPPORT_EMAIL', 'support@curated.local'),
        'support_phone': getattr(settings, 'SUPPORT_PHONE', '+1 (555) 000-1234'),
        'support_hours': getattr(settings, 'SUPPORT_HOURS', 'Monday-Friday, 9am-6pm'),
    }


def wishlist_context(request):
    if not request.user.is_authenticated:
        return {
            'wishlist_product_ids': [],
            'wishlist_total_items': 0,
        }

    wishlist_product_ids = list(
        WishlistItem.objects.filter(user=request.user).values_list('product_id', flat=True)
    )
    return {
        'wishlist_product_ids': wishlist_product_ids,
        'wishlist_total_items': len(wishlist_product_ids),
    }
