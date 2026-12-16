# Ansible Role: backup_pull

Scheduled jobs that pull backups from other systems onto this host. Each job:

- runs as its own system user, `backup-pull-<job>`, in a systemd sandbox;
- writes only into its target directory, `<base_dir>/<job>`;
- runs on a systemd timer;
- records each success. An hourly check reports a job without success for `max_age_hours`, and
  a backup filesystem fuller than `backup_pull_disk_alert_percent`. Failures and these problems
  go to a Teams channel, again once a day while they last, and once more when they are resolved.

The playbook `install-backup-pull.yml` maps the inventory variables to this role.
[docs/backup-pull.md](../../docs/backup-pull.md) shows how to set up a host.

## Rules for a job

The role runs any command, but a backup job should follow these rules:

- **Pull, never push.** The host reads from the source; the source has no credentials for the host.
- **Read-only credentials, one set per job.**
- **Nothing from the source changes or deletes what the host holds.** Copy, never mirror: a
  deletion or a change at the source must not reach the host. The host deletes by its own rule.
- **Encrypted before it leaves the source.** The key never comes to this host; restores run on
  another, trusted machine.
- **A restore test**, now and then.

## Variables

| Variable | Default | Description |
| --- | --- | --- |
| `backup_pull_jobs` | `[]` | The jobs (below) |
| `backup_pull_base_dir` | `/srv/backup` | Directory of the job targets. With AIDE, it must be in `aide_dir_exclusions` |
| `backup_pull_device` | `""` | Block device mounted on the base directory, best by a stable name (`/dev/disk/by-id/...`). The role makes a filesystem only on a device that has none |
| `backup_pull_device_fstype` | `ext4` | Filesystem of the device |
| `backup_pull_tools` | `{}` | Single-file executables of the jobs, by name: `url` (with `{arch}`: `amd64` or `arm64`) and `sha256` (one value, or one per architecture) |
| `backup_pull_alert_webhook` | `""` | Webhook of a Teams Workflows channel. Empty: problems are only in the journal |
| `backup_pull_alert_source` | `inventory_hostname` | Name of the host in the alerts |
| `backup_pull_disk_alert_percent` | `85` | Use of the backup filesystem that raises an alert |
| `backup_pull_run_checks` | `true` | Run the `check_command` of each job at the end |

The control machine downloads the scripts and tools and checks their sha256, then copies them to
the host. The host needs no access to the download sites.

## Keys of a job

| Key | Default | Description |
| --- | --- | --- |
| `name` | required | At most 20 characters: `a-z`, `0-9`, `-`. Names the user, the units and the target |
| `script_url`, `script_sha256` | | A script, downloaded and checked. Pin the URL to a commit |
| `script_src` | | A script on the control machine, for example from a checkout of a private repository |
| `command` | | A tool of `backup_pull_tools`, in place of a script. Needs `args` |
| `interpreter` | `/usr/bin/python3 -I -u` | Runs the script |
| `args` | `["{target}"]` | Arguments; `{target}` is the target directory |
| `environment` | `{}` | Environment variables of the job |
| `kubeconfig` | | `server`, `ca_cert` (PEM), `token`, optional `namespace`: a kubeconfig for the job, in `KUBECONFIG` |
| `files` | `[]` | More credential files, each a `name` and a `content`, in `/etc/backup-pull/<job>/` |
| `on_calendar` | `daily` | Schedule, as systemd `OnCalendar=` |
| `randomized_delay` | `10min` | Random delay of each run |
| `timeout` | `6h` | Longest run |
| `max_age_hours` | `48` | The hourly check reports the job after this time without a success |
| `instance_variable` | | A variable that a run by hand sets: `systemctl start backup-pull-<job>@<value>.service` |
| `check_command` | | Runs as the job, with its environment, at the end of the role: shows that the credentials and the network path work |

Exactly one of `script_url`, `script_src` and `command`. Keep secrets (tokens, keys, `files`
contents) in Ansible Vault.

## What the role installs

| Path | Owner, mode | Content |
| --- | --- | --- |
| `/usr/local/lib/backup-pull/bin/` | root, 0755 | The tools |
| `/usr/local/lib/backup-pull/<job>/` | root, 0755 | The script of the job: the job cannot change its own code |
| `/usr/local/lib/backup-pull/backup-pull-status` | root, 0755 | Records successes, sends alerts, runs the hourly check |
| `/etc/backup-pull/<job>/` | root:backup-pull-&lt;job&gt;, 0750 | The credentials (`kubeconfig`, `files`), 0640: the job reads them, cannot change them |
| `/etc/backup-pull/status.json` | root, 0600 | Webhook and limits |
| `/var/lib/backup-pull/<job>/` | the job, 0700 | Home and state of the job |
| `/var/lib/backup-pull/status/` | root, 0700 | Successes and sent alerts |
| `<base_dir>/<job>/` | the job, 0700 | The pulled files |

Units in `/etc/systemd/system`:

- `backup-pull-<job>.service` and `.timer`: the job and its schedule. On success, a command
  that runs as root records it; on failure, `backup-pull-failed@<unit>` reports it.
- `backup-pull-<job>@.service`: the same job with `instance_variable` set to the instance.
- `backup-pull-check.service` and `.timer`: the hourly check.
- `backup-pull-failed@.service`: the report of a failed run, with its last log lines.

The sandbox of a job: no capabilities, `NoNewPrivileges`, the whole filesystem read-only but its
target and state directory, no home directories, no devices, no other processes visible, only
IPv4, IPv6 and Unix sockets, the system calls of `@system-service`. Not
`MemoryDenyWriteExecute`: Python scripts may load native libraries through ctypes.
`systemd-analyze security backup-pull-<job>.service` rates the exposure.

## Operations

```bash
sudo systemctl start backup-pull-<job>.service         # a run now, waits for its end
journalctl -u backup-pull-<job>.service                # its log
sudo systemctl start backup-pull-<job>@<value>.service # a run with instance_variable=<value>
systemctl list-timers 'backup-pull-*'                  # next runs
sudo /usr/local/lib/backup-pull/backup-pull-status check   # the check now
sudo /usr/local/lib/backup-pull/backup-pull-status test    # a test message to the webhook
```

- **New credentials**: change them in the vault, run the playbook.
- **A removed job**: drop it from the list and run the playbook. Its timer stops; its units,
  credentials and status files go. Its user and its data stay; delete them by hand when they are
  no longer needed: `sudo userdel backup-pull-<job>`, `sudo rm -r <base_dir>/<job>`.
- **AIDE**: the base directory must be in `aide_dir_exclusions`, as its files change at every
  run; the role checks it. The role also adds programs and units after `setup-playbook.yml`
  built the AIDE database: review the next report and renew the baseline
  ([docs/security.md](../../docs/security.md), File Integrity Monitoring).
