"""
Классификатор ошибок: сопоставляет технические сообщения с понятными объяснениями
для обычных пользователей
"""

import re
from typing import Callable, List, Optional, Tuple


# (predicate, ru_title, ru_desc, en_title, en_desc)
_RULES: List[Tuple[Callable, str, str, str, str]] = [

    # Предмет из таблицы реквизита, но ни одна насмешка игры его не играет
    (
        lambda m: any(x in m for x in [
            "реквизита насмешка не найдена", "no taunt found for this prop",
        ]),
        "У этого предмета нет насмешки",
        "В игре он не участвует ни в одной насмешке. Модель можно смотреть и менять на вкладке «Модель».",
        "This item has no taunt",
        "No taunt in the game uses it. You can view and edit the model on the Model tab.",
    ),

    # Модели предмета нет в архивах игры: TF2 обновилась и переложила файлы
    # или архивы повреждены. Без объяснения это было «непредвиденной ошибкой»
    (
        lambda m: any(x in m for x in [
            "модель не найдена в vpk", "model not found in vpk",
        ]),
        "Модель предмета не найдена в игре",
        (
            "В архивах Team Fortress 2 нет модели этого предмета. Так бывает, "
            "если игра обновилась и переложила файлы или если файлы игры "
            "повреждены.\n\n"
            "Проверьте целостность файлов TF2 в Steam (Свойства > Установленные "
            "файлы) и обновите приложение, если вышла новая версия."
        ),
        "The item's model wasn't found in the game",
        (
            "Team Fortress 2's archives have no model for this item. This happens "
            "when a game update moved the files or the game files are damaged.\n\n"
            "Verify the integrity of TF2's files in Steam (Properties > Installed "
            "Files) and update the app if a new version is out."
        ),
    ),

    # Узор блеска удалили из списка, а материал на него ещё ссылается
    (
        lambda m: "sheen pattern" in m and "not found" in m,
        "Узор блеска удалён",
        "Материал ссылается на свой узор блеска, которого больше нет в списке. "
        "Откройте VMT > «Эффекты» > «Блеск киллстрика» и выберите другой узор.",
        "The sheen pattern was deleted",
        "The material uses a sheen pattern that is no longer in the list. "
        "Open VMT > Effects > Killstreak sheen and pick another pattern.",
    ),

    # Путь к TF2 не настроен
    (
        lambda m: any(x in m for x in [
            "не указана папка tf2", "tf2 folder not specified", "tf2 path not specified",
        ]),
        "Не настроен путь к TF2",
        (
            "Перейдите в настройки программы и укажите папку, куда установлен "
            "Team Fortress 2.\n\n"
            "Обычно это:\n"
            "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Team Fortress 2"
        ),
        "TF2 path not configured",
        (
            "Go to application settings and specify the Team Fortress 2 installation folder.\n\n"
            "Usually it is:\n"
            "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Team Fortress 2"
        ),
    ),

    # Папка TF2 не существует
    (
        lambda m: any(x in m for x in [
            "директория tf2 не найдена", "tf2 directory not found",
        ]),
        "Папка TF2 не существует",
        (
            "Указанный путь к Team Fortress 2 не найден на диске.\n\n"
            "Убедитесь, что игра установлена, и укажите верный путь в настройках."
        ),
        "TF2 folder doesn't exist",
        (
            "The specified TF2 path was not found on disk.\n\n"
            "Make sure the game is installed and set the correct path in settings."
        ),
    ),

    # Путь ведёт на файл, а не папку
    (
        lambda m: any(x in m for x in [
            "указанный путь не является директорией", "specified path is not a directory",
        ]),
        "Неверный путь к TF2",
        (
            "Указанный путь ведёт на файл, а не на папку.\n\n"
            "Укажите корневую папку Team Fortress 2 (не exe-файл, а папку)."
        ),
        "Invalid TF2 path",
        (
            "The specified path points to a file, not a folder.\n\n"
            "Specify the root folder of Team Fortress 2 (not the exe file, but the folder)."
        ),
    ),

    # Crowbar не найден
    (
        lambda m: "crowbar" in m,
        "Декомпилятор Crowbar не найден",
        (
            "Crowbar.exe необходим для декомпиляции моделей TF2.\n\n"
            "Поместите Crowbar.exe в папку tools программы и попробуйте снова.\n"
            "Скачать: https://steamcommunity.com/groups/CrowbarTool"
        ),
        "Crowbar decompiler not found",
        (
            "Crowbar.exe is required to decompile TF2 models.\n\n"
            "Place Crowbar.exe in the program's tools folder and try again.\n"
            "Download: https://steamcommunity.com/groups/CrowbarTool"
        ),
    ),

    # Файл модели (.mdl) не найден в VPK
    (
        lambda m: any(x in m for x in [
            "mdl file not found", "не найден .mdl файл", "не найден mdl файл",
        ]),
        "Модель оружия не найдена в файлах TF2",
        (
            "Программа перебрала все возможные пути внутри VPK-архивов TF2 "
            "и не нашла 3D-модель этого оружия.\n\n"
            "Возможные причины:\n"
            "• Игра обновилась и файлы были переименованы или перемещены\n"
            "• Неверно указан путь к TF2 в настройках\n"
            "• Это оружие пока не поддерживается программой"
        ),
        "Weapon model not found in TF2 files",
        (
            "The program searched all possible paths inside TF2 VPK archives "
            "and couldn't find the 3D model for this weapon.\n\n"
            "Possible reasons:\n"
            "• The game updated and files were renamed or moved\n"
            "• Incorrect TF2 path in settings\n"
            "• This weapon is not yet supported"
        ),
    ),

    # Модель нашлась, но не извлеклась
    (
        lambda m: any(x in m for x in [
            "mdl file was not extracted", "mdl файл не был извлечен",
        ]),
        "Не удалось извлечь файл модели",
        (
            "Файл модели был найден в архиве TF2, но извлечь его не получилось.\n\n"
            "Возможные причины:\n"
            "• Архив VPK повреждён\n"
            "• Нет прав на запись во временную папку"
        ),
        "Failed to extract model file",
        (
            "The model file was found in TF2's archive but couldn't be extracted.\n\n"
            "Possible reasons:\n"
            "• VPK archive is corrupted\n"
            "• No write permission in the temp folder"
        ),
    ),

    # Оружие не в базе данных
    (
        lambda m: any(x in m for x in [
            "not found in model paths", "не найдено в списке путей",
            "weapon_key", "weapon not found",
        ]),
        "Оружие не поддерживается",
        (
            "Это оружие отсутствует в базе данных программы - "
            "для него не настроен путь к 3D-модели.\n\n"
            "Попробуйте выбрать другое оружие или обновите программу до последней версии."
        ),
        "Weapon not supported",
        (
            "This weapon is not in the program's database - "
            "it has no configured model path.\n\n"
            "Try selecting a different weapon or update the program to the latest version."
        ),
    ),

    # Компилятор споткнулся на строке QC, обычно это правка самого человека
    (
        lambda m: re.search(r"\.qc\(\d+\)", m) and "too many materials" not in m,
        "Ошибка в QC модели",
        (
            "Компилятор не принял строку QC. Её номер и текст - в журнале, в "
            "строке «ERROR: ….qc(номер)».\n\n"
            "Если вы правили QC, исправьте строку или верните авто-QC: меню "
            "«Модель» > «Редактировать QC»."
        ),
        "Error in the model's QC",
        (
            "The compiler rejected a QC line. Its number and text are in the log, "
            "in the line \"ERROR: ….qc(number)\".\n\n"
            "If you edited the QC, fix the line or restore the auto QC: "
            "the Model menu > Edit QC."
        ),
    ),

    # Ошибка чтения QC-файла
    (
        lambda m: any(x in m for x in [
            "$cdmaterials", "$texturegroup", "$modelname", "qc file",
            "cdmaterials_not_extracted", "texturegroup_not_extracted",
            "modelname_not_extracted",
        ]),
        "Ошибка чтения файла модели",
        (
            "Не удалось разобрать декомпилированный QC-файл модели.\n\n"
            "Это может происходить если:\n"
            "• Декомпиляция прошла с ошибками (посмотрите технические детали)\n"
            "• Модель имеет нестандартную структуру\n"
            "• Антивирус удалил временные файлы"
        ),
        "Model file parse error",
        (
            "Failed to parse the decompiled QC model file.\n\n"
            "This can happen if:\n"
            "• Decompilation had errors (check technical details)\n"
            "• The model has a non-standard structure\n"
            "• Antivirus removed temporary files"
        ),
    ),

    # 33-й материал: части со своим материалом добавляют по одному на команду
    (
        lambda m: "too many materials used" in m,
        "Слишком много материалов",
        (
            "У модели в TF2 может быть не больше 32 материалов, считая синие.\n\n"
            "Верните часть деталей в общий материал и соберите снова."
        ),
        "Too many materials",
        (
            "A TF2 model can have at most 32 materials, blue ones included.\n\n"
            "Return some of the parts to the shared material and build again."
        ),
    ),

    # Ошибка компиляции studiomdl
    (
        lambda m: any(x in m for x in [
            "studiomdl", "error compiling", "ошибка компиляции",
            "compile_dir_not_found", "директория компила",
            "model files not found", "файлы модели не найдены",
        ]),
        "Ошибка компиляции модели",
        (
            "studiomdl.exe не смог скомпилировать модель оружия.\n\n"
            "Возможные причины:\n"
            "• Если вы загружаете свою модель - проверьте, что она "
            "экспортирована в формате SMD и не содержит ошибок геометрии\n"
            "• Файлы TF2 были изменены обновлением игры\n"
            "• Антивирус заблокировал работу studiomdl.exe\n\n"
            "Подробности ошибки studiomdl смотрите в «Технических деталях»."
        ),
        "Model compilation failed",
        (
            "studiomdl.exe failed to compile the weapon model.\n\n"
            "Possible reasons:\n"
            "• If using a custom model - make sure it's exported in SMD format "
            "and has no geometry errors\n"
            "• TF2 files were changed by a game update\n"
            "• Antivirus blocked studiomdl.exe\n\n"
            "Check the 'Technical Details' section for studiomdl error output."
        ),
    ),

    # Ошибка конвертации текстуры
    (
        lambda m: any(x in m for x in [
            "vtf creation failed", "vtf создание не удалось",
            "ошибка создания vtf", "error_vtf_creation",
        ]),
        "Ошибка создания текстуры",
        (
            "Не удалось перевести изображение в формат VTF.\n\n"
            "Проверьте:\n"
            "• Поддерживается ли формат вашего изображения (PNG, JPEG, TGA, BMP)\n"
            "• Размер текстуры - степень двойки (256, 512, 1024, 2048)"
        ),
        "Texture creation failed",
        (
            "Could not convert the image to VTF.\n\n"
            "Check:\n"
            "• Is your image format supported (PNG, JPEG, TGA, BMP)\n"
            "• Is the texture size a power of two (256, 512, 1024, 2048)"
        ),
    ),

    # 32-битному vpk.exe не хватило адресного пространства: обычно это
    # гифка большого размера на сотни кадров
    (
        lambda m: "out of memory or address space" in m,
        "Мод слишком большой: уменьшите размер текстуры",
        (
            "Утилите vpk.exe не хватило памяти. Обычно так бывает с анимированной "
            "текстурой: каждый кадр хранится целиком, и гифка на сотни кадров в "
            "2048 весит почти гигабайт.\n\n"
            "Уменьшите размер текстуры в параметрах сборки: гифке хватает её "
            "собственного размера, больший не добавит чёткости"
        ),
        "The mod is too large: lower the texture size",
        (
            "The vpk.exe tool ran out of memory. This usually happens with an "
            "animated texture: every frame is stored in full, and a GIF with "
            "hundreds of frames at 2048 weighs almost a gigabyte.\n\n"
            "Lower the texture size in the build settings: the GIF's own size is "
            "enough, a larger one adds no detail"
        ),
    ),

    # Ошибка упаковки VPK
    (
        lambda m: any(x in m for x in [
            "vpk creation failed", "vpk создание не удалось",
            "error_vpk_creation_failed",
        ]),
        "Ошибка создания VPK файла",
        (
            "Утилита vpk.exe не смогла упаковать файлы в мод.\n\n"
            "Проверьте:\n"
            "• Достаточно ли места на диске\n"
            "• Правильно ли указана папка для экспорта в настройках\n"
            "• Есть ли у программы права на запись в папку экспорта"
        ),
        "VPK creation failed",
        (
            "The vpk.exe tool failed to pack files into a mod.\n\n"
            "Check:\n"
            "• Is there enough free disk space\n"
            "• Is the export folder path correct in settings\n"
            "• Does the program have write access to the export folder"
        ),
    ),

    # VPK файл не появился после сборки
    (
        lambda m: any(x in m for x in [
            "vpkroot.vpk не найден", "vpkroot.vpk not found",
            "root.vpk не найден", "root.vpk not found",
            "error_vpkroot_not_found",
        ]),
        "Готовый VPK файл не создан",
        (
            "Команда упаковки выполнилась, но результирующий .vpk файл не появился.\n\n"
            "Возможные причины:\n"
            "• Недостаточно места на диске\n"
            "• Нет прав на запись в папку экспорта\n"
            "• vpk.exe завершился с ошибкой (см. технические детали)"
        ),
        "VPK file was not created",
        (
            "The packaging command ran but the resulting .vpk file didn't appear.\n\n"
            "Possible reasons:\n"
            "• Not enough disk space\n"
            "• No write permission in the export folder\n"
            "• vpk.exe exited with an error (see technical details)"
        ),
    ),

    # Слишком длинный путь (Windows ограничение)
    (
        lambda m: any(x in m for x in [
            "путь слишком длинный", "path too long", "error_path_too_long",
        ]),
        # Сборка идёт во временной папке системы (BuildContext.create), а не
        # рядом с программой: переносить саму программу бесполезно
        "Слишком длинный путь к файлам",
        (
            "Утилиты Source не открывают файлы, путь к которым длиннее 260 "
            "символов. Мод собирается во временной папке Windows, а у "
            "некоторых предметов пути внутри мода очень длинные.\n\n"
            "Решение: задайте короткую временную папку. Укажите в переменной "
            "среды TEMP, например, C:\\Temp и перезапустите программу."
        ),
        "File path is too long",
        (
            "The Source tools can't open files whose path is longer than 260 "
            "characters. The mod is built in the Windows temporary folder, and "
            "some items have very long paths inside the mod.\n\n"
            "Solution: use a short temporary folder. Set the TEMP environment "
            "variable to, for example, C:\\Temp and restart the program."
        ),
    ),

    # Изображение не найдено
    (
        lambda m: any(x in m for x in [
            "изображение не найдено", "image not found",
            "image path not specified", "не указан путь к изображению",
        ]),
        "Изображение не найдено",
        (
            "Файл изображения был перемещён, переименован или удалён "
            "после того как был загружен в программу.\n\n"
            "Загрузите изображение заново."
        ),
        "Image not found",
        (
            "The image file was moved, renamed, or deleted "
            "after being loaded into the program.\n\n"
            "Please load the image again."
        ),
    ),

    # Пользовательский VTF не найден
    (
        lambda m: any(x in m for x in [
            "custom vtf", "vtf файл не найден", "vtf file not found",
            "custom_vtf_not_found",
        ]),
        "VTF файл не найден",
        (
            "Выбранный VTF файл был перемещён или удалён.\n\n"
            "Выберите файл заново."
        ),
        "Custom VTF file not found",
        (
            "The selected VTF file was moved or deleted.\n\n"
            "Please select the file again."
        ),
    ),

    # Папка модов из настроек: диск отключён, нет прав или негодное имя
    (
        lambda m: any(x in m for x in [
            "папка для модов недоступна", "mods folder is unavailable",
        ]),
        "Папка для модов недоступна",
        "Приложение не смогло создать папку, куда складывает моды. Проверьте, "
        "подключён ли диск, или выберите другую: «Настройки» > «Игра и файлы».",
        "The mods folder is unavailable",
        "The app couldn't create the folder it puts mods into. Check that the "
        "drive is connected or pick another one: Settings > Game and files.",
    ),

    # Отказано в доступе
    (
        lambda m: any(x in m for x in [
            "access is denied", "access denied", "permission denied",
            "отказано в доступе", "permissionerror",
        ]),
        "Отказано в доступе к файлу",
        (
            "Windows заблокировал доступ к файлу или папке.\n\n"
            "Попробуйте:\n"
            "• Запустить программу от имени администратора "
            "(правой кнопкой на exe → «Запуск от имени администратора»)\n"
            "• Убедиться, что файл не открыт другой программой\n"
            "• Временно отключить антивирус"
        ),
        "Access denied",
        (
            "Windows blocked access to a file or folder.\n\n"
            "Try:\n"
            "• Running the program as administrator "
            "(right-click exe → 'Run as administrator')\n"
            "• Making sure the file is not open in another program\n"
            "• Temporarily disabling your antivirus"
        ),
    ),

    # Мало места на диске
    (
        lambda m: any(x in m for x in [
            "no space left", "not enough space", "недостаточно места",
            "disk full", "oserror: [errno 28]",
        ]),
        "Закончилось место на диске",
        (
            "На диске недостаточно свободного места для создания мода.\n\n"
            "Освободите место на диске и попробуйте снова."
        ),
        "Not enough disk space",
        (
            "There is not enough free disk space to create the mod.\n\n"
            "Free up some disk space and try again."
        ),
    ),

    # Объединение VPK модов
    (
        lambda m: any(x in m for x in [
            "merging vpk", "объединен", "error_merging_vpk",
            "error_extracting_vpk", "error_creating_merged",
        ]),
        "Ошибка объединения модов",
        (
            "Не удалось объединить VPK файлы.\n\n"
            "Убедитесь, что выбранные файлы являются корректными модами TF2 "
            "и не повреждены."
        ),
        "Mod merge failed",
        (
            "Failed to merge VPK files.\n\n"
            "Make sure the selected files are valid, non-corrupted TF2 mods."
        ),
    ),

    # Общая ошибка при работе с моделью
    (
        lambda m: any(x in m for x in [
            "ошибка при работе с моделью", "error while working with model",
            "error_model_work",
        ]),
        "Ошибка при обработке модели",
        (
            "Произошла ошибка во время работы с моделью оружия.\n\n"
            "Это может быть связано с декомпиляцией, заменой геометрии "
            "или компиляцией модели. Подробности - в «Технических деталях»."
        ),
        "Model processing error",
        (
            "An error occurred while processing the weapon model.\n\n"
            "This may be related to decompilation, geometry replacement, "
            "or model compilation. See 'Technical Details' for more."
        ),
    ),
]


def explain(message: str, language: str = "ru") -> Optional[Tuple[str, str]]:
    """(заголовок, описание) по правилу или None, если правила нет"""
    m = message.lower()
    for pred, ru_title, ru_desc, en_title, en_desc in _RULES:
        if pred(m):
            return (ru_title, ru_desc) if language == "ru" else (en_title, en_desc)
    return None


def classify(message: str, language: str = "ru") -> Tuple[str, str]:
    """
    Возвращает (понятный_заголовок, понятное_описание) по тексту технической ошибки

    Args:
        message: Техническое сообщение об ошибке (на любом языке).
        language: Язык интерфейса ('ru' или 'en')

    Returns:
        (title, description) - пара строк для отображения пользователю
    """
    known = explain(message, language)
    if known:
        return known

    if language == "ru":
        return (
            "Произошла непредвиденная ошибка",
            "Программа столкнулась с неожиданной ситуацией.\n\n"
            "Подробности смотрите в разделе «Технические детали» ниже.",
        )
    return (
        "An unexpected error occurred",
        "The program encountered an unexpected situation.\n\n"
        "See the 'Technical Details' section below for more information.",
    )
