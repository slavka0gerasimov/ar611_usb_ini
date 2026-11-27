# AR611 USB ZTP — генератор `usb.ini`

Скрипт `generate_ar611_ztp_ini.py` собирает индексный файл для USB-based deployment Huawei AR611 (серия AR600/AR6100, VRP V300).

По умолчанию пишет **`usb.ini`** (Unix LF) в формате:

```text
BEGIN AR
[USB CONFIG]
SN=YYYYMMDD.HHMMSS
EMS_ONLINE_STATE=NO
...
END AR
```

Опционально: `--mode autoconfig` → сетевой Auto-Config файл `arnet.ini`.

## Требования

| ОС | Python | Примечание |
| --- | --- | --- |
| **Debian 13** | 3.13 | рекомендуется |
| Debian 12 / 11 / 10 | 3.11 / 3.9 / 3.7 | поддерживается |
| Debian 7 | 3.2 | **не поддерживается** (нужен 3.7+) |

- базовые зависимости: только стандартная библиотека Python 3
- для Excel: `python3-openpyxl`
- для FAT32-образа (`--image`): `dosfstools` + `mtools` (только Linux)

## Установка на Debian

```bash
sudo apt update
sudo apt install -y python3
# опционально:
sudo apt install -y python3-openpyxl          # --xlsx
sudo apt install -y dosfstools mtools         # --image

chmod +x install-debian.sh generate_ar611_ztp_ini.py
sudo ./install-debian.sh
# появится команда: generate-ar611-ztp-ini
```

Без установки в систему:

```bash
chmod +x generate_ar611_ztp_ini.py
./generate_ar611_ztp_ini.py --help
# или
python3 generate_ar611_ztp_ini.py --help
```

## Быстрый старт (Linux)

```bash
# из CSV-образца
python3 generate_ar611_ztp_ini.py --csv ar611_ztp_devices.example.csv -o usb.ini

# одно устройство (подходит всем, ESN/MAC=DEFAULT)
python3 generate_ar611_ztp_ini.py \
  --device "esn=DEFAULT,mac=DEFAULT,cfgfile=site.cfg,vrpfile=AR611W_V300R022C00SPC200.cc,vrpver=V300R022C00SPC200"

# только посмотреть результат
python3 generate_ar611_ztp_ini.py --csv ar611_ztp_devices.example.csv --dry-run
```

Windows (если нужно): `py -3 generate_ar611_ztp_ini.py ...`

## CSV / Excel

Образец: [`ar611_ztp_devices.example.csv`](ar611_ztp_devices.example.csv)

| Колонка | Обязательно | Описание |
| --- | --- | --- |
| `mac` | MAC **или** ESN | `xxxx-xxxx-xxxx`, `aa:bb:...` или `DEFAULT` |
| `esn` | MAC **или** ESN | серийник или `DEFAULT` |
| `vrpver` | да (USB) | поле `VERSION` в индексе; должно входить в имя `.cc` |
| `cfgfile` | хотя бы один файл | конфиг (`.cfg` / `.zip`) → `SYSTEM-CONFIG` |
| `vrpfile` | опционально | ПО (`.cc`) → `SYSTEM-SOFTWARE` |
| `patchfile` | опционально | патч (`.pat`) → `SYSTEM-PAT` |
| `licensefile` | опционально | лицензия (`.dat`) → `SYSTEM-LICENSE` |
| `directory` | нет | путь на USB; `DEFAULT` = корень |
| `hostname` | нет | только для удобства в CSV |

Нужен хотя бы один из: `cfgfile` / `vrpfile` / `patchfile` / `licensefile`.

## FAT32-образ для записи на USB

Собирает raw-образ `.img` (FAT32) с `usb.ini`, копией `USB_AR.ini` и файлами деплоя из `--files-dir` (по умолчанию текущий каталог).

```bash
# рядом должны лежать site.cfg (и .cc/.pat, если указаны в CSV/device)
python3 generate_ar611_ztp_ini.py \
  --device "esn=DEFAULT,mac=DEFAULT,cfgfile=site.cfg,vrpver=V300R022C00SPC200" \
  --files-dir ./payload \
  --image ar611-ztp.img

# размер вручную
python3 generate_ar611_ztp_ini.py --csv devices.csv --files-dir ./payload \
  --image ar611-ztp.img --image-size 512M
```

Запись на флешку (**уничтожит данные** на устройстве — проверьте `lsblk`):

```bash
sudo dd if=ar611-ztp.img of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

В образ попадают все уникальные `cfgfile` / `vrpfile` / `patchfile` / `licensefile` из инвентаря. Файлы ищутся в `--files-dir`.

## Раскладка на USB вручную

1. Сгенерировать `usb.ini`.
2. Смонтировать флешку (FAT32) и положить в **корень**:
   - `usb.ini`
   - файлы из `FILENAME*` (`.cc`, `.cfg`, `.pat`, …)

```bash
# пример: флешка смонтирована в /media/$USER/USB
python3 generate_ar611_ztp_ini.py --csv devices.csv -o /media/$USER/USB/usb.ini
cp AR611W_*.cc site.cfg /media/$USER/USB/
sync
```

3. При повторном пролитии на то же устройство сменить `--sn` (`YYYYMMDD.HHMMSS`) — иначе роутер может не стартовать USB ZTP.

> На части ПО Huawei индекс официально называется `USB_AR.ini` / `usb_ar.ini`. При `--image` скрипт кладёт оба имени; вручную: `cp usb.ini USB_AR.ini`

## Полезные флаги

| Флаг | Назначение |
| --- | --- |
| `--mode usb\|autoconfig` | формат выхода (по умолчанию `usb`) |
| `-o` / `--output` | путь к файлу |
| `--sn` | флаг USB-деплоя `YYYYMMDD.HHMMSS` |
| `--directory` | каталог файлов на USB (`DEFAULT`) |
| `--vrpfile` / `--vrpver` / `--cfgfile` / `--patchfile` | значения по умолчанию для всех строк |
| `--xlsx` / `--sheet` | инвентарь из Excel |
| `--image PATH.img` | собрать FAT32-образ (ini + конфиги/ПО) |
| `--image-size auto\|64M\|…` | размер образа |
| `--files-dir DIR` | каталог с файлами для упаковки в образ |
| `--image-label` | метка тома FAT (до 11 символов) |
| `--ini-name` | имя индекса в образе (`usb.ini`) |
| `--no-usb-ar-copy` | не дублировать `USB_AR.ini` |

## Auto-Config (сеть)

```bash
python3 generate_ar611_ztp_ini.py --mode autoconfig \
  --csv ar611_ztp_devices.example.csv -o arnet.ini
```

Файл `arnet.ini` кладётся на FTP/TFTP/SFTP (без DHCP Option 67). В этом режиме `cfgfile` обязателен, `MAC`/`ESN` — реальные (не `DEFAULT`).
