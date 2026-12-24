"""HTML pages. The data on each page is loaded from the API by JavaScript."""
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from .forms import RegisterForm
from .models import CURRENCIES


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("dashboard")
    return render(request, "registration/register.html", {"form": form})


def page(template):
    @login_required
    @ensure_csrf_cookie
    def view(request):
        return render(request, template, {"currencies": [c for c, _ in CURRENCIES]})

    return view
