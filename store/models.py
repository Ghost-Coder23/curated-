import random
import string
from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings

from django.db import models
from django.contrib.auth.models import User


MOBILE_PAYMENT_METHOD_CHOICES = [
    ('ecocash', 'EcoCash'),
    ('onemoney', 'OneMoney'),
    ('innbucks', 'InnBucks'),
    ('omari', "O'mari"),
]

ORDER_PAYMENT_METHOD_CHOICES = MOBILE_PAYMENT_METHOD_CHOICES + [
    ('paynow', 'PayNow'),
]


class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    image = models.ImageField(upload_to='products/', null=True, blank=True)
    image_url = models.URLField(max_length=500, null=True, blank=True)
    description = models.TextField()
    is_deal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def get_image_url(self):
        """Return the best available image URL.

        Priority:
        1) If an explicit `image_url` is set (typically remote URL), use it.
        2) If `image` is set and is a URL (starts with http:// or https://), use it (legacy data from when image was URLField).
        3) Otherwise, if `image` (ImageField) is set, serve via MEDIA.
        """
        if self.image_url:
            return self.image_url
        if self.image:
            # Check if the image value is a legacy URL (stored when image was a URLField)
            image_str = str(self.image)
            if image_str.startswith('http://') or image_str.startswith('https://'):
                return image_str
            return self.image.url
        return None


    @property
    def rating(self):
        reviews = self.product_reviews.all()
        if not reviews:
            return Decimal('4.5') # Default fallback
        avg = reviews.aggregate(models.Avg('rating'))['rating__avg']
        return Decimal(str(avg)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)

    @property
    def reviews_count(self):
        return self.product_reviews.count()

    @property
    def rating_stars(self):
        return max(0, min(5, int(self.rating.quantize(Decimal('1'), rounding=ROUND_HALF_UP))))

    @property
    def discount_percent(self):
        if self.original_price:
            return round((1 - float(self.price) / float(self.original_price)) * 100)
        return None


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='product_reviews')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    user_name = models.CharField(max_length=100)
    rating = models.IntegerField()
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['product', 'user'], name='unique_review_per_user_product'),
        ]

    def __str__(self):
        return f"{self.user_name} - {self.product.name}"


class ContactMessage(models.Model):
    STATUS_CHOICES = [
        ('open', 'Open'),
        ('waiting_customer', 'Waiting Customer'),
        ('resolved', 'Resolved'),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='contact_messages')
    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=120)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    reference_code = models.CharField(max_length=20, unique=True, blank=True, null=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-created_at']

    def __str__(self):
        return f"{self.reference_code or self.pk} - {self.subject}"

    def save(self, *args, **kwargs):
        if not self.reference_code:
            candidate = None
            while not candidate:
                reference_code = 'SUP' + ''.join(random.choices(string.digits, k=7))
                if not self.__class__.objects.filter(reference_code=reference_code).exclude(pk=self.pk).exists():
                    candidate = reference_code
            self.reference_code = candidate
        super().save(*args, **kwargs)

    @property
    def latest_reply(self):
        replies = list(self.replies.all())
        return replies[-1] if replies else None

    @property
    def preview_message(self):
        latest_reply = self.latest_reply
        return latest_reply.message if latest_reply else self.message

    @property
    def preview_sender(self):
        latest_reply = self.latest_reply
        return latest_reply.sender_name if latest_reply else self.name


class SupportReply(models.Model):
    SENDER_ROLE_CHOICES = [
        ('customer', 'Customer'),
        ('admin', 'Admin'),
    ]

    thread = models.ForeignKey(ContactMessage, on_delete=models.CASCADE, related_name='replies')
    sender_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='support_replies')
    sender_name = models.CharField(max_length=100)
    sender_role = models.CharField(max_length=20, choices=SENDER_ROLE_CHOICES)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.thread.reference_code or self.thread_id} - {self.sender_name}"


class WishlistItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlist_entries')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_wishlist_item_per_user'),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.product.name}"


class SavedAddress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='saved_addresses')
    label = models.CharField(max_length=80)
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=30, blank=True)
    address_line1 = models.CharField(max_length=200)
    address_line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100)
    zip_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_default', '-updated_at', '-created_at']

    def __str__(self):
        return f"{self.label} - {self.user.username}"


class Order(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ]

    PAYMENT_METHOD_CHOICES = ORDER_PAYMENT_METHOD_CHOICES

    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
        ('refunded', 'Refunded'),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    email = models.EmailField()
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=100)
    zip_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='ecocash')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending')
    payment_phone = models.CharField(max_length=30, blank=True)
    payment_reference = models.CharField(max_length=80, blank=True)
    paynow_poll_url = models.URLField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    tracking_number = models.CharField(max_length=20, unique=True, blank=True)

    def __str__(self):
        return f"Order #{self.id} - {self.email}"

    def transition_status(self, new_status, *, actor=None, note='', notify_customer=True):
        if new_status == self.status:
            return False

        self.status = new_status
        self._status_actor = actor
        self._status_note = note
        self._notify_customer = notify_customer
        self.save()
        return True

    def mark_payment_paid(self, *, actor=None, note='', notify_customer=True):
        if self.payment_status == 'paid':
            return False

        self.payment_status = 'paid'
        self._payment_actor = actor
        self._payment_note = note
        self._payment_notify_customer = notify_customer
        self.save()

        # Send confirmation email
        if notify_customer:
            from django.core.mail import EmailMultiAlternatives
            from django.template.loader import render_to_string
            from django.utils.html import strip_tags

            subject = f'Order Confirmed - #{self.tracking_number} | Curated'
            html_content = render_to_string('registration/order_confirmation_email.html', {'order': self})
            text_content = strip_tags(html_content)

            email = EmailMultiAlternatives(subject, text_content, settings.DEFAULT_FROM_EMAIL, [self.email])
            email.attach_alternative(html_content, "text/html")
            email.send(fail_silently=True)

        return True

    def mark_payment_failed(self, *, actor=None, note='', notify_customer=True):
        if self.payment_status == 'failed':
            return False

        self.payment_status = 'failed'
        self._payment_actor = actor
        self._payment_note = note
        self._payment_notify_customer = notify_customer
        self.save()
        return True

    def save(self, *args, **kwargs):
        if not self.tracking_number:
            import random, string
            candidate = None
            while not candidate:
                tracking_number = 'CUR' + ''.join(random.choices(string.digits, k=7))
                if not self.__class__.objects.filter(tracking_number=tracking_number).exclude(pk=self.pk).exists():
                    candidate = tracking_number
            self.tracking_number = candidate
        super().save(*args, **kwargs)


class OrderStatusUpdate(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_updates')
    previous_status = models.CharField(max_length=20, choices=Order.STATUS_CHOICES, null=True, blank=True)
    new_status = models.CharField(max_length=20, choices=Order.STATUS_CHOICES)
    note = models.TextField(blank=True)
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_status_updates')
    customer_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.order.tracking_number} -> {self.get_new_status_display()}"


class OrderPaymentUpdate(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payment_updates')
    previous_status = models.CharField(max_length=20, choices=Order.PAYMENT_STATUS_CHOICES, null=True, blank=True)
    new_status = models.CharField(max_length=20, choices=Order.PAYMENT_STATUS_CHOICES)
    note = models.TextField(blank=True)
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_payment_updates')
    customer_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.order.tracking_number} payment -> {self.get_new_status_display()}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.IntegerField()

    def __str__(self):
        return f"{self.quantity}x {self.product_name}"

    @property
    def subtotal(self):
        return self.price * self.quantity
