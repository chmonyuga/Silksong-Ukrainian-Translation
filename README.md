<h2>An installer that automatically replaces localization files to simplify the process</h2>

[Text Asset Decrypter (python)](https://github.com/chmonyuga/Silksong-Ukrainian-Translation/blob/main/descrypt%20and%20scrypt.py)

[Source Code](https://github.com/chmonyuga/Silksong-Ukrainian-Translation/blob/main/installer%20code.py)

[Mod-link (Nexus)](https://www.nexusmods.com/hollowknightsilksong/mods/1311)

<h2>What this installer does?</h2>

The .exe file was created using PyInstaller:

```python -m PyInstaller --onefile --noconsole --name installer --add-data "payload;payload" installer.py```

The program operates completely offline. It does not make any network requests or collect user data

============

The installer simply replaces three files:
1. resources.assets
2. resources.assets.resS
3. StreamingAssets

and creates a backup copy of the original files in the «.mod_backup» folder:

  ```C:\Program Files (x86)\Steam\steamapps\common\Hollow Knight Silksong\Hollow Knight Silksong_Data\.mod_backup```

an additional file «manifest.json» is created to make it easier to return the original files to their original locations

The code for creating an asset follows this algorithm:

  ```Decrypt the original asset into readable text >>> perform automatic replacements using UkrainianTranslation.txt >>> re-encrypt the file back into an XML table and compare its size before and after the changes```

============

```Note: Code comments are written in Russian and Ukrainian for the target audience; the code logic is standard file manipulation```

Thanks to w_fram (wl _frm on X) for helping create all the .py files
