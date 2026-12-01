#!/usr/bin/env python3
"""Small, secret-safe Compose launcher for supported NexoraAI modes."""

from __future__ import annotations

import argparse
import os
import platform
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / ".env.nexora-runtime"
ALLOWED_CONFIG_KEYS = {
    "MODE",
    "FEATURES",
    "ENV_FILE",
    "DATADOG_COMPOSE_FILE",
    "DOCKER_COMMAND",
    "GPUSTACK_BRANDING",
}
MODES = {"local-simple", "private-enterprise", "external-gateway"}
FEATURES = {"tls", "ocr", "datadog"}
SWITCH_VALUES = {"enabled": True, "disabled": False}


def parse_config(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}:{number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in ALLOWED_CONFIG_KEYS:
            raise ValueError(f"{path}:{number}: unsupported setting {key}")
        result[key] = value.strip()
    return result


def split_features(value: str) -> set[str]:
    requested = {item.strip() for item in value.split(",") if item.strip()}
    unknown = requested - FEATURES
    if unknown:
        raise ValueError(f"unsupported feature(s): {', '.join(sorted(unknown))}")
    return requested


def parse_switch(value: str, *, name: str) -> bool:
    normalized = value.strip().lower()
    if normalized not in SWITCH_VALUES:
        raise ValueError(f"{name} must be enabled or disabled")
    return SWITCH_VALUES[normalized]


def compose_files(
    mode: str,
    features: set[str],
    datadog_file: str = "",
    *,
    gpustack_branding: bool = True,
) -> list[Path]:
    if mode not in MODES:
        raise ValueError(f"unsupported mode: {mode}")
    files = [ROOT / "docker-compose.local-runtime.yml"]
    if mode in {"private-enterprise", "external-gateway"}:
        files.append(ROOT / "docker-compose.external-ai-runtime.yml")
    if mode == "private-enterprise":
        files.append(ROOT / "docker-compose.private-llm.yml")
        if gpustack_branding:
            files.append(ROOT / "docker-compose.gpustack-branding.yml")
    if "tls" in features:
        files.append(ROOT / "docker-compose.local-tls.yml")
    if "datadog" in features:
        if not datadog_file:
            raise ValueError("FEATURES includes datadog but DATADOG_COMPOSE_FILE is empty")
        path = Path(datadog_file)
        files.append(path if path.is_absolute() else ROOT / path)
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        raise ValueError(f"Compose file not found: {', '.join(missing)}")
    return files


def compose_prefix(settings: dict[str, str], mode: str, features: set[str]) -> list[str]:
    docker_command = settings.get("DOCKER_COMMAND", "docker")
    command = [*shlex.split(docker_command), "compose"]
    env_file = settings.get("ENV_FILE", ".env.local-runtime")
    env_path = Path(env_file)
    env_path = env_path if env_path.is_absolute() else ROOT / env_path
    command.extend(["--env-file", str(env_path)])
    gpustack_branding = parse_switch(
        settings.get("GPUSTACK_BRANDING", "enabled"), name="GPUSTACK_BRANDING"
    )
    for path in compose_files(
        mode,
        features,
        settings.get("DATADOG_COMPOSE_FILE", ""),
        gpustack_branding=gpustack_branding,
    ):
        command.extend(["-f", str(path)])
    if "ocr" in features:
        command.extend(["--profile", "ocr"])
    return command


def base_compose_prefix(settings: dict[str, str]) -> list[str]:
    """Compose prefix used to stop legacy services hidden by mode overlays."""

    docker_command = settings.get("DOCKER_COMMAND", "docker")
    env_path = Path(settings.get("ENV_FILE", ".env.local-runtime"))
    env_path = env_path if env_path.is_absolute() else ROOT / env_path
    return [
        *shlex.split(docker_command),
        "compose",
        "--env-file",
        str(env_path),
        "-f",
        str(ROOT / "docker-compose.local-runtime.yml"),
    ]


def _gib(value: int) -> float:
    return value / (1024**3)


def _memory_capacity() -> tuple[int, int, int, int]:
    values: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
        key, raw = line.split(":", 1)
        values[key] = int(raw.strip().split()[0]) * 1024
    return (
        values.get("MemTotal", 0),
        values.get("MemAvailable", 0),
        values.get("SwapTotal", 0),
        values.get("SwapFree", 0),
    )


def _kernel_version(release: str) -> tuple[int, int]:
    parts = release.split("-", 1)[0].split(".")
    try:
        return int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return 0, 0


def assess_host_capacity(
    *,
    mode: str,
    kernel_release: str,
    total_memory: int,
    available_memory: int,
    swap_total: int,
    swap_free: int,
    disk_available: int,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if _kernel_version(kernel_release) >= (6, 19):
        errors.append(
            f"Linux {kernel_release} is incompatible with the pinned mongo:8.0 image; "
            "boot a validated kernel before deployment"
        )
    if disk_available < 4 * 1024**3:
        errors.append(f"Docker storage has only {_gib(disk_available):.1f} GiB free; at least 4 GiB is required")
    if total_memory + swap_total < 6 * 1024**3:
        errors.append("App deployment requires at least 6 GiB of RAM plus swap")
    required_build_headroom = (4 * 1024**3) if mode == "private-enterprise" else (2500 * 1024**2)
    if available_memory + swap_free < required_build_headroom:
        errors.append(
            f"Only {_gib(available_memory):.1f} GiB RAM and {_gib(swap_free):.1f} GiB free swap are available; "
            f"at least {_gib(required_build_headroom):.1f} GiB combined build headroom is required; "
            "stop memory-heavy runtimes or add swap before building"
        )
    if swap_total == 0:
        if mode == "private-enterprise":
            errors.append(
                "Private Enterprise App deployment requires swap so GPUStack can remain online during the image build"
            )
        else:
            warnings.append("No swap is configured; an 8 GiB all-in-one VM has little protection from build spikes")
    if mode == "private-enterprise":
        warnings.append("Private Enterprise deploy keeps GPUStack online and updates App without rebuilding it")
    return errors, warnings


def check_host_capacity(mode: str, *, enforce: bool) -> None:
    total, available, swap_total, swap_free = _memory_capacity()
    docker_path = Path("/var/lib/docker")
    disk = shutil.disk_usage(docker_path if docker_path.exists() else ROOT)
    errors, warnings = assess_host_capacity(
        mode=mode,
        kernel_release=platform.release(),
        total_memory=total,
        available_memory=available,
        swap_total=swap_total,
        swap_free=swap_free,
        disk_available=disk.free,
    )
    for warning in warnings:
        print(f"Preflight warning: {warning}")
    if errors:
        message = "; ".join(errors)
        if enforce:
            raise ValueError(message)
        print(f"Preflight warning: {message}")


def infra_services(mode: str) -> list[str]:
    common = ["mongodb", "minio", "qdrant", "integration-controller", "docling"]
    if mode == "local-simple":
        return [*common, "ollama", "ollama-models"]
    if mode == "private-enterprise":
        return [*common, "gpustack"]
    return common


def build_command(
    action: str,
    settings: dict[str, str],
    mode: str,
    features: set[str],
    services: Sequence[str] = (),
) -> list[str]:
    prefix = compose_prefix(settings, mode, features)
    if action == "up":
        return [*prefix, "up", "-d", "--build", "--wait", "--remove-orphans"]
    if action == "infra-up":
        return [
            *prefix,
            "up",
            "-d",
            "--build",
            "--wait",
            "--remove-orphans",
            *infra_services(mode),
        ]
    if action == "ps":
        return [*prefix, "ps", "-a"]
    if action == "logs":
        return [*prefix, "logs", "--tail", "200", *services]
    if action == "recreate":
        targets = list(services) or ["app"]
        return [*prefix, "up", "-d", "--build", "--no-deps", "--force-recreate", *targets]
    if action == "down":
        return [*prefix, "down", "--remove-orphans"]
    if action in {"config", "preflight"}:
        return [*prefix, "config", "--quiet"]
    raise ValueError(f"unsupported action: {action}")


def print_command(command: Sequence[str]) -> None:
    print(shlex.join(command))


def run(command: Sequence[str], *, dry_run: bool) -> None:
    if dry_run:
        print_command(command)
        return
    subprocess.run(command, cwd=ROOT, check=True)


def _run_best_effort(command: Sequence[str], *, env: dict[str, str] | None = None) -> bool:
    print_command(command)
    result = subprocess.run(command, cwd=ROOT, env=env, check=False)
    return result.returncode == 0


def _current_app_image(settings: dict[str, str], prefix: Sequence[str]) -> str:
    container = subprocess.run(
        [*prefix, "ps", "-q", "app"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not container:
        return ""
    docker_command = shlex.split(settings.get("DOCKER_COMMAND", "docker"))
    return subprocess.run(
        [*docker_command, "inspect", "--format", "{{.Image}}", container],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _service_runtime_state(
    settings: dict[str, str], prefix: Sequence[str], service: str
) -> tuple[str, str, str] | None:
    container = subprocess.run(
        [*prefix, "ps", "-q", service],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not container:
        return None
    docker_command = shlex.split(settings.get("DOCKER_COMMAND", "docker"))
    result = subprocess.run(
        [
            *docker_command,
            "inspect",
            "--format",
            "{{.Id}}|{{.State.StartedAt}}|{{.RestartCount}}",
            container,
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    parts = result.stdout.strip().split("|", 2)
    return tuple(parts) if result.returncode == 0 and len(parts) == 3 else None


def deploy_app(
    settings: dict[str, str],
    mode: str,
    features: set[str],
    *,
    dry_run: bool,
) -> None:
    prefix = compose_prefix(settings, mode, features)
    targets = ["app", "line-bridge"]
    heavy_services = ["docling"]
    if mode == "local-simple":
        heavy_services.insert(0, "ollama")

    legacy_stop = [*base_compose_prefix(settings), "stop", "ollama", "ollama-models"]
    stop_heavy = [*prefix, "stop", *heavy_services]
    stop_app = [*prefix, "stop", *targets]
    build_app = [*prefix, "build", "app"]
    update_app = [
        *prefix,
        "up",
        "-d",
        "--no-build",
        "--no-deps",
        "--force-recreate",
        "--wait",
        *targets,
    ]
    start_heavy = [*prefix, "up", "-d", "--no-build", "--wait", *heavy_services]
    refresh_tls = [
        *prefix,
        "up",
        "-d",
        "--no-build",
        "--no-deps",
        "--force-recreate",
        "--wait",
        "tls-gateway",
    ]

    if dry_run:
        if mode != "local-simple":
            print_command(legacy_stop)
        for command in (stop_heavy, stop_app, build_app, update_app, start_heavy):
            print_command(command)
        if "tls" in features:
            print_command(refresh_tls)
        return

    previous_image = _current_app_image(settings, prefix)
    gpustack_before = (
        _service_runtime_state(settings, prefix, "gpustack")
        if mode == "private-enterprise"
        else None
    )
    app_update_started = False
    if mode != "local-simple":
        _run_best_effort(legacy_stop)
    run(stop_heavy, dry_run=False)
    try:
        check_host_capacity(mode, enforce=True)
        app_update_started = True
        run(stop_app, dry_run=False)
        run(build_app, dry_run=False)
        run(update_app, dry_run=False)
        run(start_heavy, dry_run=False)
        if "tls" in features:
            run(refresh_tls, dry_run=False)
    except (ValueError, subprocess.CalledProcessError):
        if app_update_started and previous_image:
            print(f"Deployment failed; restoring previous App image {previous_image[:19]}…", file=sys.stderr)
            rollback_env = os.environ.copy()
            rollback_env["NEXORA_APP_IMAGE"] = previous_image
            rollback = [
                *prefix,
                "up",
                "-d",
                "--no-build",
                "--no-deps",
                "--force-recreate",
                "--wait",
                *targets,
            ]
            if not _run_best_effort(rollback, env=rollback_env):
                print("Automatic App rollback failed; operator action is required.", file=sys.stderr)
        _run_best_effort(start_heavy)
        if "tls" in features:
            _run_best_effort(refresh_tls)
        raise
    if gpustack_before is not None:
        gpustack_after = _service_runtime_state(settings, prefix, "gpustack")
        if gpustack_after != gpustack_before:
            raise ValueError(
                "GPUStack restarted during an App-only deployment; verify workers and run inference readiness before continuing"
            )
    print("App deployment passed health checks. Heavy runtimes were restored without rebuilding them.")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="nexora", description=__doc__)
    result.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    result.add_argument("--mode", choices=sorted(MODES))
    result.add_argument("--dry-run", action="store_true")
    subparsers = result.add_subparsers(dest="command", required=True)
    subparsers.add_parser("up")
    infra = subparsers.add_parser("infra")
    infra.add_argument("action", choices=["up"])
    deploy = subparsers.add_parser("deploy")
    deploy.add_argument("target", choices=["app"])
    subparsers.add_parser("ps")
    logs = subparsers.add_parser("logs")
    logs.add_argument("services", nargs="*")
    recreate = subparsers.add_parser("recreate")
    recreate.add_argument("services", nargs="*")
    subparsers.add_parser("down")
    subparsers.add_parser("config")
    subparsers.add_parser("preflight")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        settings = parse_config(args.config)
        mode = args.mode or settings.get("MODE", "local-simple")
        if mode not in MODES:
            raise ValueError(f"unsupported mode: {mode}")
        features = split_features(settings.get("FEATURES", ""))
        if args.command == "deploy":
            deploy_app(settings, mode, features, dry_run=args.dry_run)
            return 0
        action = "infra-up" if args.command == "infra" else args.command
        services = getattr(args, "services", ())
        command = build_command(action, settings, mode, features, services)
        run(command, dry_run=args.dry_run)
        if args.command == "preflight" and not args.dry_run:
            check_host_capacity(mode, enforce=True)
            print(f"Preflight passed for mode={mode}; Compose configuration is valid.")
            if mode == "private-enterprise":
                print(
                    "Next: ./nexora infra up, configure GPUStack workers/models, "
                    "then ./nexora up"
                )
        return 0
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(f"nexora: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
