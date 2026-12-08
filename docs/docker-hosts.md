# Docker Host Configuration

Configuration guidance for hosts that will run rootless Docker. These hosts
require specific hardening adjustments to be compatible with Docker's
requirements.

Host-specific variables live under each inventory in
`inventories/<env>/host_vars/<hostname>/vars.yml`. Group variables live under
`inventories/<env>/group_vars/<group>/vars.yml`. See
[inventory.md](inventory.md) for the overall layout and variable precedence
rules.

## Example Configuration

Create or update your host vars file (e.g.
`inventories/production/host_vars/your-docker-host/vars.yml`):

```yaml
---
# Host-specific configuration for Docker hosts
# Example configuration for a rootless Docker host

# === USER MANAGEMENT ===
MANAGE_USERS: true
SSH_USERLIST:
  - username: admin
    admin: true
    public_key: ssh-ed25519 AAAA... your-key-here
    initialpassword: <generate-secure-password>
  - username: developer
    admin: false
    public_key: ssh-ed25519 AAAA... dev-key-here
    non_admin_allowed_commands: "/usr/bin/docker, /usr/bin/docker-compose"
    initialpassword: <generate-secure-password>

# === SESSION MANAGEMENT ===
LOGIND_HARDENING:
  killuserprocesses: true
  killexcludeusers: ["root", "dockeruser"]  # Don't kill Docker user processes
  idleaction: "lock"
  idleactionsec: "60min"
  removeipc: true

# === SSH CONFIGURATION ===
MANAGE_SSH: true
SSHD_ADMIN_NET:
  - "0.0.0.0/0"  # Adjust to your management network
SSHD_MAX_AUTH_TRIES: 10
SSHD_LOGIN_GRACE_TIME: 60
SSHD_TIMEOUT_SECS: 3600

# === FIREWALL CONFIGURATION ===
MANAGE_UFW: true
UFW_OUTGOING_TRAFFIC:
  - { "port": 22, "proto": "tcp" }    # SSH
  - 53                                # DNS
  - { "port": 80, "proto": "tcp" }    # HTTP - if needed
  - { "port": 443, "proto": "tcp" }   # HTTPS - if needed
  - { "port": 123, "proto": "udp" }   # NTP
  # Add container registry ports if needed
  - { "port": 5000, "proto": "tcp" }  # Docker registry port example

# === SYSTEM UPDATES ===
AUTO_UPDATES_OPTIONS:
  enabled: true # false skips the automatic_updates role
  only_security: true
  reboot: true
  reboot_from_time: "02:00"
  reboot_time_margin_mins: 20
  custom_origins: [] # list of origins to add, if you need any

# === SECURITY HARDENING ===
DISABLE_WIRELESS: true
DISABLE_ROOT_ACCOUNT: true

# === DOCKER CONFIGURATION ====================================
DOCKER_USER: "dockeruser"
DOCKER_COMPOSE: true
DOCKER_ALLOW_PRIVILEGED_PORTS: false
DOCKER_ROOTFUL_ENABLED: false
DOCKER_ROOTFUL: false
DOCKER_ROOTFUL_OPTS: false
DOCKER_UNATTENDED_UPGRADES: true
DOCKER_USER_BASHRC: true

# === PACKAGE MANAGEMENT ===
MANDATORY_PACKAGES:
  - nano # this is your choice
  - ufw
  - git # this is your choice
  - curl # this is your choice
  - jq  # Useful for Docker API queries

# === AUDIT AND LOGGING ===
AUDITD_ACTION_MAIL_ACCT: your-email@example.com
```

## Deployment Steps

### 1. Create Host Vars File

```bash
mkdir -p inventories/production/host_vars/your-docker-host
# Copy the example above into vars.yml and adjust for your host
$EDITOR inventories/production/host_vars/your-docker-host/vars.yml
```

### 2. Add to Inventory

```ini
# inventories/production/inventory
[docker-hosts]
your-docker-host ansible_host=192.168.1.100
```

### 3. Run Hardening Playbook

```bash
ansible-playbook -i inventories/production/inventory setup-playbook.yml \
  --limit your-docker-host
```

### 4. Run Docker Installation
Before that you will need to change your bash `$ANSIBLE_USER` to your actual user (instead of the bootstrap one), if needed.
```bash
ansible-playbook -i inventories/production/inventory install-docker-rootless.yml \
  --limit your-docker-host
```

### 5. Verify Installation

```bash
# SSH to the host
ssh admin@your-docker-host

# Switch to Docker user
sudo -u dockeruser -i

# Test Docker
docker run hello-world
docker run -d --name nginx -p 8080:80 nginx
curl http://localhost:8080
```

## Security Considerations

### Recommended Additional Security / TODOs

1. **Network Segmentation**: Place Docker hosts in isolated network
2. **Container Image Scanning**: Use tools like Trivy or Clair
3. **Registry Security**: Use private registry with authentication
4. **Runtime Security**: Consider Falco or similar tools
5. **Centralized Logging**: Forward Docker logs to secure log server

## Troubleshooting

### Docker Service Won't Start

```bash
# Check AppArmor
sudo aa-status | grep slirp4netns
sudo journalctl | grep -i apparmor | grep slirp4netns

# Check procfs
mount | grep proc

# Check Docker logs
sudo -u dockeruser journalctl --user -u docker -n 50
```

### Containers Can't Access Network

```bash
# Test slirp4netns
sudo -u dockeruser /usr/bin/slirp4netns --help

# Check firewall
sudo ufw status verbose

# Check Docker network
sudo -u dockeruser docker network ls
sudo -u dockeruser docker network inspect bridge
```

### Permission Errors

```bash
# Check Docker user groups
groups dockeruser

# Should include: dockeruser procfs-access

# Check file permissions
ls -la /home/dockeruser/bin/
ls -la /home/dockeruser/.config/systemd/user/
```

## Advanced: Kubernetes with Docker

If running Kubernetes (like microk8s) on the same host, you'll need additional firewall rules. Put them in `PRE_RUN_EXTRA_COMMANDS`, which runs before the ufw role: that role applies default deny in and out on every run, and rules added by `POST_RUN_EXTRA_COMMANDS` arrive only when all hardening roles have finished, many minutes later. Give every rule the comment `ansible managed`; the ufw role deletes any rule without it on each run. The block runs before any role installs ufw, and bash runs it without stopping at a failed command, so start it with `set -euo pipefail` and install ufw if the host does not ship it (Debian).

```yaml
PRE_RUN_EXTRA_COMMANDS: |
  set -euo pipefail
  command -v ufw >/dev/null 2>&1 || { apt-get update && apt-get install -y --no-install-recommends ufw; }

  # Kubernetes networking
  ufw allow in on cni0 comment 'ansible managed'
  ufw allow in on flannel.1 comment 'ansible managed'
  ufw allow in on cali+ comment 'ansible managed'
  ufw allow in on vxlan.calico comment 'ansible managed'

  # Kubernetes API
  ufw allow 6443/tcp comment 'ansible managed'
  ufw allow 16443/tcp comment 'ansible managed'

  # Kubernetes pod networking
  ufw route allow in on cali+ out on vxlan.calico comment 'ansible managed'
  ufw route allow in on vxlan.calico out on cali+ comment 'ansible managed'
```

Outgoing traffic is denied by default as well, so the host's own traffic to the pods needs `ufw allow out` rules (pod interfaces, pod CIDR). After the run, `journalctl -k | grep 'UFW BLOCK'` lists what is still dropped.

## References

- [Docker Rootless Mode Documentation](https://docs.docker.com/engine/security/rootless/)
- [konstruktoid.hardening collection](https://github.com/konstruktoid/ansible-collection-hardening)
- [konstruktoid.docker_rootless Role](https://github.com/konstruktoid/ansible-role-docker-rootless)
- [CIS Docker Benchmark](https://www.cisecurity.org/benchmark/docker)
- [AppArmor Documentation](https://gitlab.com/apparmor/apparmor/-/wikis/Documentation)
