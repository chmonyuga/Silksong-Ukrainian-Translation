import base64
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

key = b"UKu52ePUBwetZ9wNX88o54dnfKRu0T1l"   # ключ на 32 байти

text = open(r"C:\Users\user\Desktop\EN_.bytes", "rb").read().strip()    # вказати шлях де лежить оригінальний файл
data = base64.b64decode(text)
print("После base64:", len(data), "байт, остаток от деления на 16:", len(data) % 16)

cipher = AES.new(key, AES.MODE_ECB)
result = unpad(cipher.decrypt(data), AES.block_size)

print("Начало результата:", result[:200])
import os
print("Файл сохраняется в папку:", os.getcwd())
open("decrypted.bin", "wb").write(result)

import re
from pathlib import Path

SRC = "UkrainianTranslation.txt"        # файл со строками EN>раздел>событие>текст
DST = "decrypted.bin"        # файл с <entry name="...">...</entry>
OUT = "target_new.bin"    # результат
ENCODING = "utf-8"        # если будут кракозябры тогда "cp1251"

# 1. Читаем txt: {название события: текст}
translations = {}
for line in Path(SRC).read_text(encoding=ENCODING).splitlines():
    parts = line.split(">", 3)          # текст может сам содержать ">"
    if len(parts) == 4 and parts[0].strip() == "EN":
        name = parts[2].strip()
        text = parts[3]
        if text.startswith(" "):        # убираем один пробел после ">", если он есть
            text = text[1:]
        translations[name] = text
print(f"Найдено записей в {SRC}: {len(translations)}")

# 2. Заменяем содержимое <entry> в bin
entry_re = re.compile(r'(<entry\s+name="([^"]*)"\s*>)(.*?)(</entry>)', re.DOTALL)
replaced = 0
not_found = []

def repl(m):
    global replaced
    open_tag, name, old_text, close_tag = m.groups()
    key = name.strip()
    if key in translations:
        replaced += 1
        return open_tag + translations[key] + close_tag
    not_found.append(key)
    return m.group(0)                   # оставляем как было

bin_text = Path(DST).read_text(encoding=ENCODING)
new_text = entry_re.sub(repl, bin_text)

# 3. Сохраняем
Path(OUT).write_text(new_text, encoding=ENCODING, newline="")

print(f"Заменено записей: {replaced}")
if not_found:
    print(f"Не найдено в {SRC} ({len(not_found)}):")
    for n in not_found:
        print("  -", n)

        import base64
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

key = b"UKu52ePUBwetZ9wNX88o54dnfKRu0T1l"
orig_path = r"C:\Users\user\Desktop\EN_.bytes"    # оригінальний файл

cipher = AES.new(key, AES.MODE_ECB)

# проверка круга: расшифровать -> зашифровать -> сравнить
orig = open(orig_path, "rb").read().strip()
plain = unpad(cipher.decrypt(base64.b64decode(orig)), AES.block_size)
check = base64.b64encode(cipher.encrypt(pad(plain, AES.block_size)))
print("Круг сходится:", check == orig)

# сборка изменённого файла
edited = open("target_new.bin", "rb").read()    # промужний файл у зрозумілому вигляді
out = base64.b64encode(cipher.encrypt(pad(edited, AES.block_size)))
open("EN_.bytes", "wb").write(out)           # як назвати готовий файл
