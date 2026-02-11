"""Tests for verification assertions."""

from cloud_benchmark.verification.assertions import resolve_template_vars


class TestTemplateResolution:
    def test_simple_replacement(self):
        result = resolve_template_vars("${output.vpc_id}", {"vpc_id": "vpc-123"})
        assert result == "vpc-123"

    def test_multiple_replacements(self):
        result = resolve_template_vars(
            "${output.sg1} and ${output.sg2}",
            {"sg1": "sg-aaa", "sg2": "sg-bbb"},
        )
        assert result == "sg-aaa and sg-bbb"

    def test_unresolved_stays(self):
        result = resolve_template_vars("${output.missing}", {})
        assert result == "${output.missing}"

    def test_dict_resolution(self):
        result = resolve_template_vars(
            {"GroupIds": ["${output.sg_id}"]},
            {"sg_id": "sg-123"},
        )
        assert result == {"GroupIds": ["sg-123"]}

    def test_list_resolution(self):
        result = resolve_template_vars(
            ["${output.a}", "${output.b}"],
            {"a": "1", "b": "2"},
        )
        assert result == ["1", "2"]

    def test_no_template(self):
        result = resolve_template_vars("plain text", {"key": "val"})
        assert result == "plain text"

    def test_non_string_passthrough(self):
        assert resolve_template_vars(42, {}) == 42
        assert resolve_template_vars(True, {}) is True
        assert resolve_template_vars(None, {}) is None
