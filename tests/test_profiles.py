"""Per-task profile selection must not change the default route or receipt policy."""

import pytest

from delegation_receipts_plugin import routing


def mixed_config():
    return {
        "backend": "receipts",
        "backends": {
            "receipts": {"profiles": [{"name": "qa", "description": "Check builds"}]},
            "model_map": {
                "options": [{"name": "fast", "description": "Sort", "model": "small", "provider": "test"}],
                "default": "fast",
            },
        },
    }


def test_mixed_batch_keeps_model_default_off_profile_tasks():
    config = mixed_config()
    fields = routing.task_parameters(config)
    assert fields["profile"]["enum"] == ["qa"]
    assert "qa: Check builds" in fields["profile"]["description"]
    assert fields["option"]["enum"] == ["fast"]
    tasks = [{"profile": "qa"}, {"option": "fast"}, {}]
    profile, model, default = [routing.resolve_route(task, config) for task in tasks]
    assert profile == {"profile": "qa", "label": "qa"}
    assert model == default == {"provider": "test", "model": "small", "label": "fast"}


def test_bad_selector_does_not_change_sibling_routes():
    config = mixed_config()
    with pytest.raises(ValueError, match="not both"):
        routing.resolve_route({"profile": "qa", "option": "fast"}, config)
    with pytest.raises(ValueError, match="allowlist"):
        routing.resolve_route({"profile": ["qa"]}, config)
    assert routing.resolve_route({"option": "fast"}, config)["label"] == "fast"


@pytest.mark.parametrize(
    "profiles",
    [None, "qa", {}, [None, {}, {"name": []}, {"name": "../qa"}, {"name": "default"}, {"name": "qa "}]],
)
def test_invalid_grants_do_not_expose_profiles(profiles):
    config = mixed_config()
    config["backends"]["receipts"]["profiles"] = profiles
    assert routing.task_parameters(config) == routing.option_parameter(config)
    with pytest.raises(ValueError, match="allowlist"):
        routing.resolve_route({"profile": "qa"}, config)


def test_profile_only_does_not_change_parent_fallback():
    config = mixed_config()
    del config["backends"]["model_map"]
    config["backends"]["receipts"]["profiles"].append({"name": "qa", "description": "Other"})
    fields = routing.task_parameters(config)
    assert list(fields) == ["profile"]
    assert fields["profile"]["enum"] == ["qa"]
    assert "Check builds" in fields["profile"]["description"]
    assert routing.resolve_route({}, config) == {}


def test_profile_grants_are_not_imported_from_other_backends():
    config = mixed_config()
    backends = config["backends"]
    backends["profile_routes"] = backends.pop("receipts")
    assert routing.task_parameters(config) == routing.option_parameter(config)
    with pytest.raises(ValueError, match="allowlist"):
        routing.resolve_route({"profile": "qa"}, config)


def test_provider_exposes_both_selectors_and_keeps_receipt_contract():
    host = pytest.importorskip("agent.delegation_provider")
    import delegation_receipts_plugin as plugin

    provider = plugin._provider_class()()
    config = mixed_config()
    assert set(provider.task_parameters(config)) == {"profile", "option"}
    assert plugin.CONTRACT_INSPECT_ONLY in provider.description(config)
    assert "profile" in provider.description(config)
    with pytest.raises(host.DelegationRouteError, match="not both"):
        provider.route_task({"profile": "qa", "option": "fast"}, config)
    with pytest.raises(host.DelegationRouteError, match="allowlist"):
        provider.route_task({"profile": "other"}, config)
    assert provider.route_task({"profile": "qa"}, config) == {"profile": "qa", "label": "qa"}
    assert provider.route_task({}, config)["label"] == "fast"
    del config["backends"]["receipts"]
    assert provider.description(config) == plugin.ROUTE_NOTE + "\n\n" + plugin.CONTRACT_INSPECT_ONLY
