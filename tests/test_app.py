"""The installable app: every file it needs offline is listed, and its icons are what they claim."""
import json
import os
import re
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server                                                           # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web")


def text(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class AppTest(unittest.TestCase):
    def test_offline_list_matches_the_folder(self):
        listed = re.search(r"FILES = `(.*?)`", text("sw.js"), re.S).group(1).split()
        self.assertEqual(len(listed), len(set(listed)))
        there = {f for f in os.listdir(WEB) if not f.endswith("license.txt") and f != "sw.js"}
        self.assertEqual(set(listed) - {"./"}, there)

    def test_same_computer_names_online_and_offline(self):
        listed = re.split(r"\|\s*", re.search(r"NAMES = `(.*?)`", text("solo.js"), re.S).group(1))
        self.assertEqual(listed, server.BOT_NAMES)
        self.assertEqual(len({n.lower() for n in listed}), len(listed))
        self.assertGreater(len(listed), 100)
        self.assertTrue(all(2 <= len(n) <= 16 and n == n.strip() for n in listed))

    def test_icons(self):
        for icon in json.loads(text("app.webmanifest"))["icons"] + [{"src": "icon-180.png", "sizes": "180x180"}]:
            with open(os.path.join(WEB, icon["src"]), "rb") as f:
                head = f.read(24)
            self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual("%dx%d" % struct.unpack(">II", head[16:]), icon["sizes"])


if __name__ == "__main__":
    unittest.main()
