from django.contrib import admin
from django.urls import path, include
from rest_framework import routers
from rest_framework_simplejwt.views import TokenRefreshView
from jobs import views

router = routers.DefaultRouter()
router.register('agencies', views.AgencyViewSet, basename='agency')
router.register('clients', views.ClientViewSet, basename='client')
router.register('campaigns', views.CampaignViewSet, basename='campaign')
router.register('jobs', views.JobViewSet, basename='job')
router.register('payments', views.PaymentViewSet, basename='payment')
router.register('expenses', views.ExpenseViewSet, basename='expense')
router.register('attachments', views.AttachmentViewSet, basename='attachment')
router.register('invoices', views.InvoiceViewSet, basename='invoice')
router.register('saved-filters', views.SavedFilterViewSet, basename='saved-filter')
router.register('activity', views.ActivityLogViewSet, basename='activity')
router.register('reminders/history', views.NotificationLogViewSet, basename='reminder-history')

auth_patterns = [
    path('register/', views.RegisterView.as_view(), name='auth-register'),
    path('token/', views.LoginView.as_view(), name='token-obtain'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('logout/', views.LogoutView.as_view(), name='auth-logout'),
    path('me/', views.MeView.as_view(), name='auth-me'),
    path('password/change/', views.PasswordChangeView.as_view(), name='password-change'),
    path('password/reset/', views.PasswordResetRequestView.as_view(), name='password-reset'),
    path('password/reset/confirm/', views.PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
]

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/health/', views.HealthView.as_view(), name='health'),
    path('api/auth/', include(auth_patterns)),
    path('api/reminders/settings/', views.ReminderSettingsView.as_view(), name='reminder-settings'),
    path('api/fiscal/settings/', views.FiscalSettingsView.as_view(), name='fiscal-settings'),
    path('api/', include(router.urls)),
]
