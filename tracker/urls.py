from django.contrib.auth import views as auth_views
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views, web_views

router = DefaultRouter()
router.register("accounts", views.AccountViewSet, basename="account")
router.register("categories", views.CategoryViewSet, basename="category")
router.register("transactions", views.TransactionViewSet, basename="transaction")

urlpatterns = [
    # Pages
    path("", web_views.page("tracker/dashboard.html"), name="dashboard"),
    path("transactions/", web_views.page("tracker/transactions.html"), name="transactions"),
    path("import/", web_views.page("tracker/import.html"), name="import"),
    path("settings/", web_views.page("tracker/settings.html"), name="settings"),
    # Login / register
    path("login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", web_views.register, name="register"),
    # API
    path("api/dashboard/", views.DashboardView.as_view()),
    path("api/profile/", views.ProfileView.as_view()),
    path("api/ai/chat/", views.ChatView.as_view()),
    path("api/", include(router.urls)),
]
