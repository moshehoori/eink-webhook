"""Ramat Gan Shabbat-time source and display tests."""
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import render as r


def response(items, geonameid=293788, tzid="Asia/Jerusalem"):
    data = {"location": {"geonameid": geonameid, "tzid": tzid}, "items": items}
    return io.BytesIO(json.dumps(data).encode("utf-8"))


class ShabbatTimeTests(unittest.TestCase):
    def test_weekday_omits_tile_without_calling_source(self):
        def fail_if_called(*args, **kwargs):
            raise AssertionError("Hebcal should not be called on weekdays")
        self.assertIsNone(r.shabbat_data_for_date(date(2027, 1, 3), fail_if_called))

    def test_friday_selects_only_exact_date_candle_time(self):
        seen = {}
        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            return response([
                {"category": "candles", "date": "2027-01-01T16:27:00+02:00"},
                {"category": "havdalah", "date": "2027-01-02T17:27:00+02:00"},
            ])
        tile = r.shabbat_data_for_date(date(2027, 1, 1), opener)
        self.assertEqual(tile, {"label": "כניסת שבת", "value": "16:27", "detail": "רמת גן · Hebcal", "kind": "candles"})
        query = parse_qs(urlparse(seen["url"]).query)
        self.assertEqual(query["geonameid"], ["293788"])
        self.assertEqual((query["gy"], query["gm"], query["gd"]), (["2027"], ["1"], ["1"]))
        self.assertEqual(query["i"], ["on"])
        self.assertEqual(seen["timeout"], 8)

    def test_saturday_selects_havdalah_only(self):
        tile = r.shabbat_data_for_date(
            date(2027, 1, 2),
            lambda request, timeout: response([
                {"category": "candles", "date": "2027-01-01T16:27:00+02:00"},
                {"category": "havdalah", "date": "2027-01-02T17:27:00+02:00"},
            ]),
        )
        self.assertEqual(tile, {"label": "יציאת שבת", "value": "17:27", "detail": "רמת גן · Hebcal", "kind": "havdalah"})

    def test_source_failure_or_wrong_location_fails_closed(self):
        failed = r.shabbat_data_for_date(date(2027, 1, 1), lambda request, timeout: (_ for _ in ()).throw(OSError("offline")))
        wrong_city = r.shabbat_data_for_date(date(2027, 1, 1), lambda request, timeout: response(
            [{"category": "candles", "date": "2027-01-01T16:27:00+02:00"}], geonameid=281184))
        self.assertEqual(failed["value"], "לא זמין")
        self.assertEqual(wrong_city["value"], "לא זמין")

    def test_missing_or_wrong_date_event_never_uses_a_time(self):
        tile = r.shabbat_data_for_date(
            date(2027, 1, 1),
            lambda request, timeout: response([
                {"category": "candles", "date": "2026-12-25T16:27:00+02:00"},
                {"category": "candles", "date": "2027-01-02T16:27:00+02:00"},
            ]),
        )
        self.assertEqual(tile["value"], "לא זמין")

    def test_shabbat_layout_renders_both_sizes_and_differs_from_weekday(self):
        payload = {
            "mode": "infographic", "title": "היום שלנו",
            "parcels": {"label": "חבילות", "value": "0", "detail": "דואר: נמסר 30.12 · לא אושר"},
            "weather": {"label": "מזג אוויר · רמת גן", "value": "10°–17°", "detail": "מעונן חלקית", "rain": "3% עד 06:00 · 0% מ־07:00"},
            "wolt": {"label": "קרדיט Wolt", "value": "₪0.00", "detail": "נבדק: 31.12"},
        }
        weekday = r.render_payload(payload, 792, 528)
        for tile in (
            {"label": "כניסת שבת", "value": "16:27", "detail": "רמת גן · Hebcal", "kind": "candles"},
            {"label": "יציאת שבת", "value": "17:27", "detail": "רמת גן · Hebcal", "kind": "havdalah"},
        ):
            weekend = dict(payload, shabbat=tile)
            for size in r.SIZES.values():
                sample = r.render_payload(weekend, *size)
                self.assertEqual(sample.mode, "1")
                self.assertEqual(sample.size, size)
                self.assertNotEqual(sample.tobytes(), r.render_payload(payload, *size).tobytes())

    def test_cli_computes_a_fresh_tile_and_removes_supplied_stale_one(self):
        base = {
            "mode": "infographic", "title": "היום שלנו",
            "parcels": {"label": "חבילות", "value": "0", "detail": "בדיקה"},
            "weather": {"label": "מזג אוויר · רמת גן", "value": "10°–17°", "detail": "בהיר", "rain": "0%"},
            "wolt": {"label": "קרדיט Wolt", "value": "₪0.00"},
            "shabbat": {"label": "ישן", "value": "99:99", "detail": "ישן", "kind": "candles"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.json"
            output = Path(tmp) / "out"
            source.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            with patch.object(r, "shabbat_data_for_date", return_value=None) as fetch:
                with patch.object(sys, "argv", ["render.py", str(source), str(output)]):
                    r.main()
                fetch.assert_called_once_with()
            rendered = json.loads((output / "payload.json").read_text(encoding="utf-8"))
            self.assertNotIn("shabbat", rendered)


if __name__ == "__main__":
    unittest.main()
