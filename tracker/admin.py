from django.contrib import admin

from .models import Account, Category, Transaction, UserProfile

admin.site.register([UserProfile, Account, Category, Transaction])
