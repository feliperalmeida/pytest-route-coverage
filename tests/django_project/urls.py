from rest_framework.routers import DefaultRouter

from .app.views import ItemViewSet

router = DefaultRouter()
router.register(r"items", ItemViewSet)

urlpatterns = router.urls
