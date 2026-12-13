import re

from django.core.exceptions import ValidationError
from django.db import models


class AuthorSupport(models.Model):
    published = models.BooleanField("Показывать поддержку на сайте", default=False)
    message = models.TextField("Фраза под заголовком", blank=True)
    bizum_enabled = models.BooleanField("Показывать Bizum", default=False)
    phone = models.CharField("Телефон Bizum с кодом страны", max_length=32, blank=True)
    bank_enabled = models.BooleanField("Показывать банковский перевод", default=False)
    beneficiary = models.CharField("Владелец счёта (как в банке)", max_length=160, blank=True)
    iban = models.CharField("IBAN", max_length=48, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Поддержка автора"
        constraints = [models.CheckConstraint(condition=models.Q(pk=1), name="one_author_support")]

    def clean(self):
        super().clean()
        self.phone = re.sub(r'[\s()-]', '', self.phone)
        self.iban = ''.join(self.iban.split()).upper()
        errors = {}
        if self.bizum_enabled or self.phone:
            if not re.fullmatch(r'\+[1-9][0-9]{6,14}', self.phone):
                errors["phone"] = "Введите телефон с кодом страны, например +34 и 9 цифр."
        if self.bank_enabled or self.iban:
            valid = re.fullmatch(r'[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}', self.iban)
            if valid:
                reordered = self.iban[4:] + self.iban[:4]
                digits = ''.join(str(ord(c) - 55) if c.isalpha() else c for c in reordered)
                valid = int(digits) % 97 == 1
            if not valid:
                errors["iban"] = "Проверьте IBAN и его контрольные цифры."
        if self.bank_enabled and not self.beneficiary.strip():
            errors["beneficiary"] = "Укажите имя владельца счёта."
        if self.published and not (self.bank_enabled or self.bizum_enabled):
            errors["published"] = "Включите хотя бы один способ поддержки."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return "Поддержка автора"
