from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

admin.site.site_header = 'Boutique nde Biso · administration technique'
admin.site.site_title = 'BNB'

urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('', include('bnb.urls')),
]
# Photos des articles : servies par Django (mettre BNB_SERVE_MEDIA=0 si nginx/Apache les sert)
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif settings.SERVE_MEDIA:
    urlpatterns += [re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT})]
