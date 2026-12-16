# Backup Pull Hosts

A backup pull host pulls backups from other systems on a schedule and keeps them, for example
an off-site copy of the encrypted Elasticsearch snapshots of a Kubernetes cluster.
`install-backup-pull.yml` installs the jobs on a host set up with `setup-playbook.yml`. The role
[`backup_pull`](../roles/backup_pull/README.md) lists every variable, the files it installs
and the operations.

The variables live in the inventory, for example in
`inventories/<env>/group_vars/backup-pull/vars.yml`, and the secrets in an Ansible Vault file
next to it ([inventory.md](inventory.md)).

## Example: the off-site copy of an ECK cluster

The ECK chart of [mip-infra](https://github.com/Medical-Informatics-Platform/mip-infra) exports an
encrypted copy of its snapshots to an account with a token: `common/monitoring/eck/README.md`,
"Off-site copy", in mip-infra. The job runs `scripts/eck-pull-copy.py` of mip-infra. The
encryption key stays in the cluster and in a password manager, never on this host.

```yaml
# inventories/<env>/group_vars/backup-pull/vars.yml
BACKUP_PULL_ALERT_WEBHOOK: "{{ vault_backup_pull_webhook }}"
BACKUP_PULL_DEVICE: /dev/disk/by-id/<volume>   # optional: a volume for /srv/backup
BACKUP_PULL_TOOLS:
  kubectl:   # at most one minor version from the cluster
    url: https://dl.k8s.io/release/v1.37.0/bin/linux/{arch}/kubectl
    sha256:
      amd64: 6129359f4e1f3848a5572ccb0b26cf28b8ca08cef38c95a765b2f64a2c961a2f
      arm64: 922df28df248cc00a9e025f947704f1d1482de64ece54cfe57e61f19eaf1eef3
BACKUP_PULL_JOBS:
  - name: eck
    script_url: https://raw.githubusercontent.com/Medical-Informatics-Platform/mip-infra/<commit>/scripts/eck-pull-copy.py
    script_sha256: <sha256 of that file>
    on_calendar: "*-*-* 10:00:00 UTC"   # after the copy job of the cluster (04:30 UTC)
    max_age_hours: 48
    instance_variable: ACCEPT_LINEAGE
    environment:
      NAMESPACE: elastic-system
      RETENTION_DAYS: "400"             # the same as lifecycle.copy.keepDays of the chart
    kubeconfig:
      server: https://<api server>:6443
      ca_cert: "{{ vault_eck_puller_ca }}"
      token: "{{ vault_eck_puller_token }}"
    check_command: kubectl get statefulset eck-snapshot-export

# AIDE: the role default list, and the base directory of the jobs (inventory.md, AIDE Rules).
aide_dir_exclusions:
  - '/var/lib/docker(/|\z)'
  - '/var/lib/lxcfs(/|\z)'
  - '/var/lib/private/systemd(/|\z)'
  - '/var/log/audit(/|\z)'
  - '/var/log/journal(/|\z)'
  - '/srv/backup(/|\z)'
```

```yaml
# inventories/<env>/group_vars/backup-pull/vault.yml, encrypted with ansible-vault
vault_backup_pull_webhook: https://...
vault_eck_puller_token: ...
vault_eck_puller_ca: |
  -----BEGIN CERTIFICATE-----
  ...
  -----END CERTIFICATE-----
```

The sha256 of the script: `curl -fsSL <script_url> | sha256sum`. The token and the CA come from
step 1 of "Pull through Kubernetes" in the mip-infra README; check the admission policies there
before the token goes into the vault.

The host must reach the API server and the webhook: `UFW_OUTGOING_TRAFFIC` needs the port of the
API server (6443) and 443.

## Deployment steps

1. Add the host to a group of the inventory, for example `[backup-pull]`, with the variables
   and the vault above.
2. Exclude the base directory from AIDE, then apply it:

   ```bash
   ansible-playbook -i inventories/<env>/inventory -l <host> setup-playbook.yml --tags hardening-aide
   ```

3. Install the jobs. The run ends with the `check_command` of each job, as the job:

   ```bash
   ansible-playbook -i inventories/<env>/inventory -l <host> install-backup-pull.yml --ask-vault-pass
   ```

4. Run each job once by hand, and test the alerts:

   ```bash
   sudo systemctl start backup-pull-eck.service
   journalctl -u backup-pull-eck.service
   sudo /usr/local/lib/backup-pull/backup-pull-status test
   ```

5. Review the next AIDE report and renew the baseline ([security.md](security.md), File
   Integrity Monitoring): the playbook added programs and units.

After a reinstall of the cluster, its current lineage has a new name, and the pulls fail until a
person accepts it (mip-infra README, "Pull through Kubernetes"):

```bash
sudo systemctl start backup-pull-eck@<lineage>.service
```

## Troubleshooting

- **A failed run**: `journalctl -u backup-pull-<job>.service`. The Teams message holds its last
  log lines; `journalctl -u 'backup-pull-failed@*'` shows the reports.
- **The `check_command` fails**: the network path (`UFW_OUTGOING_TRAFFIC`, the firewall of the
  source), the token, the CA.
- **No alert arrives**: `sudo /usr/local/lib/backup-pull/backup-pull-status test`. A message
  that cannot be sent is sent at the next run.
- **The sandbox blocks a tool**: `systemd-analyze security backup-pull-<job>.service` lists the
  directives; the journal shows the refused system call or path.
