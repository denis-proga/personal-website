from django.db import migrations

# Five editorial versions of the same services, drawn from the owner's IT service cards.
CATALOG = [
('home',[
('Системы и компьютеры','Windows 10/11, Linux и dual boot;Настройка нового ПК, драйверы и программы;Диагностика, ускорение и чистка;Базовая настройка macOS;Виртуальные машины VirtualBox'),
('Системи й комп’ютери','Windows 10/11, Linux і dual boot;Новий ПК, драйвери й програми;Діагностика, прискорення й очищення;Базове налаштування macOS;Віртуальні машини VirtualBox'),
('Computer systems','Windows 10/11, Linux and dual boot;New PC setup, drivers and software;Diagnostics, cleanup and performance;Basic macOS setup;VirtualBox virtual machines'),
('Sistemas y ordenadores','Windows 10/11, Linux y arranque dual;PC nuevo, controladores y programas;Diagnóstico, limpieza y rendimiento;Configuración básica de macOS;Máquinas virtuales con VirtualBox'),
('Computer und Systeme','Windows 10/11, Linux und Dual-Boot;Neue PCs, Treiber und Software;Diagnose, Bereinigung und Optimierung;macOS-Grundeinrichtung;Virtuelle Maschinen mit VirtualBox')]),
('both',[
('Комплектующие и данные','Подбор деталей и сборка ПК;Апгрейд RAM, SSD и GPU;Резервные копии и восстановление файлов;Перенос данных между компьютерами'),
('Комплектуючі й дані','Підбір деталей і збірка ПК;Оновлення RAM, SSD і GPU;Резервні копії та відновлення файлів;Перенесення даних між ПК'),
('Hardware and data','Component selection and PC assembly;RAM, SSD and GPU upgrades;Backups and file recovery;Data migration between computers'),
('Componentes y datos','Selección de piezas y montaje de PC;Ampliación de RAM, SSD y GPU;Copias de seguridad y recuperación;Migración entre ordenadores'),
('Hardware und Daten','Komponentenauswahl und PC-Bau;RAM-, SSD- und GPU-Upgrades;Backups und Dateiwiederherstellung;Datenumzug zwischen Computern')]),
('both',[
('Сети и устройства','Wi-Fi, роутеры и покрытие;Принтеры, сканеры и Smart TV;VPN и удалённая помощь;Настройка камер видеонаблюдения;Домашний сервер и NAS'),
('Мережі та пристрої','Wi-Fi, роутери й покриття;Принтери, сканери та Smart TV;VPN і віддалена допомога;Налаштування камер;Домашній сервер і NAS'),
('Networks and devices','Wi-Fi, routers and coverage;Printers, scanners and smart TVs;VPN and remote assistance;Security camera setup;Home servers and NAS'),
('Redes y dispositivos','Wi-Fi, routers y cobertura;Impresoras, escáneres y Smart TV;VPN y asistencia remota;Configuración de cámaras;Servidor doméstico y NAS'),
('Netze und Geräte','WLAN, Router und Reichweite;Drucker, Scanner und Smart-TV;VPN und Fernhilfe;Kameras einrichten;Heimserver und NAS')]),
('home',[
('Телефоны и безопасность','Настройка Android и iPhone;Перенос контактов, фото и настроек;Безопасность банковских приложений и Bizum;Менеджер паролей и двухфакторная защита;Удаление вирусов и рекламного ПО;Восстановление аккаунтов официальным способом;Родительский контроль'),
('Телефони й безпека','Налаштування Android та iPhone;Перенесення контактів і фото;Банківські програми та Bizum;Менеджер паролів і двофакторний захист;Видалення вірусів і реклами;Офіційне відновлення акаунтів;Батьківський контроль'),
('Phones and digital security','Android and iPhone setup;Transfer contacts, photos and settings;Banking apps and Bizum setup;Password managers and two-factor authentication;Malware and adware cleanup;Account recovery via official channels;Parental controls'),
('Móviles y seguridad','Configuración de Android e iPhone;Traslado de contactos y fotos;Apps bancarias y Bizum;Gestores de contraseñas y doble factor;Limpieza de virus y adware;Recuperación oficial de cuentas;Control parental'),
('Smartphones und Sicherheit','Android und iPhone einrichten;Kontakte und Fotos übertragen;Banking-Apps und Bizum;Passwortmanager und Zwei-Faktor-Schutz;Schadsoftware entfernen;Kontowiederherstellung über offizielle Wege;Kindersicherung')]),
('both',[
('Программы и офис','Установка ПО и Microsoft Office;Оформление Word, формулы и макросы Excel;Презентации PowerPoint;Редактирование, подпись и объединение PDF;Настройка и перенос электронной почты'),
('Програми й офіс','Встановлення ПЗ та Microsoft Office;Word, формули й макроси Excel;Презентації PowerPoint;Редагування, підпис і об’єднання PDF;Налаштування та перенесення пошти'),
('Software and office','Software and Microsoft Office setup;Word layouts, Excel formulas and macros;PowerPoint presentations;Edit, sign and merge PDFs;Email setup and migration'),
('Software y ofimática','Instalación de software y Microsoft Office;Word, fórmulas y macros de Excel;Presentaciones PowerPoint;Editar, firmar y unir PDF;Configuración y migración de correo'),
('Software und Büro','Software und Microsoft Office einrichten;Word, Excel-Formeln und Makros;PowerPoint-Präsentationen;PDF bearbeiten, signieren und zusammenführen;E-Mail einrichten und umziehen')]),
('home',[
('Онлайн-процедуры','Запись на приём и заполнение онлайн-форм;Испанские порталы, цифровой сертификат и Cl@ve;Дія и Пенсионный фонд Украины;Помощь с онлайн-банком;Письма и многоязычные документы'),
('Онлайн-процедури','Запис на прийом та онлайн-форми;Іспанські портали, цифровий сертифікат і Cl@ve;Дія та ПФУ;Допомога з онлайн-банком;Листи й багатомовні документи'),
('Online paperwork','Appointments and online forms;Spanish portals, digital certificates and Cl@ve;Diia and Ukrainian pension procedures;Online banking guidance;Letters and multilingual documents'),
('Trámites digitales','Cita previa y formularios online;Portales españoles, certificado digital y Cl@ve;Diia y pensiones ucranianas;Orientación en banca online;Cartas y documentos multilingües'),
('Digitale Behördengänge','Termine und Online-Formulare;Spanische Portale, Zertifikate und Cl@ve;Diia und ukrainische Rentenverfahren;Hilfe beim Onlinebanking;Briefe und mehrsprachige Dokumente')]),
('business',[
('Сайты и интернет-магазины','Лендинги, сайты компаний и каталоги;Интернет-магазины и многоязычные сайты;Wix, Tilda и WordPress;Доработка существующего сайта и админ-панели;Домен, хостинг и запуск;Базовое SEO и Google Business Profile'),
('Сайти й інтернет-магазини','Лендинги, сайти компаній і каталоги;Магазини й багатомовні сайти;Wix, Tilda та WordPress;Доопрацювання сайтів та адмін-панелей;Домен, хостинг і запуск;Базове SEO та Google Business Profile'),
('Websites and online stores','Landing pages, business sites and catalogs;Online stores and multilingual sites;Wix, Tilda and WordPress;Site improvements and content admin panels;Domain, hosting and launch;Basic SEO and Google Business Profile'),
('Webs y tiendas online','Landing pages, webs corporativas y catálogos;Tiendas y webs multilingües;Wix, Tilda y WordPress;Mejoras y paneles de administración;Dominio, alojamiento y lanzamiento;SEO básico y Google Business Profile'),
('Websites und Onlineshops','Landingpages, Firmenseiten und Kataloge;Shops und mehrsprachige Websites;Wix, Tilda und WordPress;Website-Optimierung und Verwaltungsbereiche;Domain, Hosting und Veröffentlichung;Grundlegendes SEO und Google-Unternehmensprofil')]),
('business',[
('Приложения и автоматизация','Прототипы мобильных и десктопных приложений;Скрипты Python и Telegram-боты;Базы MySQL и PostgreSQL;Интеграции оплат, доставки и API;Таблицы и простые CRM'),
('Застосунки й автоматизація','Прототипи мобільних і настільних програм;Скрипти Python і Telegram-боти;Бази MySQL та PostgreSQL;Інтеграції оплат, доставки та API;Таблиці й прості CRM'),
('Apps and automation','Mobile and desktop prototypes;Python scripts and Telegram bots;MySQL and PostgreSQL databases;Payment, shipping and API integrations;Spreadsheets and simple CRM'),
('Apps y automatización','Prototipos móviles y de escritorio;Scripts Python y bots de Telegram;Bases MySQL y PostgreSQL;Integraciones de pagos, envíos y API;Hojas de cálculo y CRM sencillos'),
('Apps und Automatisierung','Mobile und Desktop-Prototypen;Python-Skripte und Telegram-Bots;MySQL und PostgreSQL;Zahlungs-, Versand- und API-Anbindungen;Tabellen und einfache CRM-Systeme')]),
('both',[
('Дизайн и 3D','Прототипы в Figma;3D-моделирование и веб-анимация;Логотипы, визитки и плакаты;Оформление резюме и прайс-листов;Обработка фото и монтаж коротких видео;Настройка и оформление соцсетей'),
('Дизайн і 3D','Прототипи у Figma;3D-моделювання й вебанімація;Логотипи, візитки й плакати;Оформлення резюме та прайсів;Обробка фото й монтаж відео;Оформлення соцмереж'),
('Design and 3D','Figma prototypes;3D modeling and web animation;Logos, business cards and posters;CV and price-list design;Photo editing and short video edits;Social media setup and management'),
('Diseño y 3D','Prototipos en Figma;Modelado 3D y animación web;Logos, tarjetas y carteles;Diseño de CV y tarifas;Edición de fotos y vídeos cortos;Configuración y gestión de redes sociales'),
('Design und 3D','Figma-Prototypen;3D-Modellierung und Webanimation;Logos, Visitenkarten und Poster;Lebensläufe und Preislisten gestalten;Foto- und Videoschnitt;Social Media einrichten und betreuen')]),
('business',[
('Поддержка бизнеса','Регулярная IT-поддержка устройств;Корпоративная почта и Google Workspace'),
('Підтримка бізнесу','Регулярна IT-підтримка пристроїв;Корпоративна пошта та Google Workspace'),
('Small business support','Ongoing IT support for business devices;Domain email and Google Workspace'),
('Soporte a empresas','Soporte informático periódico;Correo corporativo y Google Workspace'),
('IT für Unternehmen','Laufende Betreuung von Firmengeräten;Firmen-E-Mail und Google Workspace')]),
('both',[
('Другая задача','Опишите, что хотите настроить, починить или создать.'),
('Інше завдання','Опишіть, що потрібно налаштувати, полагодити чи створити.'),
('Something else','Describe what you would like to set up, fix or build.'),
('Otra consulta','Describe qué quieres configurar, reparar o crear.'),
('Andere Aufgabe','Beschreibe, was du einrichten, reparieren oder entwickeln möchtest.')])
]


def seed(apps, schema_editor):
    model = apps.get_model('itdesk','Service')
    for order, (audience, translations) in enumerate(CATALOG):
        fields = {}
        for lang, (title, skills) in zip(('ru','uk','en','es','de'), translations):
            fields['title_'+lang] = title
            fields['skills_'+lang] = skills.replace(';','\n')
        model.objects.create(order=order, audience=audience, title=fields['title_ru'], skills=fields['skills_ru'], **fields)


class Migration(migrations.Migration):
    dependencies = [('itdesk','0001_initial')]
    operations = [migrations.RunPython(seed,migrations.RunPython.noop)]
