import unittest

from h2cw.planner import domain, plan


class PlannerTests(unittest.TestCase):
    def test_domain_normalization(self):
        self.assertEqual(domain("HTTPS://WWW.Example.com/path"), "example.com")
        self.assertEqual(domain("example.com"), "example.com")
        self.assertIsNone(domain("no-host"))

    def test_unique_match_and_changes(self):
        source = [{"id": "7", "properties": {"domain": "acme.example", "name": "Acme", "phone": "123"}}]
        target = [{"id": 9, "website": "https://www.acme.example", "name": "Old", "phoneNumber": "123"}]
        result = plan(source, target)
        self.assertEqual(result[0]["status"], "update")
        self.assertEqual(result[0]["target_id"], 9)
        fields = {change["field"] for change in result[0]["changes"]}
        self.assertEqual(fields, {"name"})

    def test_duplicate_source_and_target_are_review_only(self):
        a = {"id": "1", "properties": {"domain": "same.example"}}
        b = {"id": "2", "properties": {"domain": "same.example"}}
        t = {"id": 3, "website": "same.example"}
        self.assertEqual([d["status"] for d in plan([a, b], [t])], ["review", "review"])
        self.assertEqual(plan([a], [t, {"id": 4, "website": "www.same.example"}])[0]["status"], "review")

    def test_blank_values_do_not_erase_target(self):
        source = [{"id": "1", "properties": {"domain": "a.example", "name": ""}}]
        target = [{"id": 3, "website": "a.example", "name": "Keep"}]
        self.assertEqual(plan(source, target)[0]["status"], "unchanged")

    def test_missing_domain_and_missing_match(self):
        source = [{"id": "1", "properties": {"name": "No domain"}},
                  {"id": "2", "properties": {"domain": "a.example"}}]
        self.assertEqual([d["reason"] for d in plan(source, [])],
                         ["missing or invalid HubSpot domain", "no ConnectWise company with this domain"])

    def test_source_ids_must_be_unique(self):
        with self.assertRaises(ValueError):
            plan([{"id": "1"}, {"id": "1"}], [])


if __name__ == "__main__":
    unittest.main()
