from django.urls import path
from . import views

# Create your views here.
urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('add-member/', views.add_member, name='add-member'),
    path('claim-account', views.claim_account, name='claim-account'),
    path("complete-onboarding/", views.complete_onboarding, name="complete-onboarding"),
    path('admin-profile/', views.admin_profile, name='admin-profile'),
    path('member-profile/', views.member_profile, name='member-profile'),
    path('forgot-password/', views.forgot_password_view, name='forgot_password'),
    path('reset-password/<uidb64>/<token>/', views.reset_password_view, name='reset_password'),
]