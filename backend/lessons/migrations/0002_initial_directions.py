from django.db import migrations

# Only the three explicitly offered explanation languages start published.
def seed(apps, schema_editor):
    Direction = apps.get_model('lessons', 'Direction')
    Exercise = apps.get_model('lessons', 'Exercise')
    phrases = {
        'ru': ('Привет', 'Спасибо', 'До свидания', 'Как поздороваться?', 'Так можно поздороваться при встрече.'),
        'uk': ('Привіт', 'Дякую', 'До побачення', 'Як привітатися?', 'Так можна привітатися під час зустрічі.'),
        'en': ('Hello', 'Thank you', 'Goodbye', 'How do you greet someone?', 'Use this greeting when you meet someone.'),
        'es': ('Hola', 'Gracias', 'Adiós', '¿Cómo saludarías a alguien?', 'Puedes usar este saludo cuando te encuentras con alguien.'),
        'de': ('Hallo', 'Danke', 'Auf Wiedersehen', 'Wie begrüßt du jemanden?', 'So kannst du jemanden bei einer Begegnung begrüßen.'),
    }
    for source in phrases:
        for target in phrases:
            if source == target:
                continue
            d = Direction.objects.create(source=source, target=target, visible=source in ('ru', 'de', 'en'))
            greeting, thanks, goodbye, *_ = phrases[target]
            Exercise.objects.create(direction=d, prompt=phrases[source][3], choices='\n'.join((thanks, greeting, goodbye)),
                                    answer=greeting, explanation=phrases[source][4])


class Migration(migrations.Migration):
    dependencies = [('lessons', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
