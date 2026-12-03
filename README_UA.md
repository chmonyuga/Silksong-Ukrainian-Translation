<h2>Установник локалізації, який автоматично заміняє потрібні файли, спрощуючи процес завантаження</h2>

[Text Asset Decrypter (python)](https://github.com/chmonyuga/Silksong-Ukrainian-Translation/blob/main/descrypt%20and%20scrypt.py)

[Source Code](https://github.com/chmonyuga/Silksong-Ukrainian-Translation/blob/main/installer%20code.py)

[Mod-link (Nexus)](https://www.nexusmods.com/hollowknightsilksong/mods/1311)

<h2>Як це працює?</h2>

Файл .ехе було створено за допомогою PyInstaller:

```python -m PyInstaller --onefile --noconsole --name installer --add-data "payload;payload" installer.py```

Установник працює повністю в автономному режимі. Він не виконує ніяких мережевих запитів та не зберігає дані користувача

============

Сам встановник заміняє лише три файли:
1. resources.assets
2. resources.assets.resS
3. StreamingAssets

Та створює резервні копії оригінальних файлів до папки «.mod_backup»:

```C:\Program Files (x86)\Steam\steamapps\common\Hollow Knight Silksong\Hollow Knight Silksong_Data\.mod_backup```

також створює файл «manifest.json» для полегшення відновлення файлів при деінсталяції

Код для розшифровки текстових таблиць працює за алгоритмом:

```Оригінальний asset розшифровується та виводиться як зрозумілий текст >>> виконується автоматична заміна тексту з готового файлу перекладу UkrainianTranslation.txt >>> XML-таблиці знову збираються у зрозумілий для гри вигляд та порівнюється розмір файлу до та після змін```

============

Дуже вдячний w_fram (wl _frm on X) за допомогу в створенні .py-файлів
