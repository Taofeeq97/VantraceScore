"""Read paths.

select_related pulls the API key in the same query as the transaction.
prefetch_related loads rule hits and decision events in two queries for the
whole page, instead of one query per row.
"""

from django.db.models import Prefetch

from scoring.models import DecisionEvent, RuleHit, Transaction


def explained_transactions(api_key, *, with_events=False):
    queryset = Transaction.is_active.for_key(api_key).select_related("api_key").prefetch_related(
        Prefetch("rule_hits", queryset=RuleHit.is_active.order_by("id")),
    )
    if with_events:
        queryset = queryset.prefetch_related(
            Prefetch(
                "events",
                queryset=DecisionEvent.is_active.select_related("transaction").order_by("id"),
            ),
        )
    return queryset.order_by("-created_at")
