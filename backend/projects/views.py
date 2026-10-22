from rest_framework import viewsets, permissions
from .models import Project, TechStack
from .serializers import ProjectSerializer, TechStackSerializer


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user and request.user.is_staff


class TechStackViewSet(viewsets.ModelViewSet):
    queryset = TechStack.objects.all()
    serializer_class = TechStackSerializer
    permission_classes = [IsAdminOrReadOnly]


class ProjectViewSet(viewsets.ModelViewSet):
    # prefetch_related: стек и галерея грузятся двумя запросами на весь список,
    # а не по запросу на каждый проект
    queryset = Project.objects.prefetch_related('stacks', 'gallery')
    serializer_class = ProjectSerializer
    permission_classes = [IsAdminOrReadOnly]