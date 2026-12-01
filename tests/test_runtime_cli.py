import subprocess
from pathlib import Path

import pytest

from scripts import nexora_runtime

ROOT = Path(__file__).resolve().parents[1]


def test_private_enterprise_mode_starts_gpustack_without_ollama():
    command = nexora_runtime.build_command(
        "infra-up",
        {"ENV_FILE": "docs/local-runtime.env.example"},
        "private-enterprise",
        set(),
    )

    assert str(ROOT / "docker-compose.external-ai-runtime.yml") in command
    assert str(ROOT / "docker-compose.private-llm.yml") in command
    assert str(ROOT / "docker-compose.gpustack-branding.yml") in command
    assert "gpustack" in command
    assert "docling" in command
    assert "ollama" not in command
    assert "ollama-models" not in command
    assert "app" not in command
    assert "--remove-orphans" in command
    assert "--build" in command


def test_private_enterprise_can_disable_branded_console_for_rollback():
    command = nexora_runtime.build_command(
        "infra-up",
        {
            "ENV_FILE": "docs/local-runtime.env.example",
            "GPUSTACK_BRANDING": "disabled",
        },
        "private-enterprise",
        set(),
    )

    assert str(ROOT / "docker-compose.private-llm.yml") in command
    assert str(ROOT / "docker-compose.gpustack-branding.yml") not in command


def test_local_simple_mode_retains_bundled_ollama():
    command = nexora_runtime.build_command(
        "infra-up",
        {"ENV_FILE": "docs/local-runtime.env.example"},
        "local-simple",
        set(),
    )

    assert str(ROOT / "docker-compose.external-ai-runtime.yml") not in command
    assert "ollama" in command
    assert "ollama-models" in command
    assert "docling" in command
    assert "gpustack" not in command
    assert "docling" in command


def test_external_gateway_mode_disables_all_bundled_model_runtimes():
    command = nexora_runtime.build_command(
        "infra-up",
        {"ENV_FILE": "docs/local-runtime.env.example"},
        "external-gateway",
        set(),
    )

    assert str(ROOT / "docker-compose.external-ai-runtime.yml") in command
    assert str(ROOT / "docker-compose.private-llm.yml") not in command
    assert "ollama" not in command
    assert "gpustack" not in command


def test_docling_runtime_prefetches_persistent_thai_and_english_ocr_models():
    compose = (ROOT / "docker-compose.local-runtime.yml").read_text(encoding="utf-8")

    assert "docling-models:" in compose
    assert "nexora_docling_models:/opt/app-root/src/.cache/docling/models" in compose
    assert "--rapidocr-backend-lang onnxruntime:th" in compose
    assert "--rapidocr-backend-lang onnxruntime:en" in compose
    assert "DOCLING_SERVE_LOAD_MODELS_AT_BOOT" in compose
    assert "DOCLING_SERVE_IDLE_UNLOAD_SECONDS" in compose


def test_optional_features_add_tls_ocr_and_datadog_files():
    command = nexora_runtime.build_command(
        "up",
        {
            "ENV_FILE": "docs/local-runtime.env.example",
            "DATADOG_COMPOSE_FILE": "docker-compose.private-llm.yml",
        },
        "local-simple",
        {"tls", "ocr", "datadog"},
    )

    assert str(ROOT / "docker-compose.local-tls.yml") in command
    assert command[command.index("--profile") + 1] == "ocr"
    assert command.count(str(ROOT / "docker-compose.private-llm.yml")) == 1


def test_unknown_feature_fails_closed():
    with pytest.raises(ValueError, match="unsupported feature"):
        nexora_runtime.split_features("tls,unknown")


def test_runtime_switch_rejects_unknown_value():
    with pytest.raises(ValueError, match="GPUSTACK_BRANDING must be enabled or disabled"):
        nexora_runtime.parse_switch("maybe", name="GPUSTACK_BRANDING")


def test_runtime_config_rejects_unknown_settings(tmp_path):
    config = tmp_path / "runtime"
    config.write_text("MODE=local-simple\nSECRET=value\n", encoding="utf-8")

    with pytest.raises(ValueError, match="unsupported setting SECRET"):
        nexora_runtime.parse_config(config)


def test_private_enterprise_safe_app_deploy_does_not_build_gpustack(monkeypatch):
    commands = []
    monkeypatch.setattr(nexora_runtime, "print_command", lambda command: commands.append(list(command)))

    nexora_runtime.deploy_app(
        {"ENV_FILE": "docs/local-runtime.env.example"},
        "private-enterprise",
        {"tls"},
        dry_run=True,
    )

    assert commands[0][-3:] == ["stop", "ollama", "ollama-models"]
    assert commands[1][-2:] == ["stop", "docling"]
    assert commands[2][-3:] == ["stop", "app", "line-bridge"]
    assert commands[3][-2:] == ["build", "app"]
    assert commands[4][-2:] == ["app", "line-bridge"]
    assert "--no-build" in commands[4]
    assert commands[5][-1:] == ["docling"]
    assert "--no-build" in commands[5]
    assert commands[6][-1] == "tls-gateway"
    assert "--no-build" in commands[6]


def test_deploy_rolls_back_previous_app_image_after_failed_health_check(monkeypatch):
    rollback = []

    def fake_run(command, *, dry_run):
        assert dry_run is False
        if "build" in command:
            raise subprocess.CalledProcessError(1, command)

    def fake_best_effort(command, *, env=None):
        rollback.append((list(command), dict(env or {})))
        return True

    monkeypatch.setattr(nexora_runtime, "run", fake_run)
    monkeypatch.setattr(nexora_runtime, "_run_best_effort", fake_best_effort)
    monkeypatch.setattr(nexora_runtime, "_current_app_image", lambda *_args: "sha256:previous")
    monkeypatch.setattr(nexora_runtime, "_service_runtime_state", lambda *_args: ("gpu", "started", "0"))
    monkeypatch.setattr(nexora_runtime, "check_host_capacity", lambda *_args, **_kwargs: None)

    with pytest.raises(subprocess.CalledProcessError):
        nexora_runtime.deploy_app(
            {"ENV_FILE": "docs/local-runtime.env.example"},
            "private-enterprise",
            set(),
            dry_run=False,
        )

    assert any(env.get("NEXORA_APP_IMAGE") == "sha256:previous" for _command, env in rollback)
    assert any(command[-1:] == ["docling"] for command, _env in rollback)


def test_host_preflight_blocks_known_mongo_kernel_and_low_capacity():
    errors, warnings = nexora_runtime.assess_host_capacity(
        mode="private-enterprise",
        kernel_release="7.0.0-1020-azure",
        total_memory=8 * 1024**3,
        available_memory=1024**3,
        swap_total=0,
        swap_free=0,
        disk_available=3 * 1024**3,
    )

    assert any("mongo:8.0" in error for error in errors)
    assert any("Docker storage" in error for error in errors)
    assert any("stop memory-heavy" in error for error in errors)
    assert any("requires swap" in error for error in errors)
    assert not any("No swap" in warning for warning in warnings)


def test_host_preflight_uses_free_swap_instead_of_installed_swap():
    errors, _warnings = nexora_runtime.assess_host_capacity(
        mode="private-enterprise",
        kernel_release="6.17.0-1022-azure",
        total_memory=16 * 1024**3,
        available_memory=2 * 1024**3,
        swap_total=4 * 1024**3,
        swap_free=0,
        disk_available=20 * 1024**3,
    )

    assert any("free swap" in error for error in errors)


def test_preflight_command_fails_when_host_capacity_is_unsafe(monkeypatch):
    monkeypatch.setattr(
        nexora_runtime,
        "parse_config",
        lambda _path: {"MODE": "private-enterprise"},
    )
    monkeypatch.setattr(nexora_runtime, "run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        nexora_runtime,
        "check_host_capacity",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("unsafe capacity")),
    )

    assert nexora_runtime.main(["preflight"]) == 2
