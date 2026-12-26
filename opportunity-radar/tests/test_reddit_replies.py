"""Public post and comment reader tests. All network objects are synthetic."""
import http.client
import json
import unittest
from unittest.mock import patch

from backend.collectors.reddit_replies import fetch_replies

BASE = "https://www.reddit.com/r/TestSub/comments/post1/comment/"
TARGET = "longid123456789"
URL = BASE + TARGET + "/"
POST = "https://www.reddit.com/r/testsub/comments/post1/"
POST_COMMENTS = POST + "comment/"
FAIL = {"status": "unavailable", "replies": []}


def listing(*rows):
    return dict(kind="Listing", data=dict(children=list(rows), after=None, before=None))


def comment(cid, parent=TARGET, **changes):
    base = dict(id=cid, parent_id="t1_" + parent, link_id="t3_post1", subreddit="testsub",
                author="test_writer", body="untrusted message", created_utc=1730000000, replies="", locked=False)
    return dict(kind="t1", data={**base, **changes})


def tree(*children):
    post = dict(kind="t3", data=dict(id="post1", subreddit="TestSub", locked=False, archived=False))
    root = comment(TARGET, "ancestor", author="test_owner", replies=listing(*children) if children else "")
    return [listing(post), listing(root)]


def post_tree(*children, **changes):
    post = tree()[0]["data"]["children"][0]
    post["data"].update({"author": "test_owner", "selftext": "Example", **changes})
    return [listing(post), listing(*children)]


def direct(cid, **changes):
    return comment(cid, parent_id="t3_post1", **changes)


class PublicCommentTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("backend.collectors.reddit_replies.http.client.HTTPSConnection")
        self.addCleanup(patcher.stop)
        self.https = patcher.start()
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.headers = {"Content-Type": "application/json; charset=utf-8"}
        self.response.getheader.side_effect = self.headers.get

    def read(self, payload, url=URL):
        self.response.read.return_value = json.dumps(payload).encode()
        return fetch_replies(url)

    def test_fixed_public_request(self):
        self.assertEqual(self.read(tree()), {"status": "ok", "replies": []})
        self.https.assert_called_once_with("www.reddit.com", timeout=8)
        self.conn.request.assert_called_once()
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args[0], "GET")
        self.assertTrue(args[1].startswith(URL.split(".com")[1] + ".json?context=0&"))
        self.assertEqual(set(kwargs["headers"]), {"Accept", "Cache-Control", "User-Agent"})
        self.response.read.assert_called_once_with(1_048_577)
        self.conn.close.assert_called_once()

    def test_reject_invalid_links_before_connecting(self):
        for path in (URL + "?token=x", URL + "#x", URL + "\n", URL.replace("https:", "http:"),
                     URL.replace("www.", "x@www."), URL.replace(".com", ".com.example"),
                     URL.replace("TestSub", ".."), URL.replace("TestSub", "%2Fprivate"),
                     URL.replace(TARGET, "abc/123"), URL.replace(TARGET, ""), None, []):
            self.assertEqual(fetch_replies(path), FAIL)
        self.https.assert_not_called()

    def test_only_normalized_post_url_is_requested(self):
        for path in (POST + "?x=y", POST + "slug/", POST + "#frag", POST.rstrip("/"),
                     POST.replace("testsub", "a"*33), POST.replace("post1", "x"*33),
                     POST.replace("www.", "old."), POST.replace("https:", "http:"),
                     POST.replace(".com", ".com.example"), POST.replace("testsub", "%2Fprivate")):
            self.assertEqual(fetch_replies(path), FAIL)
        self.https.assert_not_called()
        self.assertEqual(self.read(post_tree(num_comments=0), POST), {"status": "ok", "replies": []})
        self.https.assert_called_once_with("www.reddit.com", timeout=8)
        self.conn.request.assert_called_once()
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args, ("GET", "/r/testsub/comments/post1/.json?limit=100&raw_json=1"))
        self.assertEqual(set(kwargs["headers"]), {"Accept", "Cache-Control", "User-Agent"})
        self.response.read.assert_called_once_with(1_048_577)
        self.conn.close.assert_called_once()

    def test_post_direct_and_nested_replies_exclude_authors_and_untrusted_content(self):
        nested = comment("next", "own", created_utc=1730000020)
        own = direct("own", author="TEST_OWNER", replies=listing(nested))
        first = direct("first", permalink="https://example.invalid/override")
        second = direct("other", created_utc=1730000010)
        flagged = direct("alsoown", is_submitter=True)
        result = self.read(post_tree(second, own, first, flagged, num_comments=5), POST)
        self.assertEqual(result, {"status": "ok", "replies": [
            dict(url=POST_COMMENTS + "first/", kind="direct", parent_url="", posted_at="2024-10-27T03:33:20+00:00"),
            dict(url=POST_COMMENTS + "other/", kind="direct", parent_url="", posted_at="2024-10-27T03:33:30+00:00"),
            dict(url=POST_COMMENTS + "next/", kind="nested", parent_url=POST_COMMENTS + "own/",
                 posted_at="2024-10-27T03:33:40+00:00"),
        ]})

    def test_post_excludes_foreign_branches_and_reports_truncation(self):
        for bad in [comment("unrelated"), direct("x", link_id="t3_other"),
                    direct("wrong", subreddit="other", replies=listing(comment("child", "wrong"))),
                    direct("malformed", subreddit=None), direct("ambiguous", author=" test_owner "),
                    direct("first"), direct("deleted", body="[deleted]"), direct("x"*33),
                    {"kind": "more", "data": {"count": 10}}]:
            result = self.read(post_tree(direct("first"), bad), POST)
            self.assertEqual(result["status"], "partial")
            self.assertEqual([item["url"] for item in result["replies"]], [POST_COMMENTS + "first/"])
        self.assertEqual(self.read(post_tree(num_comments=3), POST), {"status": "partial", "replies": []})
        paged = post_tree()
        paged[1]["data"]["after"] = "next"
        self.assertEqual(self.read(paged, POST), {"status": "partial", "replies": []})

    def test_post_requires_verified_author_and_thread(self):
        for change in (dict(id="another"), dict(subreddit="other"), dict(author=None),
                       dict(author="[deleted]"), dict(author_is_blocked=True), dict(selftext="[unavailable]")):
            self.assertEqual(self.read(post_tree(direct("test"), **change), POST), FAIL)
        for change in [dict(selftext="[deleted]"), dict(removed_by_category="moderator")]:
            self.assertEqual(self.read(post_tree(**change), POST), {"status": "deleted", "replies": []})
        for change in [dict(locked=True), dict(archived=True)]:
            self.assertEqual(self.read(post_tree(num_comments=0, **change), POST), {"status": "locked", "replies": []})
        self.response.status = 403
        self.assertEqual(self.read(post_tree(), POST), FAIL)

    def test_missing_or_invalid_total_does_not_prove_an_empty_post(self):
        for change in ({}, dict(num_comments=False), dict(num_comments=None), dict(num_comments="0"),
                       dict(num_comments=-1), dict(locked=True)):
            self.assertEqual(self.read(post_tree(**change), POST), {"status": "partial", "replies": []})
        result = self.read(post_tree(direct("first")), POST)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([r["url"] for r in result["replies"]], [POST_COMMENTS + "first/"])

    def test_only_public_metadata_and_not_my_own_turns(self):
        final = comment("followup", "mine", created_utc=1730000020)
        mine = comment("mine", "first", author="TEST_OWNER", replies=listing(final))
        first = comment("first", replies=listing(mine), permalink="https://example.invalid/evil")
        self.assertEqual(self.read(tree(first)), {"status": "ok", "replies": [
            dict(url=BASE + "first/", kind="direct", parent_url=URL, posted_at="2024-10-27T03:33:20+00:00"),
            dict(url=BASE + "followup/", kind="nested", parent_url=BASE + "mine/",
                 posted_at="2024-10-27T03:33:40+00:00"),
        ]})

    def test_no_unrelated_threads_or_siblings(self):
        siblings = tree(comment("real"), comment("sibling", "ancestor"),
                        comment("wrongpost", link_id="t3_another"), comment("fake", subreddit="other"))
        siblings[1]["data"]["children"].append(comment("unrelated", "ancestor"))
        result = self.read(siblings)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([r["url"] for r in result["replies"]], [BASE + "real/"])
        for part, field, value in [(0, "id", "other"), (1, "id", "other"), (1, "author", None),
                                   (1, "link_id", "other"), (1, "subreddit", "elsewhere")]:
            wrong = tree(comment("wrong"))
            wrong[part]["data"]["children"][0]["data"][field] = value
            self.assertEqual(self.read(wrong), FAIL)

    def test_incomplete_results_never_report_success(self):
        paged = listing()
        paged["data"]["after"] = "next"
        missing = comment("missing")
        del missing["data"]["replies"]
        for other in (dict(kind="more", data={"count": 10}), None, {}, missing, comment("same"),
                      comment("removed", body="[removed]"), comment("blocked", author_is_blocked=True),
                      comment("badtime", created_utc=""), comment("large", created_utc=10**90),
                      comment("next", replies=paged), comment("badpath?id=1")):
            result = self.read(tree(comment("same"), other))
            self.assertEqual(result["status"], "partial")
            self.assertEqual(sum(r["url"] == BASE + "same/" for r in result["replies"]), 1)
            self.assertTrue(all(r["url"] in [BASE + x + "/" for x in ("same", "missing", "next")]
                                for r in result["replies"]))

    def test_visible_removal_and_lock(self):
        for part, field in ((0, "locked"), (0, "archived"), (1, "locked")):
            data = tree(comment("valid"))
            data[part]["data"]["children"][0]["data"][field] = True
            answer = self.read(data)
            self.assertEqual(answer["status"], "locked")
            self.assertEqual(len(answer["replies"]), 1)
        data = tree()
        data[1]["data"]["children"][0]["data"]["body"] = "[deleted]"
        self.assertEqual(self.read(data), {"status": "deleted", "replies": []})

    def test_errors_staleness_and_limits(self):
        for code in (302, 401, 403, 404, 429, 500):
            self.response.status = code
            self.assertEqual(self.read(tree()), FAIL)
        self.response.read.assert_not_called()
        self.response.status = 200
        self.headers["Age"] = "900"
        self.assertEqual(self.read(tree()), FAIL)
        self.headers["Age"] = "0"
        self.headers["Content-Type"] = "text/html"
        self.assertEqual(self.read(tree()), FAIL)
        self.headers["Content-Type"] = "application/json"
        for raw in [b"bad json", b"null", b"[]", b"[{}, {}]", json.dumps(tree()).encode() + b" " * 1048576]:
            self.response.read.return_value = raw
            self.assertEqual(fetch_replies(URL), FAIL)
        for error in (TimeoutError(), http.client.IncompleteRead(b"")):
            self.conn.request.reset_mock()
            self.response.read.side_effect = error
            self.assertEqual(fetch_replies(URL), FAIL)
            self.conn.request.assert_called_once()
