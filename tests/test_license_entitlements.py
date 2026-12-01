from core.license_entitlements import PRODUCT_FEATURES, effective_feature_access


def test_unlicensed_and_trial_installations_remain_non_blocking():
    for source in ("none", "trial"):
        result = effective_feature_access(source=source, status="active")
        assert result
        assert all(result.values())


def test_commercial_features_are_independent_and_missing_claims_fail_closed():
    result = effective_feature_access(
        source="license",
        status="active",
        claimed_features={
            "runtime.builtin": True,
            "runtime.enterprise_gateway": False,
            "runtime.private_ai": True,
        },
    )

    assert result["runtime.builtin"] is True
    assert result["runtime.enterprise_gateway"] is False
    assert result["runtime.private_ai"] is True
    assert result["agents.agentic"] is False


def test_legacy_commercial_feature_names_remain_non_blocking_until_renewal():
    result = effective_feature_access(
        source="license", status="active", claimed_features={"mcp": True, "ocr": True}
    )
    assert all(result.values())


def test_invalid_or_expired_commercial_license_disables_commercial_features():
    for status in ("expired", "revoked", "invalid"):
        result = effective_feature_access(
            source="license",
            status=status,
            claimed_features={feature.key: True for feature in PRODUCT_FEATURES},
        )
        assert not any(result.values())
