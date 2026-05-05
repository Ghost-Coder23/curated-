from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from store.admin_site import curated_admin_site

urlpatterns = [
    path('admin/', curated_admin_site.urls),
    path('', include('store.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
