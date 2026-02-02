# sys-config-backup

Centralized system configuration and dotfile backups with versioned snapshots.

## Features

- Back up dotfiles from the home directory with a single command
- Collect system configuration files (`/etc/hostname`, `/etc/hosts`, `/etc/fstab`, etc.)
- Capture installed package lists from all detected package managers (dpkg, rpm, pacman, snap, flatpak, pip3)
- Export user crontab and systemd user service listings
- Versioned snapshot directories with full metadata (hostname, OS, timestamp)
- SHA-256 hashing for change detection across snapshots
- Snapshot diffing to see what changed between backups
- Restore dotfiles from any previous snapshot
- Automatic cleanup of old snapshots with configurable retention
- Optional gzip-compressed tar archive per snapshot
- Dry-run mode for safe preview of every operation

## Requirements

- Python 3.6+
- No third-party dependencies (uses only the standard library)

## Quick Start

```bash
# Clone or copy the script
git clone <repository-url>
cd sys-config-backup

# Make it executable
chmod +x sys_config_backup.py

# Create your first snapshot
./sys_config_backup.py create

# Create a snapshot and compress it
./sys_config_backup.py create --compress

# List all snapshots
./sys_config_backup.py list

# Compare two snapshots
./sys_config_backup.py diff snapshot_20260101_000000 snapshot_20260414_120000

# Restore dotfiles from a snapshot
./sys_config_backup.py restore snapshot_20260414_120000

# Clean up old snapshots, keeping the 3 most recent
./sys_config_backup.py cleanup --keep 3

# Preview what would happen without making changes
./sys_config_backup.py create --dry-run
```

## Usage

```
usage: sys_config_backup.py [-h] [--version] {create,list,diff,restore,cleanup} ...

sys-config-backup: Centralized system configuration and dotfile backups

positional arguments:
  {create,list,diff,restore,cleanup}
                        Available commands
    create              Create a new snapshot
    list                List all snapshots
    diff                Compare two snapshots
    restore             Restore from a snapshot
    cleanup             Remove old snapshots

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit

Examples:
  sys_config_backup.py create                        Create a new snapshot
  sys_config_backup.py create --compress             Create and compress snapshot
  sys_config_backup.py create --dotfiles .bashrc     Backup specific dotfiles
  sys_config_backup.py list                          List all snapshots
  sys_config_backup.py diff snapshot1 snapshot2      Compare two snapshots
  sys_config_backup.py restore snapshot_name         Restore dotfiles from snapshot
  sys_config_backup.py cleanup --keep 3              Keep only 3 most recent snapshots
  sys_config_backup.py create --dry-run              Preview what would be backed up
```

### Create a snapshot

```bash
./sys_config_backup.py create
./sys_config_backup.py create --compress
./sys_config_backup.py create --dotfiles .bashrc .vimrc .gitconfig
./sys_config_backup.py create --name my_custom_snapshot
./sys_config_backup.py create --backup-root /mnt/backups
```

### List snapshots

```bash
./sys_config_backup.py list
```

Output:

```
Name                           Timestamp                 Hostname
--------------------------------------------------------------------------------
snapshot_20260414_120000       2026-04-14T12:00:00       myhost
snapshot_20260413_080000       2026-04-13T08:00:00       myhost
```

### Compare snapshots

```bash
./sys_config_backup.py diff snapshot_20260413_080000 snapshot_20260414_120000
```

Shows added, removed, and modified dotfiles between the two snapshots based on SHA-256 hashes.

### Restore from a snapshot

```bash
# Preview what would be restored
./sys_config_backup.py restore snapshot_20260414_120000 --dry-run

# Actually restore
./sys_config_backup.py restore snapshot_20260414_120000
```

### Clean up old snapshots

```bash
# Keep only the 5 most recent snapshots (dry run)
./sys_config_backup.py cleanup --keep 5 --dry-run

# Actually remove old snapshots
./sys_config_backup.py cleanup --keep 3
```

## Snapshot Structure

Each snapshot is a directory under `~/.sys-config-backups/` with the following layout:

```
snapshot_20260414_120000/
├── metadata.json          # System info (hostname, OS, timestamp, etc.)
├── backup_results.json    # Detailed results of the backup operation
├── dotfiles/              # Backed up dotfiles preserving directory structure
│   ├── .bashrc
│   ├── .vimrc
│   ├── .gitconfig
│   └── .config/
│       └── starship.toml
├── system/                # System configuration files
│   ├── hostname
│   ├── hosts
│   └── fstab
├── packages/              # Installed package lists
│   ├── installed.txt      # Human-readable
│   └── installed.json     # Machine-readable
├── crontab/
│   └── user.crontab
└── systemd/
    └── user_services.txt
```

When `--compress` is used, a `snapshot_YYYYMMDD_HHMMSS.tar.gz` archive is also created alongside the snapshot directory.

## Configuration

All dotfiles backed up by default:

```
.bashrc, .bash_profile, .zshrc, .vimrc, .gitconfig, .gitignore_global,
.inputrc, .tmux.conf, .ssh/config, .config/nvim/init.vim,
.config/nvim/init.lua, .profile, .Xresources, .xinitrc,
.config/kitty/kitty.conf, .config/starship.toml, .env
```

System configuration files collected:

```
/etc/hostname, /etc/hosts, /etc/fstab, /etc/resolv.conf,
/etc/nsswitch.conf, /etc/locale.conf, /etc/vconsole.conf,
/etc/mkinitcpio.conf, /etc/environment, /etc/passwd,
/etc/group, /etc/shells, /etc/login.defs, /etc/adduser.conf,
/etc/deluser.conf, /etc/ssh/ssh_config, /etc/ssh/sshd_config,
/etc/sudoers, /etc/sudoers.d, /etc/apt/sources.list,
/etc/apt/sources.list.d, /etc/apt/apt.conf, /etc/apt/preferences,
/etc/yum.repos.d, /etc/dnf/dnf.conf, /etc/pacman.conf,
/etc/pacman.d/mirrorlist, /etc/default/grub, /etc/modprobe.d,
/etc/security/limits.conf, /etc/sysctl.conf, /etc/sysctl.d,
/etc/udev/rules.d, /etc/systemd/system, /etc/crontab,
/etc/ld.so.conf, /etc/ld.so.conf.d, /etc/profile,
/etc/bash.bashrc, /etc/zsh/zshrc, /etc/docker/daemon.json,
/etc/NetworkManager/NetworkManager.conf,
/etc/NetworkManager/system-connections
```

Override the backup root with `--backup-root` on any command, or set a custom list of dotfiles with `--dotfiles`.

## License

MIT
