import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import radar
from backend.reports import research_library as shelf


class Links(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.links = []
        self.ids = set()
        self.feed(body.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href","src") and value:
                self.links.append(value)
            if key == "id":
                self.ids.add(value)


class CatalogTest(unittest.TestCase):
    def test_local_report_links_with_and_without_the_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            url = "/research/2027-01-02-case/index.html"
            radar.write(root / url[1:], '<a href="../../reports/index.html">返回</a>'
                        '<a href="../../followup.html" style="color:white">跟进</a>')
            self.assertEqual(Links(shelf.resource(root, url)[0]).links,
                             ["/#research", "../../followup.html"])
            radar.write(root / "frontend/dist/index.html", "test")
            self.assertEqual(Links(shelf.resource(root, url)[0]).links,
                             ["/app/#research", "/app/#followup"])

    def test_new_reports_and_optional_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"research/2027-01-02-new/index.html"
            radar.write(path,"<title>Future &amp; next</title>")
            radar.write(path.parent/"private/index.html","not an entry")
            radar.write(root/"research/2027-02-30-bad/index.html","not a date")
            radar.write(root/"reports/market-2027-01-01.md","# Earlier\n\nSummary")
            radar.write(root/"reports/2027-01-01.md","duplicate daily")
            self.assertEqual([x["title"] for x in shelf.catalog(root)],["Future & next","Earlier"])
            self.assertIn(b"Future",shelf.resource(root,"/research/2027-01-02-new/index.html")[0])
            self.assertIsNone(shelf.resource(root,"/research/2027-01-02-new/private/index.html"))
            for key in ("2027-01-03-link","2027-01-04-link"):
                if "03" in key:
                    (root/"research"/key).symlink_to(path.parent,target_is_directory=True)
                else:
                    (root/"research"/key).mkdir()
                    (root/"research"/key/"index.html").symlink_to(path)
                self.assertIsNone(shelf.resource(root,"/research/"+key+"/index.html"))
            self.assertEqual(len(shelf.catalog(root)),2)

    def test_loopback_assets_and_anchors(self):
        root=radar.ROOT
        for x in shelf.catalog(root):
            if not x.get("path","").startswith("research/"):
                continue
            url="/"+x["path"]
            body,ctype=shelf.resource(root,url)
            self.assertEqual(ctype,"text/html")
            content=Links(body)
            for anchor in x.get("links",{}).values():
                self.assertIn(anchor[1:],content.ids)
            for href in content.links:
                link=urlsplit(urljoin(url,href))
                if link.path == "/app/":
                    self.assertIn(link.fragment, ("validation","research","outreach","needs","followup"))
                    continue
                if link.scheme or link.path in (url,"/","/followup.html"):
                    continue
                self.assertIsNotNone(shelf.resource(root,link.path),link.path)
        for group,files in shelf.ASSETS.items():
            for name in files.split():
                url=f"/research/{group}/{name}"
                self.assertIsNotNone(shelf.resource(root,url),url)

    def test_no_directory_or_code_access(self):
        prefix="/research/2026-12-22-lab/"
        for part in ["","run/ct.cjs","audit.py","shots/","../index.html","../../data/validation.json",
                     "%2e%2e/index.html","results/../audit.py","index.html?x=1","shots/other.jpg"]:
            self.assertIsNone(shelf.resource(radar.ROOT,prefix+part),part)
