import http.server
import threading

import pytest

import portal_files as pf
from conftest import BANK, build_zip, call, consent


def check(path, ds=pf.CALLS, month="2026-10"):
    ed = pf.inspect(path, ds, month)
    return ed, list(pf.read_rows(ed))


def test_valid_file(tmp_path):
    ed, rows = check(build_zip(tmp_path / "a.zip", pf.CALLS, "2026-10", [call("2026-10-05", BANK)], edition=3))
    assert (ed.edition, ed.data_from, ed.rows, len(rows)) == (3, "2026-10-01", 1, 1)


def test_consent_window_may_start_in_the_previous_month(tmp_path):
    p = build_zip(tmp_path / "a.zip", pf.CONSENTS, "2026-10", [consent("2026-09-26", BANK)],
                  through="2026-10-30", window=("2026-09-26", "2026-10-30"))
    ed, _ = check(p, pf.CONSENTS)
    assert (ed.data_from, ed.data_through) == ("2026-09-26", "2026-10-30")


@pytest.mark.parametrize("kw,rows,msg", [
    ({"declared": 9}, [call("2026-10-05", BANK)], "declara 9"),
    ({"header": ["x"]}, [call("2026-10-05", BANK)], "colunas"),
    ({"through": "2026-10-04"}, [call("2026-10-05", BANK)], "fora do período"),
    ({}, [call("2026-10-05", BANK)[:-1]], "colunas"),
])
def test_rejected_content(tmp_path, kw, rows, msg):
    with pytest.raises(pf.InvalidFile, match=msg):
        check(build_zip(tmp_path / "a.zip", pf.CALLS, "2026-10", rows, **kw))


def test_wrong_dataset_and_corrupt_zip(tmp_path):
    p = build_zip(tmp_path / "a.zip", pf.CALLS, "2026-10", [call("2026-10-05", BANK)])
    with pytest.raises(pf.InvalidFile):
        pf.inspect(p, pf.PAIRS, "2026-10")
    p.write_bytes(p.read_bytes()[:100])
    with pytest.raises(pf.InvalidFile, match="ilegível"):
        pf.inspect(p, pf.CALLS, "2026-10")


@pytest.mark.parametrize("bad", ["-1", "1.5", "", "x", "٣"])
def test_count_is_strict(bad):
    with pytest.raises(pf.InvalidFile):
        pf.count(bad)


def test_empty_is_missing_not_zero():
    assert pf.count("", empty_ok=True) is None and pf.count("0") == 0


def test_download_retries_and_404(tmp_path):
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            code = 404 if "2026-12" in self.path else 503 if len(hits) == 1 else 200
            body = b"zip" if code == 200 else b""
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        assert pf.download(pf.CALLS, "2026-10", tmp_path, url).read_bytes() == b"zip"
        assert len(hits) == 2
        assert pf.download(pf.CALLS, "2026-12", tmp_path, url) is None
        assert len(hits) == 3
    finally:
        srv.shutdown()
