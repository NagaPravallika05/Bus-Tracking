from rest_framework.routers import DefaultRouter
from .api_views import BusViewSet

router = DefaultRouter()
router.register('', BusViewSet, basename='bus')

urlpatterns = router.urls
