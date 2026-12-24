import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scripts import check_production as health


class ValidationTests(unittest.TestCase):
    def json_reply(self, data, **headers):
        values = {
            "content-type": "application/json; charset=utf-8",
            "access-control-allow-origin": health.SITE,
            "access-control-allow-credentials": "true",
            "cache-control": "max-age=0, no-cache, no-store, private",
            **headers,
        }
        return health.Reply(json.dumps(data).encode(), values)

    def test_explicitly_hidden_public_records_are_healthy(self):
        for data, shape in (({}, health.support_shape), ({"available": False}, health.resume_shape),
                            ([], lambda d: health.list_of(d, {"id", "title", "type"}))):
            health.validate_json(self.json_reply(data), shape, health.SITE, True)

    def test_wrong_schema_and_private_cache_are_failures(self):
        with self.assertRaisesRegex(health.ProbeError, "schema"):
            health.validate_json(self.json_reply({"available": "false"}), health.resume_shape, health.SITE, True)
        with self.assertRaisesRegex(health.ProbeError, "no-store"):
            health.validate_json(self.json_reply({}, **{"cache-control": "public, max-age=3600"}),
                                 health.support_shape, health.SITE, True)
        with self.assertRaisesRegex(health.ProbeError, "CORS"):
            health.validate_json(self.json_reply({}, **{"access-control-allow-origin": "*"}),
                                 health.support_shape, health.SITE, True)

    def test_schedule_rejects_old_deploy_and_night_availability(self):
        for timestamp in ("2030-01-08T00:08:00+00:00", "2030-07-08T03:59:00+00:00"):
            data = {"now":timestamp, "scheduleRevision":2, "bookingPaused":True,
                    "days":[{"starts":[],"busy":[]} for _ in range(7)]}
            self.assertTrue(health.schedule_shape(data))
            data["days"][0]["starts"] = [900]
            self.assertFalse(health.schedule_shape(data))
            data["days"][0]["starts"] = []
            data["bookingPaused"] = False
            self.assertFalse(health.schedule_shape(data))
            data["bookingPaused"] = True
            data.pop("scheduleRevision")
            self.assertFalse(health.schedule_shape(data))
        daytime = {"now":"2030-07-08T04:00:00+00:00", "scheduleRevision":2, "bookingPaused":False,
                   "days":[{"starts":[540],"busy":[]} for _ in range(7)]}
        self.assertTrue(health.schedule_shape(daytime))
        daytime["now"] = "2030-07-08T04:00:00"
        self.assertFalse(health.schedule_shape(daytime))

    def test_html_200_is_not_a_valid_chunk_or_api(self):
        reply = health.Reply(b"<!doctype html><html>", {"content-type": "text/html"})
        for validate in (lambda r: health.validate_asset(r, "js"),
                         lambda r: health.validate_asset(r, "glb"),
                         lambda r: health.validate_json(r, health.support_shape, health.SITE, True)):
            with self.assertRaises(health.ProbeError):
                validate(reply)

    def test_real_js_css_mesh_and_spa_shell(self):
        health.validate_site(health.Reply(
            b'<div id="root"></div><script type="module" src="/assets/app.js"></script>',
            {"content-type": "text/html"}))
        health.validate_asset(health.Reply(b"import x from 'y';", {"content-type": "text/javascript"}), "js")
        health.validate_asset(health.Reply(b"body{}", {"content-type": "text/css"}), "css")
        health.validate_asset(health.Reply(b"glTF\x02\x00\x00\x00", {}, 206), "glb")
        with self.assertRaisesRegex(health.ProbeError, "React"):
            health.validate_site(health.Reply(b"<h1>404</h1>", {"content-type": "text/html"}))


class RetryTests(unittest.TestCase):
    def test_recover_after_50_second_cold_start(self):
        clock = [0]
        def read(timeout):
            self.assertLessEqual(timeout, 110 - clock[0])
            if clock[0] < 50:
                raise health.ProbeError("HTTP 503", True)
            return "OK"
        def wait(seconds):
            clock[0] += seconds
        result, reply = health.probe("cold", read, lambda r: None, budget=110,
                                     delays=(3, 7, 15, 30, 25), now=lambda: clock[0], sleep=wait)
        self.assertTrue(result.ok)
        self.assertEqual((result.elapsed, result.attempts, reply), (55, 5, "OK"))

    def test_permanent_error_is_not_replayed(self):
        def read(_):
            raise health.ProbeError("HTTP 403")
        result, reply = health.probe("forbidden", read, lambda r: None,
                                     sleep=lambda _: self.fail("permanent error was retried"))
        self.assertEqual((result.ok, result.attempts, reply), (False, 1, None))

    def test_repeated_outage_reports_failure(self):
        def read(_):
            raise health.ProbeError("HTTP 503", True)
        result, reply = health.probe("asleep", read, lambda r: None, delays=(0, 0), sleep=lambda _: None)
        self.assertEqual((result.ok, result.attempts, result.detail, reply), (False, 3, "HTTP 503", None))


class TransportTests(unittest.TestCase):
    def test_no_redirect_following_no_body_leak_and_get_only(self):
        requests = []
        class Server(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_GET(self):
                requests.append(self.path)
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/secret")
                    self.end_headers()
                else:
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"PRIVATE-BODY-NOT-FOR-LOGS")
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            for path, code in (("/redirect", 302), ("/unavailable", 503)):
                with self.assertRaises(health.ProbeError) as error:
                    health.fetch(base + path, 2)
                self.assertEqual(str(error.exception), f"HTTP {code}")
            self.assertEqual(requests, ["/redirect", "/unavailable"])
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
