"""Tests that validate all 5 benchmark instances load correctly and have expected properties."""

from pathlib import Path

import pytest
import yaml

from cloud_benchmark.schema.instance import (
    AssertionType,
    BenchmarkInstance,
    Category,
    Difficulty,
    InstanceManifest,
)

# Project root and instances directory
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_INSTANCES_DIR = _PROJECT_ROOT / "instances"

# Mapping of instance_id to (relative yaml path, expected category, expected difficulty)
INSTANCE_SPECS = {
    "sg-connectivity-001": {
        "path": _INSTANCES_DIR / "diagnosis" / "sg-connectivity-001" / "instance.yaml",
        "category": Category.DIAGNOSIS,
        "difficulty": Difficulty.EASY,
    },
    "s3-policy-001": {
        "path": _INSTANCES_DIR / "security-hardening" / "s3-policy-001" / "instance.yaml",
        "category": Category.SECURITY_HARDENING,
        "difficulty": Difficulty.EASY,
    },
    "rds-public-001": {
        "path": _INSTANCES_DIR / "security-hardening" / "rds-public-001" / "instance.yaml",
        "category": Category.SECURITY_HARDENING,
        "difficulty": Difficulty.EASY,
    },
    "multi-az-web-001": {
        "path": _INSTANCES_DIR / "provisioning" / "multi-az-web-001" / "instance.yaml",
        "category": Category.PROVISIONING,
        "difficulty": Difficulty.MEDIUM,
    },
    "lambda-cascade-001": {
        "path": _INSTANCES_DIR / "incident-response" / "lambda-cascade-001" / "instance.yaml",
        "category": Category.INCIDENT_RESPONSE,
        "difficulty": Difficulty.HARD,
    },
}

ALL_INSTANCE_IDS = list(INSTANCE_SPECS.keys())


def _load_instance(instance_id: str) -> BenchmarkInstance:
    """Load a benchmark instance by its ID."""
    spec = INSTANCE_SPECS[instance_id]
    return BenchmarkInstance.from_yaml(spec["path"])


def _load_manifest() -> InstanceManifest:
    """Load the manifest.yaml file."""
    manifest_path = _INSTANCES_DIR / "manifest.yaml"
    with open(manifest_path) as f:
        data = yaml.safe_load(f)
    return InstanceManifest.model_validate(data)


class TestInstanceValidation:
    """Comprehensive validation of all 5 benchmark instances."""

    # --- Test 1: Each instance loads without error ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_instance_loads_without_error(self, instance_id: str):
        """Each instance YAML loads and validates as a BenchmarkInstance."""
        instance = _load_instance(instance_id)
        assert isinstance(instance, BenchmarkInstance)

    # --- Test 2: Each has the expected instance_id, category, difficulty ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_instance_id_matches(self, instance_id: str):
        """The instance_id in the YAML matches the expected value."""
        instance = _load_instance(instance_id)
        assert instance.instance_id == instance_id

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_category_matches(self, instance_id: str):
        """Each instance has the expected category."""
        instance = _load_instance(instance_id)
        expected = INSTANCE_SPECS[instance_id]["category"]
        assert instance.category == expected

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_difficulty_matches(self, instance_id: str):
        """Each instance has the expected difficulty."""
        instance = _load_instance(instance_id)
        expected = INSTANCE_SPECS[instance_id]["difficulty"]
        assert instance.difficulty == expected

    # --- Test 3: Each has at least 1 verification and at least 1 regression check ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_has_verification_checks(self, instance_id: str):
        """Each instance has at least 1 verification check."""
        instance = _load_instance(instance_id)
        assert len(instance.verification) >= 1

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_has_regression_checks(self, instance_id: str):
        """Each instance has at least 1 regression check."""
        instance = _load_instance(instance_id)
        assert len(instance.regression) >= 1

    # --- Test 4: All check IDs are unique within each instance ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_check_ids_unique(self, instance_id: str):
        """All verification + regression check IDs are unique within an instance."""
        instance = _load_instance(instance_id)
        all_ids = [c.id for c in instance.verification] + [c.id for c in instance.regression]
        assert len(all_ids) == len(set(all_ids)), (
            f"Duplicate check IDs in {instance_id}: "
            f"{[cid for cid in all_ids if all_ids.count(cid) > 1]}"
        )

    # --- Test 5: All verification checks have type "aws_api" ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_verification_checks_are_aws_api(self, instance_id: str):
        """All verification checks use the aws_api assertion type."""
        instance = _load_instance(instance_id)
        for check in instance.verification:
            assert check.type == AssertionType.AWS_API, (
                f"Check {check.id} in {instance_id} has type {check.type}, expected aws_api"
            )

    # --- Test 6: Each has a non-empty problem_statement ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_problem_statement_non_empty(self, instance_id: str):
        """Each instance has a non-empty problem statement."""
        instance = _load_instance(instance_id)
        assert instance.problem_statement is not None
        assert len(instance.problem_statement.strip()) > 0

    # --- Test 7: Infrastructure has baseline config ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_infrastructure_has_baseline(self, instance_id: str):
        """Each instance has an infrastructure baseline configuration."""
        instance = _load_instance(instance_id)
        assert instance.infrastructure.baseline is not None
        assert instance.infrastructure.baseline.terraform_dir is not None
        assert len(instance.infrastructure.baseline.terraform_dir) > 0

    # --- Test 8: Constraints have time_limit_seconds > 0 ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_constraints_time_limit_positive(self, instance_id: str):
        """Each instance has a positive time limit."""
        instance = _load_instance(instance_id)
        assert instance.constraints.time_limit_seconds > 0

    # --- Test 9: LocalStack compatible flag is true for all ---

    @pytest.mark.parametrize("instance_id", ALL_INSTANCE_IDS)
    def test_localstack_compatible(self, instance_id: str):
        """All current instances are LocalStack compatible."""
        instance = _load_instance(instance_id)
        assert instance.localstack.compatible is True

    # --- Test 10: Manifest loads with 5 entries ---

    def test_manifest_loads_with_five_entries(self):
        """The manifest.yaml loads as an InstanceManifest with exactly 5 entries."""
        manifest = _load_manifest()
        assert isinstance(manifest, InstanceManifest)
        assert len(manifest.instances) == 5

    # --- Test 11: All instance_ids in manifest exist as actual instance files ---

    def test_manifest_instance_ids_match_files(self):
        """Every instance_id in the manifest corresponds to an actual instance YAML file."""
        manifest = _load_manifest()
        for ref in manifest.instances:
            yaml_path = _INSTANCES_DIR / ref.path / "instance.yaml"
            assert yaml_path.exists(), (
                f"Manifest references {ref.instance_id} at {ref.path}, "
                f"but {yaml_path} does not exist"
            )
            # Also verify the referenced file loads and has the matching instance_id
            instance = BenchmarkInstance.from_yaml(yaml_path)
            assert instance.instance_id == ref.instance_id

    def test_manifest_categories_match_instances(self):
        """Category in manifest matches category in the actual instance YAML."""
        manifest = _load_manifest()
        for ref in manifest.instances:
            yaml_path = _INSTANCES_DIR / ref.path / "instance.yaml"
            instance = BenchmarkInstance.from_yaml(yaml_path)
            assert instance.category == ref.category, (
                f"Manifest says {ref.instance_id} is {ref.category}, "
                f"but instance.yaml says {instance.category}"
            )

    def test_manifest_difficulties_match_instances(self):
        """Difficulty in manifest matches difficulty in the actual instance YAML."""
        manifest = _load_manifest()
        for ref in manifest.instances:
            yaml_path = _INSTANCES_DIR / ref.path / "instance.yaml"
            instance = BenchmarkInstance.from_yaml(yaml_path)
            assert instance.difficulty == ref.difficulty, (
                f"Manifest says {ref.instance_id} is {ref.difficulty}, "
                f"but instance.yaml says {instance.difficulty}"
            )

    def test_manifest_localstack_flags_match_instances(self):
        """LocalStack compatible flag in manifest matches the actual instance YAML."""
        manifest = _load_manifest()
        for ref in manifest.instances:
            yaml_path = _INSTANCES_DIR / ref.path / "instance.yaml"
            instance = BenchmarkInstance.from_yaml(yaml_path)
            assert instance.localstack.compatible == ref.localstack_compatible, (
                f"Manifest says {ref.instance_id} localstack_compatible={ref.localstack_compatible}, "
                f"but instance.yaml says {instance.localstack.compatible}"
            )

    def test_all_known_instances_in_manifest(self):
        """Every instance we know about is listed in the manifest."""
        manifest = _load_manifest()
        manifest_ids = {ref.instance_id for ref in manifest.instances}
        for instance_id in ALL_INSTANCE_IDS:
            assert instance_id in manifest_ids, (
                f"Instance {instance_id} is not listed in manifest.yaml"
            )
