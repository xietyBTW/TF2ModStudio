"""
Запуск нового интерфейса как приложения - в своём окне, без браузера

Что происходит: локальный сервер поднимается на свободном порту в фоновом
потоке, а страница открывается в окне без адресной строки, вкладок и закладок.
Внешне это обычное приложение, внутри - тот же движок Edge (WebView2), который
и так стоит в Windows

Окно даёт, по порядку предпочтения:

1. pywebview - настоящий хост (`pip install pywebview`). Именно он останется,
   когда мост Python↔страница переедет с HTTP на `window.pywebview.api`.
2. Edge или Chrome в режиме `--app` - окно без обвязки браузера. Ничего
   доустанавливать не нужно, поэтому это рабочий вариант уже сегодня.
3. Браузер по умолчанию - если не нашлось ни того, ни другого. Тогда это
   честно вкладка, а не окно приложения

Запуск:
    run.bat ui           (или python frontend/app.py)
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from frontend.devserver import Handler, Server  # noqa: E402  - после правки sys.path
from src.app import api  # noqa: E402

TITLE = "TF2 Mod Studio"

#: Фон страницы по темам (--bg из base.css): им красится окно до первого
#: кадра страницы и полоска над ней у своего заголовка (titlebar.py)
BACKGROUND = {'dark': '#0f0f0e', 'light': '#f2f1ee'}

#: Где искать браузер для режима «окно приложения». Edge есть в Windows 11
#: всегда, Chrome - как повезёт
_BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    # Chrome, поставленный без прав администратора. Там, где вычищен Edge,
    # браузер часто именно такой
    os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
)


#: Постоянный порт. Кэш WebView2 (профиль в data_dir, см. _open_pywebview)
#: привязан к адресу, и на случайном порту каждый запуск начинал с пустого:
#: сотни иконок каталога снова шли через Python, в очередь к прогреву архивов
#: за GIL. Не 5173 - тот у dev-сервера, а он бывает открыт параллельно
_PORT = 47615


def _serve() -> Server:
    """Поднимает локальный сервер в фоновом потоке

    Порт занят (второй экземпляр, чужая программа) - берём любой свободный:
    без кэша браузера, но работает
    """
    try:
        server = Server(("127.0.0.1", _PORT), Handler)
    except OSError:
        server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _look() -> dict:
    """
    Тема и анимации из конфига - для первого кадра окна

    Страница узнаёт настройки только запросом в Python, а до ответа рисуется
    светлой. Тема в адресе (index.html читает её до первого кадра) и цвет фона
    окна убирают и это мигание, и белый кадр WebView2 до загрузки страницы
    """
    try:
        from src.config.app_config import AppConfig
        cfg = AppConfig.load_config()
    except Exception:  # noqa: BLE001 - без конфига окно просто светлое
        cfg = {}
    return {
        # Без темы в конфиге страница берёт тёмную (api.settings) - и первый
        # кадр тоже, иначе свежий запуск мигнул бы светлым
        'theme': 'light' if cfg.get('theme') == 'light' else 'dark',
        'motion': 'off' if cfg.get('ui_animations') is False else '',
    }


def _drop_request_hooks() -> None:
    """
    Снимает перехват запросов, который pywebview ставит на всё

    pywebview подписывается на каждый запрос и ответ страницы ради событий
    request_sent и response_received, а мы их не читаем. С подпиской каждая
    иконка и каждый вызов API сперва ждут поток окна и GIL, по одному. Пока
    фон грузит модель, вызов API стоял в такой очереди сотни миллисекунд
    """
    try:
        from webview.platforms import edgechromium
        ready = edgechromium.EdgeChrome.on_webview_ready
        context = edgechromium.CoreWebView2WebResourceContext.All
    except Exception as exc:                  # noqa: BLE001 - нет WebView2 / другая версия
        print(f"Перехват запросов pywebview не снят: {exc}")
        return

    def on_webview_ready(self, sender, args):
        ready(self, sender, args)
        try:
            core = sender.CoreWebView2
            core.RemoveWebResourceRequestedFilter('*', context)
            core.WebResourceResponseReceived -= self.on_web_resource_response
        except Exception as exc:              # noqa: BLE001 - с перехватом окно тоже работает
            print(f"Перехват запросов pywebview не снят: {exc}")

    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready


def _may_close() -> bool:
    """
    Закрытие окна: правки частиц живут только в памяти, о них спрашиваем

    Предметы сохраняет автосохранение, частицы - только кнопка. Окно вопроса
    системное: страница в этот миг может и не отвечать
    """
    from src.app.session import session

    if not session().particles.particle_history().get('unsaved'):
        return True
    import ctypes

    from src.config.app_config import AppConfig
    ru = AppConfig.load_config().get('language', 'en') == 'ru'
    text = ('Правки частиц не сохранены. Закрыть программу без них?' if ru else
            'Your particle edits are not saved. Close the program without them?')
    yes_no, warning, second, front = 0x4, 0x30, 0x100, 0x50000
    return ctypes.windll.user32.MessageBoxW(
        None, text, TITLE, yes_no | warning | second | front) == 6


def _open_pywebview(url: str, look: dict) -> bool:
    """Настоящее окно приложения. False - pywebview не установлен или окну
    нечем рисовать (нет WebView2)"""
    try:
        import webview
    except ImportError:
        return False

    from frontend import webview2_check
    # До первого обращения к .NET: распакованный из скачанного zip, он иначе
    # не поднимется (webview2_check.unblock_own_libraries)
    webview2_check.unblock_own_libraries()
    problem = webview2_check.engine_problem()
    if problem == 'blocked':
        webview2_check.explain_blocked()
        return False
    if problem:
        webview2_check.offer_install()
        return False

    _drop_request_hooks()

    # Свой заголовок окна вместо системного (frontend/titlebar.py). Не
    # загрузился (старая Windows без нужных функций) - окно просто остаётся
    # с системным: это не повод не открыться вовсе
    try:
        from frontend import titlebar
    except Exception as exc:  # noqa: BLE001
        print(f"Свой заголовок окна недоступен: {exc}")
        titlebar = None
    if titlebar is not None:
        # Признак для первого кадра страницы: шапка таскает окно ещё до модулей
        url += '&frame=custom'

    window = webview.create_window(TITLE, url, width=1440, height=900,
                                   min_size=(900, 600),
                                   background_color=BACKGROUND[look['theme']])
    window.events.closing += _may_close
    api.set_folder_picker(lambda start: _system_dialog(window, True, start))
    api.set_file_picker(lambda start, types: _system_dialog(window, False, start, types))
    if titlebar is not None:
        # Кнопки окна страница зовёт через api.window_control
        titlebar.attach(window, look['theme'], BACKGROUND)
        api.set_window_control(titlebar.control)
    # Профиль WebView2 - в своей папке данных. Без storage_path pywebview
    # заводит его в %TEMP%\tmpXXXXXXXX (сотни файлов) и удаляет только при
    # штатном закрытии окна, так что после выхода на обновление или краша
    # каждый запуск оставлял бы новую папку. Здесь она одна и та же
    #
    # private_mode у pywebview по умолчанию True - это InPrivate WebView2: кэш
    # браузера живёт в памяти и пропадает с выходом, и каждый запуск все
    # иконки каталога снова шли через Python (постоянный порт ради кэша без
    # этого ничего не давал). Устаревшего кода страницы бояться не надо: её
    # файлы сервер отдаёт с no-store, долгий срок только у иконок
    webview.start(private_mode=False, storage_path=str(_webview_profile()))
    return True


def _webview_profile() -> Path:
    """
    Папка профиля WebView2

    Из исходников data_dir() это папка репозитория, а она бывает на HDD. Кэш
    браузера оттуда читался 50 мс на иконку против 1 мс на SSD, поэтому
    профиль кладём в LOCALAPPDATA, как у собранного. Папка своя, а не общая с
    установленным: ui.bat обходит мьютекс, а два WebView2 на одном профиле с
    разными настройками не поднимаются
    """
    from src.shared.paths import APP_DIR_NAME, data_dir, is_frozen

    if is_frozen():
        return data_dir() / 'cache' / 'webview'
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        return (data_dir() / 'cache' / 'webview').resolve()
    return Path(base) / APP_DIR_NAME / 'webview-dev'


def _system_dialog(window, folder: bool, start: str, file_types=()) -> str:
    """
    Системный выбор папки или файла поверх окна. Отмена - пустая строка

    Вызов приходит из потока сервера, а диалог WinForms обязан открываться в
    потоке окна: pywebview сам туда не переходит, и `create_file_dialog` из
    чужого потока может намертво подвесить окно (pywebview #1823). Переходим
    через Invoke - тем же путём, каким pywebview показывает и прячет окно
    """
    from System import Action  # pythonnet: есть везде, где есть WinForms
    from webview import FileDialog
    from webview.platforms.winforms import BrowserView

    window.events.shown.wait(20)         # форма регистрируется при показе
    form = BrowserView.instances.get(window.uid)
    if form is None:
        return ''
    box = {}
    kind = FileDialog.FOLDER if folder else FileDialog.OPEN
    form.Invoke(Action(lambda: box.update(path=window.create_file_dialog(
        kind, directory=start, file_types=tuple(file_types)))))
    chosen = box.get('path')
    return str(chosen[0]) if chosen else ''


def _open_browser_app(url: str) -> bool:
    """Окно браузера без адресной строки и вкладок. False - браузер не найден"""
    exe = next((p for p in _BROWSERS if os.path.isfile(p)), None)
    if exe is None:
        return False
    # Свой профиль: иначе окно прилипает к уже открытому браузеру пользователя
    # и закрывается вместе с ним
    from src.shared.paths import APP_DIR_NAME
    profile = Path(os.environ.get("LOCALAPPDATA", ".")) / APP_DIR_NAME / "browser"
    profile.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([
        exe, f"--app={url}",
        f"--user-data-dir={profile}",
        "--no-first-run", "--no-default-browser-check",
        "--window-size=1440,900",
    ])
    proc.wait()          # окно закрыли - закрываем и приложение
    return True


def _snappy_gil() -> None:
    """
    Окно отзывчиво, пока фоновые потоки считают

    Обработчики сообщений окна - Python (свой заголовок, titlebar.py, и
    события pywebview), и каждому сообщению нужен GIL. Пока фон разбирает
    архивы игры и items_game, ждущий поток на Windows получает GIL только на
    тике системного таймера, раз в 15,6 мс, а при нескольких занятых потоках
    через сотни мс: окно дёргалось, если его таскали во время загрузки. Таймер
    в 1 мс (только для этого процесса, Windows 10 2004+) и передача GIL раз в
    1 мс сводят задержку к 2-3 мс, замер: 422 мс -> 3 мс в худшем случае
    """
    sys.setswitchinterval(0.001)
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.WinDLL('winmm').timeBeginPeriod(1)
        except (AttributeError, OSError):
            pass


def _wait_while_page_open(server: Server, grace: float = 60.0) -> None:
    """
    Держит приложение, пока открыта его вкладка в браузере по умолчанию

    О закрытии вкладки браузер не сообщает. Зато страница держит поток
    событий (/events), и его обрыв сервер замечает на ближайшей отправке, раз
    в 20 с. Выходим, когда страниц нет дольше grace: перезагрузка рвёт поток
    лишь на миг. Без этого процесс жил бы после закрытия вкладки, держал
    мьютекс, и следующий запуск молча ничего не открывал
    """
    empty_since = time.monotonic()
    while True:
        time.sleep(2)
        if server.listeners:
            empty_since = time.monotonic()
            continue
        # Пока страница не подключилась ни разу, ждём дольше: браузер мог
        # только открываться
        limit = grace if server.ever_listened else 5 * grace
        if time.monotonic() - empty_since >= limit:
            return


def main() -> None:
    _snappy_gil()
    server = _serve()
    port = server.server_address[1]
    # Индексы архивов игры греются, пока открывается окно
    api.warm_up()
    look = _look()
    url = f"http://127.0.0.1:{port}/?theme={look['theme']}&motion={look['motion']}"
    print(f"{TITLE}: {url}")

    if _open_pywebview(url, look):
        return
    if _open_browser_app(url):
        return

    # Ни того, ни другого: открываем как обычную страницу
    print("Окно приложения недоступно - открываю в браузере")
    webbrowser.open(url)
    try:
        _wait_while_page_open(server)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
