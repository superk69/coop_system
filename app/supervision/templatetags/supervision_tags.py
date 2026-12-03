from django import template

from supervision.thaidate import thai_date as _thai_date

register = template.Library()


@register.filter
def thai_date(value, weekday=True):
    return _thai_date(value, weekday) if value else ""
