"""The default categories required by the app."""
from .models import Category

DEFAULT_CATEGORIES = [
    ("Groceries", "🛒", "EXPENSE"),
    ("Transport/Boda", "🏍️", "EXPENSE"),
    ("Utilities/LUKU", "💡", "EXPENSE"),
    ("Airtime & Data", "📱", "EXPENSE"),
    ("Mobile Money Fees", "💸", "FEE"),
    ("Rent", "🏠", "EXPENSE"),
    ("Dining", "🍽️", "EXPENSE"),
    ("Healthcare", "🏥", "EXPENSE"),
    ("Salary", "💼", "INCOME"),
    ("Transfers", "🔁", "TRANSFER"),
]


def ensure_default_categories():
    for name, icon, kind in DEFAULT_CATEGORIES:
        Category.objects.get_or_create(user=None, name=name,
                                       defaults={"icon": icon, "type": kind, "is_default": True})
