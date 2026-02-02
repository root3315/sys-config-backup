#!/usr/bin/env python3
"""
sys-config-backup: Centralized system configuration and dotfile backups
with versioned snapshots.

Supports backing up dotfiles, system configs, package lists, and crontabs.
Creates versioned snapshot directories with metadata and optional compression.
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_BACKUP_ROOT = Path.home() / ".sys-config-backups"
SNAPSHOT_FORMAT = "%Y%m%d_%H%M%S"

# Default dotfiles to back up
DEFAULT_DOTFILES = [
    ".bashrc",
    ".bash_profile",
    ".zshrc",
    ".vimrc",
    ".gitconfig",
    ".gitignore_global",
    ".inputrc",
    ".tmux.conf",
    ".ssh/config",
    ".config/nvim/init.vim",
    ".config/nvim/init.lua",
    ".profile",
    ".Xresources",
    ".xinitrc",
    ".config/kitty/kitty.conf",
    ".config/starship.toml",
    ".env",
]

# System configuration sources
SYSTEM_CONFIG_SOURCES = [
    ("/etc/hostname", "system/hostname"),
    ("/etc/hosts", "system/hosts"),
    ("/etc/fstab", "system/fstab"),
    ("/etc/resolv.conf", "system/resolv.conf"),
    ("/etc/nsswitch.conf", "system/nsswitch.conf"),
    ("/etc/locale.conf", "system/locale.conf"),
    ("/etc/vconsole.conf", "system/vconsole.conf"),
    ("/etc/mkinitcpio.conf", "system/mkinitcpio.conf"),
    ("/etc/environment", "system/environment"),
    ("/etc/passwd", "system/passwd"),
    ("/etc/group", "system/group"),
    ("/etc/shells", "system/shells"),
    ("/etc/login.defs", "system/login.defs"),
    ("/etc/adduser.conf", "system/adduser.conf"),
    ("/etc/deluser.conf", "system/deluser.conf"),
    ("/etc/ssh/ssh_config", "system/ssh_config"),
    ("/etc/ssh/sshd_config", "system/sshd_config"),
    ("/etc/sudoers", "system/sudoers"),
    ("/etc/sudoers.d", "system/sudoers.d"),
    ("/etc/apt/sources.list", "system/apt/sources.list"),
    ("/etc/apt/sources.list.d", "system/apt/sources.list.d"),
    ("/etc/apt/apt.conf", "system/apt/apt.conf"),
    ("/etc/apt/preferences", "system/apt/preferences"),
    ("/etc/yum.repos.d", "system/yum.repos.d"),
    ("/etc/dnf/dnf.conf", "system/dnf/dnf.conf"),
    ("/etc/pacman.conf", "system/pacman.conf"),
    ("/etc/pacman.d/mirrorlist", "system/pacman.d/mirrorlist"),
    ("/etc/default/grub", "system/default/grub"),
    ("/etc/modprobe.d", "system/modprobe.d"),
    ("/etc/security/limits.conf", "system/security/limits.conf"),
    ("/etc/sysctl.conf", "system/sysctl.conf"),
    ("/etc/sysctl.d", "system/sysctl.d"),
    ("/etc/udev/rules.d", "system/udev/rules.d"),
    ("/etc/systemd/system", "system/systemd/system"),
    ("/etc/crontab", "system/crontab"),
    ("/etc/ld.so.conf", "system/ld.so.conf"),
    ("/etc/ld.so.conf.d", "system/ld.so.conf.d"),
    ("/etc/profile", "system/profile"),
    ("/etc/bash.bashrc", "system/bash.bashrc"),
    ("/etc/zsh/zshrc", "system/zsh/zshrc"),
    ("/etc/docker/daemon.json", "system/docker/daemon.json"),
    ("/etc/NetworkManager/NetworkManager.conf", "system/NetworkManager/NetworkManager.conf"),
    ("/etc/NetworkManager/system-connections", "system/NetworkManager/system-connections"),
]


def get_system_info():
    """Collect current system information for metadata."""
    info = {
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "python_version": platform.python_version(),
        "timestamp": datetime.datetime.now().isoformat(),
        "user": os.environ.get("USER", os.environ.get("LOGNAME", "unknown")),
    }

    try:
        info["kernel"] = platform.release()
    except Exception:
        info["kernel"] = "unknown"

    return info


def compute_file_hash(filepath, algorithm="sha256"):
    """Compute hash of a file for change detection."""
    h = hashlib.new(algorithm)
    try:
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()
    except (OSError, IOError):
        return None


def get_installed_packages():
    """Detect and collect installed packages based on available package managers."""
    packages = {}

    package_managers = [
        ("dpkg", ["dpkg-query", "-W", "-f=${Package}=${Version}\n"]),
        ("rpm", ["rpm", "-qa", "--qf", "%{NAME}=%{VERSION}-%{RELEASE}\n"]),
        ("pacman", ["pacman", "-Q"]),
        ("snap", ["snap", "list"]),
        ("flatpak", ["flatpak", "list", "--app"]),
        ("pip3", ["pip3", "list", "--format=freeze"]),
    ]

    for name, cmd in package_managers:
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                packages[name] = result.stdout.strip().splitlines()
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            continue

    return packages


def get_crontab():
    """Export current user's crontab if available."""
    try:
        result = subprocess.run(
            ["crontab", "-l"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout
    except (FileNotFoundError, OSError):
        pass
    return None


def get_systemd_user_services():
    """List enabled systemd user services."""
    try:
        result = subprocess.run(
            ["systemctl", "--user", "list-unit-files", "--state=enabled"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode == 0:
            return result.stdout
    except (FileNotFoundError, OSError):
        pass
    return None


def collect_dotfiles(snapshot_dir, dotfiles, dry_run=False):
    """Copy dotfiles into the snapshot directory."""
    collected = {}
    home = Path.home()

    for dotfile in dotfiles:
        src = home / dotfile
        if src.exists() and src.is_file():
            dest = snapshot_dir / "dotfiles" / dotfile
            if dry_run:
                print(f"  [DRY RUN] Would backup: {dotfile}")
                collected[dotfile] = "skipped"
                continue

            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(str(src), str(dest))
                file_hash = compute_file_hash(src)
                collected[dotfile] = {
                    "status": "backed_up",
                    "size": src.stat().st_size,
                    "sha256": file_hash,
                }
            except (OSError, IOError) as e:
                print(f"  Warning: Failed to backup {dotfile}: {e}", file=sys.stderr)
                collected[dotfile] = {"status": "error", "message": str(e)}
        elif src.exists():
            if dry_run:
                print(f"  [DRY RUN] Would backup (dir): {dotfile}")
                collected[dotfile] = "skipped"
            else:
                dest = snapshot_dir / "dotfiles" / dotfile
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    if dest.exists():
                        shutil.rmtree(str(dest))
                    shutil.copytree(str(src), str(dest))
                    collected[dotfile] = {"status": "backed_up_dir"}
                except (OSError, IOError) as e:
                    print(f"  Warning: Failed to backup dir {dotfile}: {e}", file=sys.stderr)
                    collected[dotfile] = {"status": "error", "message": str(e)}

    return collected


def collect_system_configs(snapshot_dir, dry_run=False):
    """Collect system configuration files."""
    collected = {}

    for src_path, rel_path in SYSTEM_CONFIG_SOURCES:
        src = Path(src_path)
        if src.exists() and src.is_file():
            dest = snapshot_dir / rel_path
            if dry_run:
                print(f"  [DRY RUN] Would backup: {src_path}")
                collected[rel_path] = "skipped"
                continue

            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(str(src), str(dest))
                file_hash = compute_file_hash(src)
                collected[rel_path] = {
                    "status": "backed_up",
                    "size": src.stat().st_size,
                    "sha256": file_hash,
                }
            except (OSError, IOError, PermissionError) as e:
                print(f"  Warning: Failed to backup {src_path}: {e}", file=sys.stderr)
                collected[rel_path] = {"status": "error", "message": str(e)}

    return collected


def collect_package_lists(snapshot_dir, dry_run=False):
    """Save installed package lists to snapshot."""
    pkg_file = snapshot_dir / "packages" / "installed.txt"
    pkg_json = snapshot_dir / "packages" / "installed.json"

    if dry_run:
        print("  [DRY RUN] Would backup package lists")
        return {"status": "skipped"}

    packages = get_installed_packages()
    if not packages:
        return {"status": "no_packages_found"}

    pkg_file.parent.mkdir(parents=True, exist_ok=True)

    # Write human-readable list
    with open(str(pkg_file), "w") as f:
        for manager, pkgs in sorted(packages.items()):
            f.write(f"# {manager}\n")
            for pkg in pkgs:
                f.write(f"{pkg}\n")
            f.write("\n")

    # Write JSON for programmatic access
    with open(str(pkg_json), "w") as f:
        json.dump(packages, f, indent=2, sort_keys=True)

    return {"status": "backed_up", "managers": list(packages.keys())}


def collect_crontab(snapshot_dir, dry_run=False):
    """Backup crontab configuration."""
    cron_file = snapshot_dir / "crontab" / "user.crontab"

    if dry_run:
        print("  [DRY RUN] Would backup crontab")
        return {"status": "skipped"}

    crontab = get_crontab()
    if crontab:
        cron_file.parent.mkdir(parents=True, exist_ok=True)
        with open(str(cron_file), "w") as f:
            f.write(f"# Crontab backup from {datetime.datetime.now().isoformat()}\n")
            f.write(crontab)
        return {"status": "backed_up"}

    return {"status": "no_crontab"}


def collect_systemd_services(snapshot_dir, dry_run=False):
    """Backup systemd user service configurations."""
    svc_file = snapshot_dir / "systemd" / "user_services.txt"

    if dry_run:
        print("  [DRY RUN] Would backup systemd user services")
        return {"status": "skipped"}

    services = get_systemd_user_services()
    if services:
        svc_file.parent.mkdir(parents=True, exist_ok=True)
        with open(str(svc_file), "w") as f:
            f.write(f"# Systemd user services backup from {datetime.datetime.now().isoformat()}\n")
            f.write(services)
        return {"status": "backed_up"}

    return {"status": "no_services"}


def create_snapshot(
    backup_root=None,
    dotfiles=None,
    compress=False,
    dry_run=False,
    custom_name=None,
):
    """Create a full versioned snapshot of system configuration."""
    if backup_root is None:
        backup_root = DEFAULT_BACKUP_ROOT

    if dotfiles is None:
        dotfiles = DEFAULT_DOTFILES

    timestamp = datetime.datetime.now().strftime(SNAPSHOT_FORMAT)
    snapshot_name = custom_name or f"snapshot_{timestamp}"
    snapshot_dir = backup_root / snapshot_name

    if not dry_run:
        backup_root.mkdir(parents=True, exist_ok=True)
        snapshot_dir.mkdir(parents=True, exist_ok=True)

    print(f"Creating snapshot: {snapshot_name}")
    print(f"Location: {snapshot_dir}")
    print()

    system_info = get_system_info()
    if not dry_run:
        with open(str(snapshot_dir / "metadata.json"), "w") as f:
            json.dump(system_info, f, indent=2, sort_keys=True)

    results = {
        "snapshot": snapshot_name,
        "timestamp": system_info["timestamp"],
        "system": system_info,
        "sections": {},
    }

    print("Collecting dotfiles...")
    results["sections"]["dotfiles"] = collect_dotfiles(snapshot_dir, dotfiles, dry_run)

    print("Collecting system configurations...")
    results["sections"]["system_configs"] = collect_system_configs(snapshot_dir, dry_run)

    print("Collecting package lists...")
    results["sections"]["packages"] = collect_package_lists(snapshot_dir, dry_run)

    print("Collecting crontab...")
    results["sections"]["crontab"] = collect_crontab(snapshot_dir, dry_run)

    print("Collecting systemd user services...")
    results["sections"]["systemd"] = collect_systemd_services(snapshot_dir, dry_run)

    if not dry_run:
        with open(str(snapshot_dir / "backup_results.json"), "w") as f:
            json.dump(results, f, indent=2, sort_keys=True, default=str)

        # Create compressed archive if requested
        if compress:
            archive_path = backup_root / f"{snapshot_name}.tar.gz"
            print(f"\nCreating compressed archive: {archive_path}")
            with tarfile.open(str(archive_path), "w:gz") as tar:
                tar.add(str(snapshot_dir), arcname=snapshot_name)
            archive_size = archive_path.stat().st_size
            print(f"Archive size: {archive_size / 1024:.1f} KB")
            results["archive"] = str(archive_path)
            results["archive_size_bytes"] = archive_size

    print()
    return results


def list_snapshots(backup_root=None):
    """List all available snapshots."""
    if backup_root is None:
        backup_root = DEFAULT_BACKUP_ROOT

    if not backup_root.exists():
        print("No backup root directory found.")
        return []

    snapshots = []
    for entry in sorted(backup_root.iterdir()):
        if entry.is_dir() and entry.name.startswith("snapshot_"):
            metadata_path = entry / "metadata.json"
            info = {"name": entry.name, "path": str(entry)}
            if metadata_path.exists():
                try:
                    with open(str(metadata_path)) as f:
                        meta = json.load(f)
                    info["timestamp"] = meta.get("timestamp", "unknown")
                    info["hostname"] = meta.get("hostname", "unknown")
                except (json.JSONDecodeError, OSError):
                    info["timestamp"] = "parse_error"
            snapshots.append(info)

    return snapshots


def diff_snapshots(snapshot_a, snapshot_b, backup_root=None):
    """Compare two snapshots and show differences."""
    if backup_root is None:
        backup_root = DEFAULT_BACKUP_ROOT

    path_a = backup_root / snapshot_a
    path_b = backup_root / snapshot_b

    if not path_a.exists() or not path_b.exists():
        print("Error: One or both snapshots not found.")
        return None

    results_a = load_backup_results(path_a)
    results_b = load_backup_results(path_b)

    if not results_a or not results_b:
        print("Error: Could not load backup results.")
        return None

    differences = {
        "snapshot_a": snapshot_a,
        "snapshot_b": snapshot_b,
        "added": [],
        "removed": [],
        "modified": [],
    }

    dotfiles_a = set(results_a.get("sections", {}).get("dotfiles", {}).keys())
    dotfiles_b = set(results_b.get("sections", {}).get("dotfiles", {}).keys())

    differences["added"] = list(dotfiles_b - dotfiles_a)
    differences["removed"] = list(dotfiles_a - dotfiles_b)

    for dotfile in dotfiles_a & dotfiles_b:
        info_a = results_a["sections"]["dotfiles"].get(dotfile, {})
        info_b = results_b["sections"]["dotfiles"].get(dotfile, {})
        if isinstance(info_a, dict) and isinstance(info_b, dict):
            if info_a.get("sha256") != info_b.get("sha256"):
                differences["modified"].append(dotfile)

    return differences


def load_backup_results(snapshot_dir):
    """Load backup_results.json from a snapshot directory."""
    results_path = snapshot_dir / "backup_results.json"
    if results_path.exists():
        try:
            with open(str(results_path)) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None
    return None


def restore_snapshot(snapshot_name, backup_root=None, dry_run=False):
    """Restore dotfiles from a snapshot to the home directory."""
    if backup_root is None:
        backup_root = DEFAULT_BACKUP_ROOT

    snapshot_dir = backup_root / snapshot_name
    dotfiles_dir = snapshot_dir / "dotfiles"

    if not snapshot_dir.exists():
        print(f"Error: Snapshot '{snapshot_name}' not found at {backup_root}")
        return False

    if not dotfiles_dir.exists():
        print("Error: No dotfiles found in this snapshot.")
        return False

    home = Path.home()
    restored = []
    skipped = []

    for dotfile in sorted(dotfiles_dir.rglob("*")):
        if not dotfile.is_file():
            continue

        rel_path = dotfile.relative_to(dotfiles_dir)
        dest = home / rel_path

        if dry_run:
            print(f"  [DRY RUN] Would restore: {rel_path} -> {dest}")
            restored.append(str(rel_path))
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(str(dotfile), str(dest))
            print(f"  Restored: {rel_path}")
            restored.append(str(rel_path))
        except (OSError, IOError) as e:
            print(f"  Failed: {rel_path}: {e}", file=sys.stderr)
            skipped.append(str(rel_path))

    print(f"\nRestored {len(restored)} files, skipped {len(skipped)}.")
    return True


def cleanup_old_snapshots(keep_count=5, backup_root=None, dry_run=False):
    """Remove old snapshots, keeping only the most recent ones."""
    if backup_root is None:
        backup_root = DEFAULT_BACKUP_ROOT

    snapshots = list_snapshots(backup_root)
    if len(snapshots) <= keep_count:
        print(f"Found {len(snapshots)} snapshots, keeping {keep_count}. Nothing to clean.")
        return []

    snapshots_to_remove = snapshots[: len(snapshots) - keep_count]
    removed = []

    for snap in snapshots_to_remove:
        snap_path = backup_root / snap["name"]
        if dry_run:
            print(f"  [DRY RUN] Would remove: {snap['name']}")
            removed.append(snap["name"])
            continue

        try:
            shutil.rmtree(str(snap_path))
            archive = backup_root / f"{snap['name']}.tar.gz"
            if archive.exists():
                archive.unlink()
            print(f"  Removed: {snap['name']}")
            removed.append(snap["name"])
        except OSError as e:
            print(f"  Failed to remove {snap['name']}: {e}", file=sys.stderr)

    print(f"\nCleaned up {len(removed)} old snapshot(s).")
    return removed


def main():
    parser = argparse.ArgumentParser(
        description="sys-config-backup: Centralized system configuration and dotfile backups",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s create                        Create a new snapshot
  %(prog)s create --compress             Create and compress snapshot
  %(prog)s create --dotfiles .bashrc     Backup specific dotfiles
  %(prog)s list                          List all snapshots
  %(prog)s diff snapshot1 snapshot2      Compare two snapshots
  %(prog)s restore snapshot_name         Restore dotfiles from snapshot
  %(prog)s cleanup --keep 3              Keep only 3 most recent snapshots
  %(prog)s create --dry-run              Preview what would be backed up
        """,
    )

    parser.add_argument(
        "--version", action="version", version=f"sys-config-backup {VERSION}"
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    create_parser = subparsers.add_parser("create", help="Create a new snapshot")
    create_parser.add_argument(
        "--compress", "-c", action="store_true", help="Create compressed archive"
    )
    create_parser.add_argument(
        "--dotfiles", "-d", nargs="+", help="Specific dotfiles to backup"
    )
    create_parser.add_argument(
        "--backup-root", "-r", type=Path, default=DEFAULT_BACKUP_ROOT,
        help="Backup root directory",
    )
    create_parser.add_argument(
        "--name", "-n", type=str, default=None, help="Custom snapshot name"
    )
    create_parser.add_argument(
        "--dry-run", action="store_true", help="Preview actions without making changes"
    )

    list_parser = subparsers.add_parser("list", help="List all snapshots")
    list_parser.add_argument(
        "--backup-root", "-r", type=Path, default=DEFAULT_BACKUP_ROOT,
        help="Backup root directory",
    )

    diff_parser = subparsers.add_parser("diff", help="Compare two snapshots")
    diff_parser.add_argument("snapshot_a", help="First snapshot name")
    diff_parser.add_argument("snapshot_b", help="Second snapshot name")
    diff_parser.add_argument(
        "--backup-root", "-r", type=Path, default=DEFAULT_BACKUP_ROOT,
        help="Backup root directory",
    )

    restore_parser = subparsers.add_parser("restore", help="Restore from a snapshot")
    restore_parser.add_argument("snapshot", help="Snapshot name to restore")
    restore_parser.add_argument(
        "--backup-root", "-r", type=Path, default=DEFAULT_BACKUP_ROOT,
        help="Backup root directory",
    )
    restore_parser.add_argument(
        "--dry-run", action="store_true", help="Preview without restoring"
    )

    cleanup_parser = subparsers.add_parser("cleanup", help="Remove old snapshots")
    cleanup_parser.add_argument(
        "--keep", "-k", type=int, default=5, help="Number of snapshots to keep"
    )
    cleanup_parser.add_argument(
        "--backup-root", "-r", type=Path, default=DEFAULT_BACKUP_ROOT,
        help="Backup root directory",
    )
    cleanup_parser.add_argument(
        "--dry-run", action="store_true", help="Preview without removing"
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "create":
        dotfiles = args.dotfiles if args.dotfiles else DEFAULT_DOTFILES
        results = create_snapshot(
            backup_root=args.backup_root,
            dotfiles=dotfiles,
            compress=args.compress,
            dry_run=args.dry_run,
            custom_name=args.name,
        )
        if not args.dry_run:
            print("Snapshot created successfully.")

    elif args.command == "list":
        snapshots = list_snapshots(args.backup_root)
        if not snapshots:
            print("No snapshots found.")
        else:
            print(f"{'Name':<30} {'Timestamp':<25} {'Hostname'}")
            print("-" * 80)
            for snap in snapshots:
                print(
                    f"{snap['name']:<30} {snap.get('timestamp', 'N/A'):<25} "
                    f"{snap.get('hostname', 'N/A')}"
                )

    elif args.command == "diff":
        differences = diff_snapshots(
            args.snapshot_a, args.snapshot_b, args.backup_root
        )
        if differences:
            print(f"Comparing: {differences['snapshot_a']} vs {differences['snapshot_b']}")
            print(f"  Added:    {len(differences['added'])} file(s)")
            print(f"  Removed:  {len(differences['removed'])} file(s)")
            print(f"  Modified: {len(differences['modified'])} file(s)")
            if differences["added"]:
                print("\nAdded files:")
                for f in differences["added"]:
                    print(f"  + {f}")
            if differences["removed"]:
                print("\nRemoved files:")
                for f in differences["removed"]:
                    print(f"  - {f}")
            if differences["modified"]:
                print("\nModified files:")
                for f in differences["modified"]:
                    print(f"  ~ {f}")

    elif args.command == "restore":
        print(f"Restoring from snapshot: {args.snapshot}")
        restore_snapshot(args.snapshot, args.backup_root, args.dry_run)

    elif args.command == "cleanup":
        print(f"Cleaning up old snapshots (keeping {args.keep})...")
        cleanup_old_snapshots(args.keep, args.backup_root, args.dry_run)


if __name__ == "__main__":
    main()
