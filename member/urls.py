from django.urls import path
from . import views

# Create your views here.
urlpatterns = [
    path('member/', views.member_dashboard, name='member'),
    path('edit-member/', views.edit_member, name='edit-member'),
]