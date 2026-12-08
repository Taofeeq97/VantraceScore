from django.urls import path

from scoring.views import (
    BlocklistDetailView,
    BlocklistView,
    CreateApiKeyView,
    RuleDetailView,
    RuleListView,
    TransactionDetailView,
    TransactionListCreateView,
    UsageView,
)

urlpatterns = [
    path("api-keys", CreateApiKeyView.as_view(), name="api-keys"),
    path("transactions", TransactionListCreateView.as_view(), name="transactions"),
    path("transactions/<uuid:transaction_id>", TransactionDetailView.as_view(), name="transaction-detail"),
    path("rules", RuleListView.as_view(), name="rules"),
    path("rules/<str:code>", RuleDetailView.as_view(), name="rule-detail"),
    path("blocklist", BlocklistView.as_view(), name="blocklist"),
    path("blocklist/<str:account>", BlocklistDetailView.as_view(), name="blocklist-detail"),
    path("usage", UsageView.as_view(), name="usage"),
]
