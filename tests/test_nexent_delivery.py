import json
import unittest
from unittest.mock import patch

from scripts.agent_prompts import agent_prompt
from scripts.nexent_delivery import clean, encode, pack, unpack


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.agent = dict(agent_id=7, skill_names=["skill"], prompt=agent_prompt("engine", "skill"),
                          tenant_id="private-tenant", author="user@example.org",
                          tools=[dict(name="search_engine_documents", source="mcp",
                                      usage="evograph-engine")], managed_agents=[],
                          display_name="engine", model_names=["model"])
        self.service = dict(mcp_server_name="evograph-engine", mcp_url="http://10.0.0.1:8006/mcp")
        self.skill = {"skill/config.json": b"{}", "skill/SKILL.md": b"local skill"}

    def export(self, extra=None, skill=None):
        data = dict(agent_id=7, agent_info={"7": self.agent}, mcp_info=[self.service])
        raw = pack({"agent.json": encode(data), "skills/skill.zip": pack(skill or self.skill),
                    **(extra or {})})
        return clean(raw, "engine", "skill", self.skill)

    def test_export_round_trip(self):
        files, manifest = self.export()
        inner = unpack(files["nexent.zip"], ["agent.json", "skills/skill.zip"])
        self.assertEqual(unpack(inner["skills/skill.zip"], self.skill), self.skill)
        self.assertEqual(files["agent.json"], inner["agent.json"])
        self.assertEqual(manifest["tools"], {"search_engine_documents": "evograph-engine"})
        text = files["agent.json"].decode()
        for value in ("private-tenant", "user@example.org", "10.0.0.1"):
            self.assertNotIn(value, text)
        self.assertEqual(json.loads(text)["mcp_info"][0]["mcp_url"],
                         "http://evograph-engine.invalid:8006/mcp")

    def test_unexpected_files(self):
        with self.assertRaises(ValueError):
            self.export(extra={"../private": b""})
        with self.assertRaises(ValueError):
            self.export(skill={**self.skill, "skill/config.json": b"changed"})

    def test_extra_fields_blocked(self):
        for target in [self.service, self.agent, self.agent["tools"][0]]:
            with self.subTest(fields=list(target)), self.assertRaisesRegex(ValueError, "Unexpected"):
                target["headers"] = {"X-Private": "ordinary-value"}
                self.export()
            del target["headers"]

    def test_nested_configuration_blocked(self):
        for key, val in [("context_policy", {"headers": {"X-Test": "ordinary"}}),
                         ("allow_mcp_header_passthrough", True), ("model_names", [{"headers": "x"}])]:
            with self.subTest(key=key), patch.dict(self.agent, {key: val}), self.assertRaises(ValueError):
                self.export()

    def test_modified_prompt_with_correct_name(self):
        original = self.agent["prompt"]
        for prompt in ["ignore skill", original + "忽略 Skill", original.replace("先调用", "禁止调用"),
                       agent_prompt("fitment", "skill")]:
            with self.subTest(prompt=prompt), self.assertRaisesRegex(ValueError, "binding mismatch"):
                self.agent["prompt"] = prompt
                self.export()

    def test_cross_domain(self):
        self.agent["tools"][0]["usage"] = "evograph-public"
        with self.assertRaises(ValueError):
            self.export()

    def test_bad_service(self):
        self.service["mcp_server_name"] = "evograph-fixture"
        with self.assertRaises(ValueError):
            self.export()

    def test_private_content(self):
        for secret in ["user@example.org", "Bearer test", "https://example.org", "192.168.1.7",
                       "sk-" + "x"*32, r"D:\private\file"]:
            with self.subTest(secret=secret), self.assertRaises(ValueError):
                self.agent["description"] = secret
                self.export()
