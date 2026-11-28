"""MCP 工具參數呼叫前驗證測試（AC-10）。"""

from __future__ import annotations

from tgbot.mcp.validate import field_names, required_names, validate_arguments


def problems(schema, arguments) -> list[str]:
    return validate_arguments(schema, arguments)


class TestPassThrough:
    def test_empty_schema_passes(self):
        assert problems({}, {"anything": 1}) == []

    def test_none_schema_passes(self):
        assert problems(None, {"anything": 1}) == []

    def test_non_dict_schema_passes(self):
        assert problems("not-a-schema", {"a": 1}) == []

    def test_schema_without_properties_passes(self):
        assert problems({"type": "object"}, {"a": 1}) == []

    def test_properties_not_dict_passes(self):
        assert problems({"properties": ["a"]}, {"a": 1}) == []

    def test_unknown_field_is_not_an_error(self):
        schema = {"properties": {"a": {"type": "string"}}}
        assert problems(schema, {"a": "x", "zzz": 1}) == []

    def test_non_dict_arguments_is_reported(self):
        got = problems({"properties": {"a": {"type": "string"}}}, ["a"])
        assert len(got) == 1
        assert "物件" in got[0]
        assert "array" in got[0]


class TestRequired:
    SCHEMA = {
        "properties": {"path": {"type": "string"}, "depth": {"type": "integer"}},
        "required": ["path", "depth"],
    }

    def test_missing_required_field(self):
        got = problems(self.SCHEMA, {"depth": 1})
        assert len(got) == 1
        assert "path" in got[0]

    def test_lists_every_missing_field(self):
        got = problems(self.SCHEMA, {})
        assert len(got) == 2
        assert any("path" in line for line in got)
        assert any("depth" in line for line in got)

    def test_present_required_passes(self):
        assert problems(self.SCHEMA, {"path": "a", "depth": 1}) == []

    def test_required_not_list_is_ignored(self):
        schema = {"properties": {"a": {"type": "string"}}, "required": "a"}
        assert problems(schema, {}) == []

    def test_null_value_counts_as_present(self):
        schema = {"properties": {"a": {}}, "required": ["a"]}
        assert problems(schema, {"a": None}) == []


class TestTypes:
    def test_string_expected_got_integer(self):
        got = problems({"properties": {"a": {"type": "string"}}}, {"a": 1})
        assert len(got) == 1
        assert "a" in got[0]
        assert "string" in got[0]
        assert "integer" in got[0]

    def test_integer_rejects_float(self):
        assert problems({"properties": {"a": {"type": "integer"}}}, {"a": 1.5})

    def test_integer_rejects_bool(self):
        assert problems({"properties": {"a": {"type": "integer"}}}, {"a": True})

    def test_integer_accepts_int(self):
        assert problems({"properties": {"a": {"type": "integer"}}}, {"a": 3}) == []

    def test_number_accepts_int_and_float(self):
        schema = {"properties": {"a": {"type": "number"}}}
        assert problems(schema, {"a": 3}) == []
        assert problems(schema, {"a": 3.5}) == []

    def test_number_rejects_bool(self):
        assert problems({"properties": {"a": {"type": "number"}}}, {"a": False})

    def test_boolean_only_accepts_bool(self):
        schema = {"properties": {"a": {"type": "boolean"}}}
        assert problems(schema, {"a": True}) == []
        assert problems(schema, {"a": 1})

    def test_object_and_array_types(self):
        assert problems({"properties": {"a": {"type": "object"}}}, {"a": {}}) == []
        assert problems({"properties": {"a": {"type": "array"}}}, {"a": []}) == []
        assert problems({"properties": {"a": {"type": "array"}}}, {"a": {}})

    def test_null_type(self):
        schema = {"properties": {"a": {"type": "null"}}}
        assert problems(schema, {"a": None}) == []
        assert problems(schema, {"a": 0})

    def test_unknown_type_passes(self):
        schema = {"properties": {"a": {"type": "weird"}}}
        assert problems(schema, {"a": object()}) == []

    def test_type_as_list_accepts_any_listed(self):
        schema = {"properties": {"a": {"type": ["string", "null"]}}}
        assert problems(schema, {"a": "x"}) == []
        assert problems(schema, {"a": None}) == []
        assert problems(schema, {"a": 1})

    def test_spec_not_dict_is_ignored(self):
        assert problems({"properties": {"a": "string"}}, {"a": 1}) == []


class TestEnum:
    SCHEMA = {"properties": {"mode": {"enum": ["fast", "slow"]}}}

    def test_enum_violation_lists_allowed(self):
        got = problems(self.SCHEMA, {"mode": "turbo"})
        assert len(got) == 1
        assert "fast" in got[0]
        assert "slow" in got[0]
        assert "turbo" in got[0]

    def test_enum_ok(self):
        assert problems(self.SCHEMA, {"mode": "fast"}) == []

    def test_enum_not_list_ignored(self):
        assert problems({"properties": {"m": {"enum": "fast"}}}, {"m": "x"}) == []


class TestMultipleProblems:
    def test_reports_all_problems_at_once(self):
        schema = {
            "properties": {
                "path": {"type": "string"},
                "depth": {"type": "integer"},
                "mode": {"enum": ["a", "b"]},
            },
            "required": ["path", "mode"],
        }
        got = problems(schema, {"depth": "x", "mode": "z"})
        assert len(got) == 3


class TestNested:
    def test_nested_object_property_type_error(self):
        schema = {
            "properties": {
                "opts": {
                    "type": "object",
                    "properties": {"depth": {"type": "integer"}},
                }
            }
        }
        got = problems(schema, {"opts": {"depth": "deep"}})
        assert len(got) == 1
        assert "opts.depth" in got[0]

    def test_array_items_type_error_reports_index(self):
        schema = {
            "properties": {"tags": {"type": "array", "items": {"type": "string"}}}
        }
        got = problems(schema, {"tags": ["ok", 7]})
        assert len(got) == 1
        assert "tags" in got[0]
        assert "第 2 個" in got[0]

    def test_array_items_ok(self):
        schema = {
            "properties": {"tags": {"type": "array", "items": {"type": "string"}}}
        }
        assert problems(schema, {"tags": ["a", "b"]}) == []

    def test_does_not_recurse_beyond_one_level(self):
        schema = {
            "properties": {
                "a": {
                    "type": "object",
                    "properties": {
                        "b": {
                            "type": "object",
                            "properties": {"c": {"type": "integer"}},
                        }
                    },
                }
            }
        }
        assert problems(schema, {"a": {"b": {"c": "bad"}}}) == []


class TestIntrospection:
    SCHEMA = {
        "properties": {"path": {"type": "string"}, "depth": {"type": "integer"}},
        "required": ["depth"],
    }

    def test_field_names(self):
        assert field_names(self.SCHEMA) == ("path", "depth")

    def test_required_names(self):
        assert required_names(self.SCHEMA) == ("depth",)

    def test_field_names_empty_schema(self):
        assert field_names({}) == ()
        assert field_names(None) == ()
        assert required_names("nope") == ()

    def test_required_names_ignores_non_string(self):
        assert required_names({"required": ["a", 1, None]}) == ("a",)
