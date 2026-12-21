# SZ-File Blender Addon

Импорт ассетов STALZONE / STALCRAFT в Blender.
Аддон конвертирует игровые форматы во временный proxy cache и загружает результат в сцену Blender.

Не знаю зачем этот аддон когда есть [`scfile`](https://github.com/onejeuu/sc-file) который лучше и круче :P

## Поддерживаемые форматы

- модели: `.mcsb`, `.mcsa`, `.mcvd`
- текстуры: `.ol`
- изображения: `.mic`
- архивы текстур: `.texarr`

STALZONE\modassets\assets\stalker\models - модели


## Возможности

- импорт через `File -> Import` и Drag and Drop;
- автоматическая конвертация в proxy cache с повторным использованием;
- настройка скелета и анимации при импорте моделей;
- очистка proxy cache (`Clean Proxy Cache`);
- если выбрать модель и текстуру `.ol` вместе, текстура автоматически подставится в материал модели.

## Требования

- Blender 5.2 или новее (проверено на 5.2.6);
- Windows x64: во встроенных зависимостях (`vendor/`) находятся бинарники под Python 3.13 (`cp313-win_amd64`).

## Установка

1. Скачайте `szfile-blender.zip` из корня репозитория.
2. В Blender: `Edit -> Preferences -> Add-ons -> Install from Disk...`.
3. Выберите ZIP и включите **SZ-File Blender Addon**.
4. При необходимости укажите свой `Proxy Directory` в настройках аддона.

## Использование

1. `File -> Import -> SZ-File Assets`, либо перетащите файлы в окно Blender.
2. Выберите файлы нужных форматов.
3. Результат появится в сцене:
   - модели -> `.glb` (меш, скелет, материалы);
   - текстуры/изображения -> `.dds` / `.png`;
   - `.texarr` -> распакованные изображения.

## Структура репозитория

- `szfile-blender/` - исходники аддона;
- `szfile-blender/vendor/` - встроенные зависимости (scfile, numpy, lz4 и другие);
- `szfile-blender.zip` - готовый к установке архив;
- `requirements-vendor.txt` - версии встроенных библиотек.

## Авторы

- Оригинальный аддон: **DeTTK**
- Встроенная библиотека [`scfile`](https://github.com/onejeuu/sc-file): **onejeuu** (MIT license)
- ИИ - обновление и всё остальное
