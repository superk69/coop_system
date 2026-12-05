"""Shared list logic for teacher pages: status tabs with counts, 25/50/100 per page, pagination,
and the querystrings/state that keep filters across paging and after actions."""
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from django.core.paginator import Paginator
from django.http import QueryDict

from .constants import PER_PAGE_OPTIONS

LIST_STATE_KEYS = ("q", "status", "per_page", "page", "year", "week")


@dataclass(frozen=True)
class Tab:
    key: str
    label: str
    apply: Callable  # QuerySet -> QuerySet
    order: tuple = ("-pk",)


def list_params(request) -> QueryDict:
    """GET params; on POST/DELETE, list-state keys sent with the action (hx-include="#list-state") override them."""
    params = request.GET.copy()
    if request.method == "POST":
        sent = request.POST
    elif request.method == "DELETE" and request.content_type == "application/x-www-form-urlencoded":
        sent = QueryDict(request.body, encoding=request.encoding)  # htmx 1.x puts DELETE params in the body
    else:
        sent = {}
    for key in LIST_STATE_KEYS:
        if key in sent:
            params[key] = sent[key]
    return params


def _per_page(params) -> int:
    try:
        value = int(params.get("per_page", PER_PAGE_OPTIONS[0]))
    except (TypeError, ValueError):
        return PER_PAGE_OPTIONS[0]
    return value if value in PER_PAGE_OPTIONS else PER_PAGE_OPTIONS[0]


def build_list(params: QueryDict, qs, tabs: Optional[Sequence[Tab]], list_url: str, target: str) -> dict:
    """Apply the active tab, paginate and return everything the list partials need.

    `qs` must already have search/other filters applied; tab counts are computed from it.
    """
    per_page = _per_page(params)
    tab_items, status = [], ""
    if tabs:
        keys = [t.key for t in tabs]
        status = params.get("status") if params.get("status") in keys else keys[0]
        active = next(t for t in tabs if t.key == status)
        tab_items = [{"key": t.key, "label": t.label, "count": t.apply(qs).count(), "active": t.key == status}
                     for t in tabs]
        qs = active.apply(qs).order_by(*active.order)
    page_obj = Paginator(qs, per_page).get_page(params.get("page"))

    clean = params.copy()
    for key in ("page", "csrfmiddlewaretoken"):
        clean.pop(key, None)
    clean["per_page"] = str(per_page)
    if status:
        clean["status"] = status
    tab_clean = clean.copy()
    tab_clean.pop("status", None)

    state = {key: clean.get(key, "") for key in LIST_STATE_KEYS}
    state["page"] = str(page_obj.number)
    return {
        "tabs": tab_items,
        "status": status,
        "page_obj": page_obj,
        "rows": page_obj.object_list,
        "per_page": per_page,
        "per_page_options": PER_PAGE_OPTIONS,
        "querystring": clean.urlencode(),
        "tab_querystring": tab_clean.urlencode(),
        "state": state,
        "list_url": list_url,
        "target": target,
    }
