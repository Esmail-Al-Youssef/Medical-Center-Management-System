"""Safe filters for presentation-only internationalization."""
from django import template
from core.choice_labels import choice_label as translate_choice_label

register = template.Library()

@register.filter
def choice_label(value):
    """Translate a fixed model choice label; leave arbitrary data unchanged."""
    return translate_choice_label(value)
