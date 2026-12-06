from django.conf import settings
from django.utils import timezone


def clinic(request):
    context = {
        "CLINIC": settings.CLINIC,
        "DEMO_MODE": settings.DEMO_MODE,
        "EPHEMERAL_DEMO_DB": settings.EPHEMERAL_DEMO_DB,
        "ASSET_VERSION": settings.ASSET_VERSION,
        "DEMO_USERNAME": settings.DEMO_USERNAME,
        "DEMO_PASSWORD": settings.DEMO_PASSWORD,
    }
    if request.path.startswith("/dashboard") and request.user.is_authenticated:
        from .models import Appointment

        context["pending_count"] = Appointment.objects.filter(
            status=Appointment.Status.PENDING, date__gte=timezone.localdate()
        ).count()
    return context
