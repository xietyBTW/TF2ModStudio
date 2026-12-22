"""
Отсечка чужого источника у локального сервера

Сервер локальный, но не изолированный: страница в браузере может перебрать
эфемерные порты и постучаться в него. Проверяем, что запрос со стороны не
доходит до `build`, `set_settings` и /upload, а свой - доходит
"""

import unittest

from frontend import devserver


class _FakeHandler:
    def __init__(self, headers):
        self.headers = headers


def _req(**headers):
    return _FakeHandler(headers)


class SameOriginTest(unittest.TestCase):
    HOST = "127.0.0.1:51234"

    def test_own_page_passes(self):
        """POST со своей страницы: Origin наш, Sec-Fetch-Site same-origin"""
        self.assertTrue(devserver._same_origin(_req(
            Host=self.HOST,
            Origin=f"http://{self.HOST}",
            **{"Sec-Fetch-Site": "same-origin"},
        )))

    def test_navigation_passes(self):
        """Открытие самой страницы: Origin нет, Sec-Fetch-Site none"""
        self.assertTrue(devserver._same_origin(_req(
            Host=self.HOST, **{"Sec-Fetch-Site": "none"})))

    def test_no_browser_headers_passes(self):
        """Свой <img>/SSE и не-браузерный клиент: заголовков нет вовсе"""
        self.assertTrue(devserver._same_origin(_req(Host=self.HOST)))

    def test_foreign_origin_blocked(self):
        self.assertFalse(devserver._same_origin(_req(
            Host=self.HOST,
            Origin="https://evil.example",
            **{"Sec-Fetch-Site": "cross-site"},
        )))

    def test_foreign_origin_blocked_without_fetch_metadata(self):
        """Старый браузер без Sec-Fetch-*: ловим по одному Origin"""
        self.assertFalse(devserver._same_origin(_req(
            Host=self.HOST, Origin="https://evil.example")))

    def test_simple_post_without_origin_blocked(self):
        """
        POST с text/plain обходит preflight и МОЖЕТ прийти без Origin.
        Ловим его по Sec-Fetch-Site - Chromium шлёт его всегда
        """
        self.assertFalse(devserver._same_origin(_req(
            Host=self.HOST, **{"Sec-Fetch-Site": "cross-site"})))

    def test_other_port_on_localhost_blocked(self):
        """Соседний порт - уже чужой источник"""
        self.assertFalse(devserver._same_origin(_req(
            Host=self.HOST, Origin="http://127.0.0.1:9999")))

    def test_foreign_host_blocked(self):
        """DNS rebinding: чужое имя указывает на 127.0.0.1, Origin и Host
        совпадают, но имя не локальное"""
        host = "evil.example:47615"
        self.assertFalse(devserver._same_origin(_req(
            Host=host, Origin=f"http://{host}",
            **{"Sec-Fetch-Site": "same-origin"})))

    def test_local_host_names_pass(self):
        for host in ("localhost:5173", "[::1]:5173", "127.0.0.1", "[::1]"):
            self.assertTrue(devserver._same_origin(_req(Host=host)), host)

    def test_missing_host_blocked(self):
        self.assertFalse(devserver._same_origin(_req()))

    def test_cors_wildcard_is_off_by_default(self):
        """`Access-Control-Allow-Origin: *` включает только dev-запуск"""
        self.assertFalse(devserver.DEV_CORS)


class GoneClientTest(unittest.TestCase):
    """Страница ушла раньше ответа (перезагрузка): это не падение метода"""

    def test_closed_connection_is_not_an_error(self):
        import io
        from unittest.mock import patch

        class Gone(io.BytesIO):
            def write(self, _data):
                raise ConnectionAbortedError(10053, "разорвано")

        h = devserver.Handler.__new__(devserver.Handler)
        h.path = "/api/ping_gone"
        h.headers = {"Host": "127.0.0.1:1", "Content-Length": "2"}
        h.rfile, h.wfile = io.BytesIO(b"{}"), Gone()
        h.request_version, h.requestline, h.command = "HTTP/1.1", "POST /", "POST"
        h.client_address = ("127.0.0.1", 0)
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        with patch.dict(devserver.ALLOWED, {"ping_gone": lambda: 1}), \
                self.assertNoLogs("tf2modstudio.frontend.server", level="ERROR"):
            h.do_POST()


def _call(name, fn, body=b"{}"):
    """Ответ сервера на вызов метода: (статус, тело)"""
    import io
    import json
    from unittest.mock import patch

    h = devserver.Handler.__new__(devserver.Handler)
    h.path = f"/api/{name}"
    h.headers = {"Host": "127.0.0.1:1", "Content-Length": str(len(body))}
    h.rfile, h.wfile = io.BytesIO(body), io.BytesIO()
    h.client_address = ("127.0.0.1", 0)
    status = []
    h.send_response = lambda code, *a: status.append(code)
    h.send_header = h.end_headers = lambda *a, **k: None
    with patch.dict(devserver.ALLOWED, {name: fn}):
        h.do_POST()
    return status[0], json.loads(h.wfile.getvalue())


class MethodErrorTest(unittest.TestCase):
    """Ошибка внутри метода обязана дойти до журнала"""

    def test_type_error_inside_is_a_failure(self):
        with self.assertLogs("tf2modstudio.frontend.server", level="ERROR"):
            status, _ = _call("broken", lambda: None + 1)
        self.assertEqual(status, 500)

    def test_wrong_arguments_are_the_callers_fault(self):
        with self.assertNoLogs("tf2modstudio.frontend.server", level="ERROR"):
            status, body = _call("plain", lambda size: size, b'{"wrong": 1}')
        self.assertEqual(status, 400)
        self.assertIn("plain", body["error"])


if __name__ == "__main__":
    unittest.main()
