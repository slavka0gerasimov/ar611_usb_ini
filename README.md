# AR611 USB ZTP — генератор `usb.ini`

Скрипт `generate_ar611_ztp_ini.py` собирает индексный файл для USB-based deployment Huawei AR611 (серия AR600/AR6100, VRP V300).

По умолчанию пишет **`usb.ini`** в формате:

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

- Python 3.9+
- для Excel: `pip install openpyxl`

## Быстрый старт

```powershell
# из CSV-образца
py -3 generate_ar611_ztp_ini.py --csv ar611_ztp_devices.example.csv -o usb.ini

# одно устройство (подходит всем, ESN/MAC=DEFAULT)
py -3 generate_ar611_ztp_ini.py --device "esn=DEFAULT,mac=DEFAULT,cfgfile=site.cfg,vrpfile=AR611W_V300R022C00SPC200.cc,vrpver=V300R022C00SPC200"

# только посмотреть результат
py -3 generate_ar611_ztp_ini.py --csv ar611_ztp_devices.example.csv --dry-run
```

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

## Раскладка на USB

1. Сгенерировать `usb.ini`.
2. Положить в **корень** флешки (FAT32):
   - `usb.ini`
   - файлы из `FILENAME*` (`.cc`, `.cfg`, `.pat`, …)
3. При повторном пролитии на то же устройство сменить `--sn` (`YYYYMMDD.HHMMSS`) — иначе роутер может не стартовать USB ZTP.

> На части ПО Huawei индекс официально называется `USB_AR.ini` / `usb_ar.ini`. Если устройство не подхватывает файл, переименуйте `usb.ini` → `USB_AR.ini`.

## Полезные флаги

| Флаг | Назначение |
| --- | --- |
| `--mode usb\|autoconfig` | формат выхода (по умолчанию `usb`) |
| `-o` / `--output` | путь к файлу |
| `--sn` | флаг USB-деплоя `YYYYMMDD.HHMMSS` |
| `--directory` | каталог файлов на USB (`DEFAULT`) |
| `--vrpfile` / `--vrpver` / `--cfgfile` / `--patchfile` | значения по умолчанию для всех строк |
| `--xlsx` / `--sheet` | инвентарь из Excel |

## Auto-Config (сеть)

```powershell
py -3 generate_ar611_ztp_ini.py --mode autoconfig --csv ar611_ztp_devices.example.csv -o arnet.ini
```

Файл `arnet.ini` кладётся на FTP/TFTP/SFTP (без DHCP Option 67). В этом режиме `cfgfile` обязателен, `MAC`/`ESN` — реальные (не `DEFAULT`).
