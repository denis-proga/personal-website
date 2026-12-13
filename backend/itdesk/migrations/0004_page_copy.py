from django.db import migrations


def seed(apps, schema_editor):
    model = apps.get_model('itdesk','PageText')
    for lang, heading, intro, area in [
        ('ru','IT-помощь и разработка','Настрою домашнюю сеть, помогу с компьютером или разработаю сайт для вашего бизнеса. Расскажите, что нужно сделать.','Сабадель и окрестности · удалённо'),
        ('uk','IT-допомога та розробка','Налаштую домашню мережу, допоможу з комп’ютером або розроблю сайт для вашого бізнесу. Розкажіть про своє завдання.','Сабадель та околиці · дистанційно'),
        ('en','IT support & development','From a home Wi-Fi fix to a website for your business. Tell me what you need and we’ll work out the next step.','Sabadell and nearby · remote'),
        ('es','Soporte informático y desarrollo','Te ayudo a configurar tu red, reparar tu ordenador o crear una web para tu negocio. Cuéntame qué necesitas.','Sabadell y alrededores · a distancia'),
        ('de','IT-Hilfe und Entwicklung','Ob WLAN zu Hause, Hilfe am Computer oder eine Website für dein Unternehmen: Beschreibe mir dein Anliegen.','Sabadell und Umgebung · online')]:
        model.objects.create(language=lang,heading=heading,introduction=intro,area=area)


class Migration(migrations.Migration):
    dependencies = [('itdesk','0003_pagetext')]
    operations = [migrations.RunPython(seed,migrations.RunPython.noop)]
