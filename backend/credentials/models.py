from django.db import models


class PortfolioDocument(models.Model):
    title = models.CharField(max_length=180)
    published = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    content = models.BinaryField(editable=False)
    content_type = models.CharField(max_length=30, editable=False)

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.title
