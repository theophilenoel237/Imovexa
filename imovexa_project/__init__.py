"""
Imovexa Project Initialization.
Applies Python 3.14 compatibility patches for Django template context copying.
"""

from django.template.context import BaseContext


def _patched_base_context_copy(self):
    duplicate = object.__new__(self.__class__)
    duplicate.__dict__.update(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate


BaseContext.__copy__ = _patched_base_context_copy
