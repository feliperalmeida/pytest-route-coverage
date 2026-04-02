from rest_framework import decorators, response, serializers, viewsets

from .models import Item


class ItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = Item
        fields = ["id", "name"]


class ItemViewSet(viewsets.ModelViewSet):
    queryset = Item.objects.all()
    serializer_class = ItemSerializer

    @decorators.action(detail=False, methods=["get"])
    def recent(self, request):
        return response.Response([])
