from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group, User
from django.utils import timezone

from .admin_site import curated_admin_site
from .models import (
    ContactMessage,
    Product,
    Category,
    Order,
    OrderItem,
    OrderPaymentUpdate,
    OrderStatusUpdate,
    Review,
    SavedAddress,
    SupportReply,
    WishlistItem,
)

@admin.register(Group, site=curated_admin_site)
class CuratedGroupAdmin(GroupAdmin):
    pass


@admin.register(User, site=curated_admin_site)
class CuratedUserAdmin(UserAdmin):
    pass


@admin.register(Category, site=curated_admin_site)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Product, site=curated_admin_site)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price', 'is_deal', 'get_rating', 'get_reviews_count', 'image_preview']
    list_filter = ['category', 'is_deal']
    search_fields = ['name']
    readonly_fields = ['get_rating', 'get_reviews_count', 'image_preview']
    fieldsets = [
        (None, {'fields': ['name', 'category', 'price', 'original_price', 'description', 'is_deal']}),
        ('Media', {'fields': ['image', 'image_url', 'image_preview']}),
        ('Stats', {'fields': ['get_rating', 'get_reviews_count']}),
    ]

    def get_rating(self, obj):
        return obj.rating
    get_rating.short_description = 'Rating'

    def get_reviews_count(self, obj):
        return obj.reviews_count
    get_reviews_count.short_description = 'Reviews'

    def image_preview(self, obj):
        url = obj.get_image_url
        if url:
            from django.utils.html import format_html
            return format_html('<img src="{}" style="width: 50px; height: 50px; object-fit: contain;" />', url)
        return "No Image"
    image_preview.short_description = 'Preview'

class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ['subtotal']


class OrderStatusUpdateInline(admin.TabularInline):
    model = OrderStatusUpdate
    extra = 0
    can_delete = False
    readonly_fields = ['previous_status', 'new_status', 'note', 'changed_by', 'customer_notified_at', 'created_at']
    fields = ['previous_status', 'new_status', 'note', 'changed_by', 'customer_notified_at', 'created_at']
    verbose_name = 'Status update'
    verbose_name_plural = 'Status history'

class OrderPaymentUpdateInline(admin.TabularInline):
    model = OrderPaymentUpdate
    extra = 0
    can_delete = False
    readonly_fields = ['previous_status', 'new_status', 'note', 'changed_by', 'customer_notified_at', 'created_at']
    fields = ['previous_status', 'new_status', 'note', 'changed_by', 'customer_notified_at', 'created_at']
    verbose_name = 'Payment update'
    verbose_name_plural = 'Payment history'


class SupportReplyInline(admin.TabularInline):
    model = SupportReply
    extra = 0
    can_delete = False
    readonly_fields = ['sender_role', 'sender_name', 'sender_user', 'message', 'created_at']
    fields = ['sender_role', 'sender_name', 'sender_user', 'message', 'created_at']
    verbose_name = 'Chat message'
    verbose_name_plural = 'Chat history'

@admin.register(Order, site=curated_admin_site)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['id', 'tracking_number', 'email', 'total', 'status', 'payment_status', 'created_at']
    list_filter = ['status', 'payment_status', 'payment_method', 'created_at']
    search_fields = ['tracking_number', 'email', 'first_name', 'last_name', 'payment_phone', 'payment_reference']
    ordering = ['-created_at']
    inlines = [OrderItemInline, OrderStatusUpdateInline, OrderPaymentUpdateInline]
    actions = [
        'mark_pending',
        'mark_processing',
        'mark_delivered',
        'mark_cancelled',
        'mark_payment_paid',
        'mark_payment_failed',
    ]

    def save_model(self, request, obj, form, change):
        obj._status_actor = request.user
        obj._payment_actor = request.user
        super().save_model(request, obj, form, change)

    def _bulk_transition(self, request, queryset, new_status, label):
        updated = 0
        for order in queryset:
            if order.status == new_status:
                continue
            order.transition_status(
                new_status,
                actor=request.user,
                note=f'Status updated via admin action: {label}.',
            )
            updated += 1

        if updated:
            self.message_user(request, f'{updated} order(s) marked as {label.lower()}.')
        else:
            self.message_user(request, f'No orders needed to be marked as {label.lower()}.')

    def mark_pending(self, request, queryset):
        self._bulk_transition(request, queryset, 'pending', 'Pending')

    def mark_processing(self, request, queryset):
        self._bulk_transition(request, queryset, 'processing', 'Processing')



    def mark_delivered(self, request, queryset):
        self._bulk_transition(request, queryset, 'delivered', 'Delivered')

    def mark_cancelled(self, request, queryset):
        self._bulk_transition(request, queryset, 'cancelled', 'Cancelled')

    def _bulk_payment_transition(self, request, queryset, new_status, label):
        updated = 0
        for order in queryset:
            current = order.payment_status
            if current == new_status:
                continue
            if new_status == 'paid':
                order.mark_payment_paid(actor=request.user, note=f'Payment marked as {label.lower()} via admin action.')
            elif new_status == 'failed':
                order.mark_payment_failed(actor=request.user, note=f'Payment marked as {label.lower()} via admin action.')
            else:
                order.payment_status = new_status
                order._payment_actor = request.user
                order._payment_note = f'Payment marked as {label.lower()} via admin action.'
                order.save()
            updated += 1

        if updated:
            self.message_user(request, f'{updated} payment(s) marked as {label.lower()}.')
        else:
            self.message_user(request, f'No payments needed to be marked as {label.lower()}.')

    def mark_payment_paid(self, request, queryset):
        self._bulk_payment_transition(request, queryset, 'paid', 'Paid')

    def mark_payment_failed(self, request, queryset):
        self._bulk_payment_transition(request, queryset, 'failed', 'Failed')

    mark_pending.short_description = 'Mark selected orders as pending'
    mark_processing.short_description = 'Mark selected orders as processing'
    mark_delivered.short_description = 'Mark selected orders as delivered'
    mark_cancelled.short_description = 'Mark selected orders as cancelled'
    mark_payment_paid.short_description = 'Mark selected payments as paid'
    mark_payment_failed.short_description = 'Mark selected payments as failed'

@admin.register(Review, site=curated_admin_site)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['user_name', 'product', 'rating', 'created_at']
    list_filter = ['rating', 'created_at']
    search_fields = ['user_name', 'comment', 'product__name', 'user__username']


@admin.register(ContactMessage, site=curated_admin_site)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['reference_code', 'name', 'email', 'subject', 'status', 'updated_at', 'responded_at']
    list_filter = ['status', 'created_at']
    search_fields = ['reference_code', 'name', 'email', 'subject', 'message']
    readonly_fields = ['reference_code', 'created_at', 'updated_at', 'responded_at']
    actions = ['mark_open', 'mark_waiting_customer', 'mark_resolved']
    inlines = [SupportReplyInline]

    def mark_resolved(self, request, queryset):
        updated = queryset.exclude(status='resolved').update(status='resolved', responded_at=timezone.now())
        self.message_user(request, f'{updated} chat(s) marked as resolved.')

    def mark_open(self, request, queryset):
        updated = queryset.exclude(status='open').update(status='open', responded_at=None)
        self.message_user(request, f'{updated} chat(s) reopened.')

    def mark_waiting_customer(self, request, queryset):
        updated = queryset.exclude(status='waiting_customer').update(status='waiting_customer')
        self.message_user(request, f'{updated} chat(s) marked as waiting on the customer.')

    mark_resolved.short_description = 'Mark selected chats as resolved'
    mark_open.short_description = 'Reopen selected chats'
    mark_waiting_customer.short_description = 'Mark selected chats as waiting on the customer'


@admin.register(SupportReply, site=curated_admin_site)
class SupportReplyAdmin(admin.ModelAdmin):
    list_display = ['thread', 'sender_role', 'sender_name', 'created_at']
    list_filter = ['sender_role', 'created_at']
    search_fields = ['thread__reference_code', 'thread__name', 'thread__email', 'sender_name', 'message']


@admin.register(SavedAddress, site=curated_admin_site)
class SavedAddressAdmin(admin.ModelAdmin):
    list_display = ['user', 'label', 'full_name', 'city', 'country', 'is_default', 'updated_at']
    list_filter = ['country', 'is_default', 'updated_at']
    search_fields = ['user__username', 'user__email', 'label', 'full_name', 'address_line1', 'city', 'country']


@admin.register(WishlistItem, site=curated_admin_site)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ['user', 'product', 'created_at']
    list_filter = ['created_at']
    search_fields = ['user__username', 'user__email', 'product__name']
