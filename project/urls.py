from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('base.urls')),
    path('', include('member.urls')),
    path('', include('userauth.urls')),
    path('attendance/', include('attendance.urls')),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
handler404 = 'userauth.views.handler404'
handler500 = 'userauth.views.handler500'
handler403 = 'userauth.views.handler403'
handler400 = 'userauth.views.handler400'