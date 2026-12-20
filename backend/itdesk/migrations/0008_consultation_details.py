from django.db import migrations, models
import django.db.models.deletion


def enable_all_languages(apps, schema_editor):
    model = apps.get_model('itdesk','ContactLanguage')
    for code in ('ru','uk','en','es','de'):
        model.objects.using(schema_editor.connection.alias).update_or_create(
            code=code, defaults={'visible':True})


class Migration(migrations.Migration):
    dependencies = [('itdesk','0007_inquirynotice')]
    operations = [
        migrations.AlterField(model_name='inquiry',name='service',
            field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='itdesk.service')),
        migrations.AlterField(model_name='inquiry',name='mode',
            field=models.CharField(choices=[('visit','Выезд'),('remote','Удалённо'),('project','Проект'),('advice','Консультация'),('callback','Помощь с заявкой')],max_length=10)),
        migrations.AddField(model_name='inquiry',name='phone',field=models.CharField('Телефон',blank=True,max_length=40)),
        migrations.AddField(model_name='inquiry',name='consultation_mode',field=models.CharField('Способ консультации',blank=True,choices=[('online','Онлайн'),('home','На дому')],max_length=10)),
        migrations.AddField(model_name='inquiry',name='province',field=models.CharField('Провинция',blank=True,max_length=120)),
        migrations.AddField(model_name='inquiry',name='street',field=models.CharField('Улица',blank=True,max_length=160)),
        migrations.AddField(model_name='inquiry',name='street_number',field=models.CharField('Номер дома',blank=True,max_length=20)),
        migrations.AddField(model_name='inquiry',name='postal_code',field=models.CharField('Почтовый индекс',blank=True,max_length=16)),
        migrations.AddField(model_name='inquiry',name='address_kind',field=models.CharField('Тип здания',blank=True,choices=[('house','Частный дом'),('apartment','Квартира'),('other','Другое')],max_length=10)),
        migrations.AddField(model_name='inquiry',name='block',field=models.CharField('Корпус / блок',blank=True,max_length=30)),
        migrations.AddField(model_name='inquiry',name='staircase',field=models.CharField('Подъезд / лестница',blank=True,max_length=30)),
        migrations.AddField(model_name='inquiry',name='floor',field=models.CharField('Этаж',blank=True,max_length=20)),
        migrations.AddField(model_name='inquiry',name='door',field=models.CharField('Дверь / квартира',blank=True,max_length=20)),
        migrations.AddField(model_name='inquiry',name='address_extra',field=models.CharField('Дополнение к адресу',blank=True,max_length=250)),
        migrations.RunPython(enable_all_languages,migrations.RunPython.noop),
    ]
