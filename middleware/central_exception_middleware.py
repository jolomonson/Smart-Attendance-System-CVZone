from django.contrib import messages
from django.db import IntegrityError
from django.http import HttpResponseRedirect
import logging

logger = logging.getLogger(__name__)

class CentralExceptionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        except IntegrityError as e:
            logger.error(f'IntegrityError: {e}')
            messages.error(request, 'A conflict occurred. For example, this email may already be registered.')
            return HttpResponseRedirect(request.META.get('HTTP_REFERER', '/'))
        except ValueError as e:
            logger.error(f'ValueError: {e}')
            messages.error(request, 'An invalid value was submitted. Please check your input and try again.')
            return HttpResponseRedirect(request.META.get('HTTP_REFERER', '/'))
        except Exception as e:
            logger.exception("Unexpected error occurred")
            messages.error(request, 'An unexpected error occurred. Please try again later.')
            return HttpResponseRedirect(request.META.get('HTTP_REFERER', '/'))
