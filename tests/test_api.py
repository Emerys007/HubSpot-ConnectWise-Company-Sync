import io
import unittest
from urllib.error import HTTPError

from h2cw.api import ApiError, ConnectWise, HubSpot, JsonTransport


class FakeTransport:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def request(self, method, url, headers, body=None):
        self.calls.append((method, url, headers, body))
        return self.pages.pop(0)


class FakeResponse:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return self.value


class ApiTests(unittest.TestCase):
    def test_hubspot_cursor_pagination(self):
        transport = FakeTransport([
            {"results": [{"id": "1"}], "paging": {"next": {"after": "abc"}}},
            {"results": [{"id": "2"}]},
        ])
        self.assertEqual([row["id"] for row in HubSpot("token", transport).companies()], ["1", "2"])
        self.assertIn("after=abc", transport.calls[1][1])

    def test_hubspot_repeated_cursor_fails(self):
        transport = FakeTransport([
            {"results": [], "paging": {"next": {"after": "abc"}}},
            {"results": [], "paging": {"next": {"after": "abc"}}},
        ])
        with self.assertRaises(ApiError):
            list(HubSpot("token", transport).companies())

    def test_connectwise_auth_and_patch(self):
        transport = FakeTransport([{"id": 9}])
        client = ConnectWise("https://example.test/v4_6_release/apis/3.0", "org", "pub", "priv", "cid", transport)
        client.patch(9, [{"field": "name", "after": "New"}])
        method, url, headers, body = transport.calls[0]
        self.assertEqual(method, "PATCH")
        self.assertTrue(url.endswith("/company/companies/9"))
        self.assertEqual(headers["clientId"], "cid")
        self.assertEqual(body, [{"op": "replace", "path": "/name", "value": "New"}])

    def test_connectwise_numbered_pages(self):
        transport = FakeTransport([[{"id": i} for i in range(1000)], [{"id": 1000}]])
        client = ConnectWise("https://example.test", "org", "pub", "priv", "cid", transport)
        self.assertEqual(len(list(client.companies())), 1001)
        self.assertIn("page=2", transport.calls[1][1])

    def test_retry_after_rate_limit(self):
        calls = []
        errors = [HTTPError("https://example.test", 429, "slow down", {"Retry-After": "2"}, io.BytesIO())]

        def opener(request, timeout):
            calls.append(request)
            if errors:
                raise errors.pop()
            return FakeResponse(b'{"ok": true}')

        sleeps = []
        result = JsonTransport(opener, sleeps.append).request("GET", "https://example.test", {})
        self.assertEqual(result, {"ok": True})
        self.assertEqual(sleeps, [2.0])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
