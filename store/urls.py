from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from . import views
from .forms import CuratedPasswordResetForm, CuratedSetPasswordForm

urlpatterns = [
    # Pages
    path('', views.home, name='home'),
    path('shop/', views.shop, name='shop'),
    path('product/<int:pk>/', views.product_detail, name='product_detail'),
    path('cart/', views.cart_page, name='cart'),
    path('checkout/', views.checkout, name='checkout'),
    path('checkout/success/', views.order_success, name='order_success'),
    path('checkout/paynow-return/', views.paynow_return, name='paynow_return'),
    path('order-tracking/', views.order_tracking, name='order_tracking'),
    path('paynow/ipn/', views.paynow_ipn, name='paynow_ipn'),
    path('paynow/status/<str:tracking_number>/', views.paynow_status_api, name='paynow_status_api'),
    path('support/', views.contact, name='support'),
    path('support/<str:reference_code>/', views.support_thread, name='support_thread'),
    path('account/orders/', views.orders, name='orders'),
    path('account/wishlist/', views.wishlist, name='wishlist'),
    path('account/wishlist/toggle/<int:product_id>/', views.wishlist_toggle, name='wishlist_toggle'),
    path('account/addresses/', views.addresses, name='addresses'),
    path('deals/', views.deals, name='deals'),
    path('contact/', views.contact, name='contact'),
    path('faqs/', views.faqs, name='faqs'),

    # Account
    path('account/', views.account, name='account'),
    path('account/login/', views.login_view, name='login'),
    path('account/register/', views.register_view, name='register'),
    path('account/logout/', views.logout_view, name='logout'),
    path(
        'account/password-reset/',
        auth_views.PasswordResetView.as_view(
            form_class=CuratedPasswordResetForm,
            template_name='registration/password_reset_form.html',
            email_template_name='registration/password_reset_email.html',
            subject_template_name='registration/password_reset_subject.txt',
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'account/password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='registration/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'account/password-reset/confirm/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            form_class=CuratedSetPasswordForm,
            template_name='registration/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
            post_reset_login=True,
        ),
        name='password_reset_confirm',
    ),
    path(
        'account/password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='registration/password_reset_complete.html',
        ),
        
        name='password_reset_complete',
    ),

    # Cart API
    path('api/cart/add/', views.cart_add, name='cart_add'),
    path('api/cart/update/', views.cart_update, name='cart_update'),
    path('api/cart/remove/', views.cart_remove, name='cart_remove'),

    # REST API
    path('api/products/', views.api_products, name='api_products'),
    path('api/products/<int:pk>/', views.api_product, name='api_product'),
]
