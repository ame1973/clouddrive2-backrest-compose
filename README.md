# CloudDrive2 + Backrest Compose

[![Compose checks](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml/badge.svg)](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml)

**English** | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md)

A reusable Docker Compose stack for running [CloudDrive2](https://www.clouddrive2.com/) as a FUSE-backed cloud storage gateway and [Backrest](https://github.com/garethgeorge/backrest) as a Restic backup orchestrator on a Linux NAS or server.

The design addresses a common operational failure: stopping CloudDrive2 while a shared FUSE mount remains behind can cause Docker to fail at the next stack deployment.

> This is an independent community deployment template, not an official CloudDrive2 or Backrest project.

## Quick start

On a Linux host with Docker Compose, check the [prerequisites](#prerequisites). Deployment uses [compose.yaml](compose.yaml) and a local `.env` file.

- **New repository** — Copy [.env.example](.env.example), set the host paths and follow [first-time deployment](#first-time-deployment). Start CloudDrive2 first so you can mount the cloud storage before creating the repository.
- **Existing repository** — Keep `REQUIRE_EXISTING_REPO=true` and follow the [migration steps](#migrating-an-existing-clouddrive2--backrest-stack).

## Why this exists

A direct bind mount to a dynamic FUSE mount point can fail after its userspace filesystem disconnects:

```text
Error response from daemon: invalid mount config for type "bind":
stat /path/to/mount/CloudDrive: transport endpoint is not connected
```

A health check alone cannot repair a disconnected filesystem, and dependency ordering does not prevent every bind-mount creation failure. The design therefore binds the stable parent directory and lets mount propagation expose the FUSE submount.

## Architecture

```mermaid
flowchart TD
    INIT["mount-init · one-shot setup"] -->|success| CD["CloudDrive2 · FUSE provider"]
    CD -->|healthy| BR["Backrest · Restic orchestration"]
    CD <-->|rshared| HOST["Stable host mount directory"]
    HOST -->|rslave| BR
    INIT --> ALIAS["Relative backup-directory alias"]
    INIT --> GUARD["Restic guard · named volume"]
    GUARD -->|read-only| BR
```

- **Stable bind mount:** Backrest binds the parent, not the cloud FUSE mount itself.
- **Safer stale-mount handling:** a one-shot initializer attempts a normal unmount only when the expected CloudFS mount explicitly reports a disconnected transport endpoint; it refuses unknown or busy mounts instead of forcing removal.
- **Stable paths:** a relative symlink preserves the configured repository URI without manually creating a link or modifying the upstream image entrypoint.
- **Real mount checks:** health checks and the Restic guard verify an actual, writable CloudFS mount rather than checking only whether a directory exists.
- **Fail-closed commands:** Backrest is configured to use the generated Restic wrapper. Before an operation, it checks the mount and expected repository (or cloud directory in bootstrap mode).
- **Portable settings:** host paths and cloud directory names live in the environment file. Neither the backup data nor application passwords belong in Git.

## Prerequisites

- Linux Docker Engine with Docker Compose supporting long-form bind mounts, mount propagation, and health/completion dependency conditions (Docker Standalone, not Swarm).
- CloudDrive2-compatible Linux host and an available `/dev/fuse` device.
- Shared propagation on the host filesystem containing the stable mount directory. Follow the [CloudDrive2 Docker deployment guide](https://www.clouddrive2.com/en/docker.html) and [Docker bind mount documentation](https://docs.docker.com/engine/storage/bind-mounts/). Host mount configuration varies by distro; Compose cannot replace it.
- Local source data and enough storage for the CloudDrive2 cache. Choose permissions and image architecture appropriate for your host.
- A trusted Docker host. CloudDrive2 and the short-lived initializer require elevated privileges; the initializer has no network and only mounts the setup and guard volumes. Do not deploy untrusted images with these privileges.

The generic template intentionally does **not** depend on a read-only parent resulting in writable nested mounts. Recursive read-only behavior changes with Linux kernel versions.

## Configuration

Use `.env.example` as a starting point and edit `.env` before deploying.

```bash
test -e .env || cp .env.example .env
```

| Variable | Purpose |
|---|---|
| `DOCKER_DATA` | Host directory for persisted CloudDrive2 and Backrest data |
| `CACHE_DATA` | Host directory for CloudDrive2 temporary and buffered files |
| `SOURCE_DATA` | Existing local backup source, mounted read-only |
| `SOURCE_CONTAINER_PATH` | Container-side backup source path (keep existing plan paths when migrating) |
| `CLOUD_MOUNT_NAME` | CloudDrive2 FUSE mount directory under `/CloudNAS` |
| `CLOUD_BACKUP_DIR` | Existing or newly created directory inside the cloud mount |
| `BACKUP_ALIAS` | Stable alias exposed under `/userdata/backup_destination` |
| `RESTIC_REPO_DIR` | Restic repository directory below the backup alias |
| `REQUIRE_EXISTING_REPO` | `true` for normal use and migrations; `false` only during initial setup |
| `BIND_IP` | Local listener address; loopback is the secure default |
| `CLOUDDRIVE_IMAGE`, `BACKREST_IMAGE` | Image tags or digests to use |

With example defaults, the Backrest repository URI is:

```text
/userdata/backup_destination/backup/restic-repository
```

The stable symlink in the mount directory points from `backup` to `CloudDrive/backup`. It is created by the initializer; do not create it manually or point it somewhere else.

The mount directory and all configured bind sources must already exist; `create_host_path: false` prevents silently creating empty data directories. For an existing installation, preserve or migrate the application config, Backrest data, cache and source mapping. The example cache subdirectories are `clouddrive2/temp` and `clouddrive2/file_buffer_cache`; adapt these if your existing layout differs.

Use real directories for the cloud backup folder and repository, and a regular file for `config`. Both services reject symlinks at these locations and check that the mount and filesystem are writable. The generated `BACKUP_ALIAS` symlink is expected.

## First-time deployment

1. Choose host paths in `.env`. For a fresh configuration, create the required config, data, mount and cache directories (as the appropriate host user):

   ```bash
   # Example only: use your configured paths and existing source.
   mkdir -p /srv/docker-data/clouddrive2/{mount,config} \
     /srv/docker-data/backrest/{config,data} \
     /srv/backup-cache/clouddrive2/{temp,file_buffer_cache}
   ```

2. Set `REQUIRE_EXISTING_REPO=false` temporarily. Validate the rendered stack and start only the provider:

   ```bash
   docker compose config --quiet
   docker compose up -d clouddrive2
   ```

3. Configure CloudDrive2 in its management UI. Mount the selected cloud storage at the configured directory under `/CloudNAS`, then create the configured backup directory in the cloud storage if it does not already exist. Do not create a local fallback directory beneath an unmounted FUSE path. The provider may appear unhealthy until this cloud directory becomes available.

4. Start the full stack:

   ```bash
   docker compose up -d
   docker compose ps -a
   ```

5. In Backrest, create a repository at the configured URI (not at a separate local path). Set up a password and a small test backup. After successful initialization, stop all active backup jobs, let cloud writes drain, set `REQUIRE_EXISTING_REPO=true`, and redeploy. The guard now requires the existing Restic config.

By default, the UIs listen on the host loopback interfaces at ports 19798 and 9898. Access them through an SSH tunnel or authenticated reverse proxy, or explicitly configure a trusted LAN address. Do not expose either interface directly to the public internet.

## Migrating an existing CloudDrive2 / Backrest stack

1. Preserve a copy of the current Compose file, environment settings and application configuration. Stop active backup, check, prune or restore operations; wait for CloudDrive2's upload/write queue to drain.
2. Stop the existing stack without deleting the host data or named volumes.
3. Set the host paths, mount name, backup directory, alias and repository directory to match the existing installation. Use the existing repository's URI and backup source's container path. Keep `REQUIRE_EXISTING_REPO=true`.
4. Retain the currently tested image versions; avoid pulling new images during the migration. Validate with `docker compose config --quiet`, then run `docker compose up -d`.
5. Verify the repository ID and known snapshots before scheduling a new backup.

For **Portainer**, use the existing Docker Standalone stack's Editor, paste `compose.yaml`, and import your own `.env` under Environment variables. Update the stack without re-pulling images during migration. See [Portainer's stack editing documentation](https://docs.portainer.io/user/docker/stacks/edit).

## Validation and operations

Expected `docker compose ps -a`:

| Service | State |
|---|---|
| mount-init | Exited (0) |
| clouddrive2 | Running / healthy |
| backrest | Running / healthy |

Run these checks before performing another backup:

```bash
docker compose logs mount-init
docker compose exec backrest /guard/restic-guard --verify-mount
docker compose exec backrest printenv BACKREST_RESTIC_COMMAND
docker compose logs --tail 50 backrest
```

Expected Restic command path: `/guard/restic-guard`. Confirm Backrest's UI and workflow use it; an environment variable alone is not proof that a specific app release honors it.

A read-only snapshot query (replace the URI if you changed the example names):

```bash
docker compose exec backrest /guard/restic-guard \
  -r /userdata/backup_destination/backup/restic-repository \
  snapshots --no-lock --latest 1
```

Enter the repository password at the prompt. A successful snapshot listing verifies access and decryption, not complete backup integrity. Test an actual small backup and restore, and schedule suitable repository checks. Avoid delaying active cloud uploads by terminating the provider.

If only Backrest needs restarting, restart only that service after confirming no job is active:

```bash
docker compose restart backrest
```

For a full stop/start test, wait until backup activity and pending cloud writes have finished. Stop the stack and start it with `docker compose up -d` (or the Portainer stack controls); check initializer logs, both health statuses, mount propagation, snapshot access and a small restore. **Do not test failure handling using the only copy of important data.**

## Test a single-file restore

Choose a small, unchanged file from a known snapshot. Replace the example snapshot ID, repository URI and file path below. Use the absolute path recorded in the snapshot, which you can look up with `restic ls` in Backrest. Run these commands from the Compose directory and enter the repository password when prompted.

```bash
repo=/userdata/backup_destination/backup/restic-repository
snapshot=abcd1234
file=/userdata/source/example.txt

target=$(docker compose exec -T backrest mktemp -d /tmp/restore.XXXXXXXX) &&
  test -n "$target" &&
  echo "$target" &&
  docker compose exec backrest /guard/restic-guard -r "$repo" \
    restore "$snapshot" --target "$target" --include "$file" &&
  docker compose exec backrest sha256sum "$file" "$target$file"
```

Compare the two checksums. A match verifies this file against the current source. The restored copy stays in the temporary directory printed above until you remove it or recreate the container. For disaster recovery, keep the repository URI, password and a copy of the Backrest configuration accessible outside the NAS.

## Troubleshooting

### `Transport endpoint is not connected`

The initializer attempts a normal unmount when it sees this exact error from the expected CloudFS mount. If the initializer itself cannot start or normal unmount fails:

1. Stop backup operations and both application containers; confirm no other service uses the affected cloud mount.
2. Inspect host mount records and the specific mount. Do not run recursive file deletion on a broken mount.

   ```bash
   grep -F '/your/configured/mount/path' /proc/self/mountinfo
   ls -ld /your/configured/mount/path/CloudDrive
   ```

3. Only after confirming that the actual FUSE mount is disconnected and has no active writers, try a normal unmount of that exact mount point:

   ```bash
   sudo umount /your/configured/mount/path/CloudDrive
   ```

4. Verify the stale mount is gone before redeploying. If unmount fails, investigate rather than forcing removal or deleting repository data.

### Backrest becomes unhealthy

Check the CloudDrive2 UI, initializer output, cloud connectivity, the symlink, and the repository health check. A healthy directory alone does not mean that cloud storage is mounted. A failed Restic Guard should be treated as a backup failure; do not bypass it just to make a task succeed.

### Existing local fallback or unexpected symlink

The initializer intentionally refuses to overwrite or delete a pre-existing incompatible path. Determine whether it contains locally written backups or other data before modifying it.

## Scope and limitations

- The original architecture was exercised on a Linux NAS: the stable parent bind exposed a live FUSE child, the initializer exited successfully, both services became healthy, and the guard opened an existing repository and listed a known snapshot. The public, parameterized template is a generalized version; it is not an assertion that every NAS, kernel, Docker release or image build has been tested.
- Compose-managed initialization runs when Compose starts the one-shot service, not necessarily when Docker automatically restarts CloudDrive2 after a crash. A failed initialization or unresponsive mount can still require administrator intervention.
- The guard verifies the mount immediately before invoking Restic. It cannot guarantee the cloud remains available throughout a running operation, empty pending-write queues, or prevent every race. It checks the configured single repository's presence; it is not a generic command sandbox.
- The template is intentionally for **one FUSE-mounted local Restic repository**. Other repositories, backup engines or direct calls to `/bin/restic` are not automatically protected by this wrapper.
- Health checks test mount readiness, not every aspect of application availability or remote durability. Docker does not automatically stop all application operations on an unhealthy status.
- Image defaults use `latest` for convenience; pin a tested tag or digest for predictable production deployments. Upgrades may migrate the application's persisted database.
- Credentials, actual paths, live logs and personal backup records should never be committed.

## Development checks

Run the offline configuration tests on a Linux development machine:

```bash
python3 -m pip install PyYAML
python3 test_config.py -v
docker compose --env-file .env.example config --quiet
REQUIRE_EXISTING_REPO=false docker compose --env-file .env.example config --quiet
```

The tests cover YAML parsing, environment variable coverage, shell syntax, and synthetic mountinfo cases (missing, incorrect, duplicate or read-only mounts, invalid aliases and repository bootstrap mode). They do not perform FUSE mounts or touch a real repository.

## Contributing

Bug reports and suggestions are welcome. Include sanitized versions, mount propagation details, reproduction steps, and relevant redacted logs. Never post passwords, tokens, personal file names, repository keys or full private configuration.

## License

MIT. CloudDrive2, Backrest and Restic remain separate upstream projects under their respective terms.
