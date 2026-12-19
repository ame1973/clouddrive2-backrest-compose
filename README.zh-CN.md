# CloudDrive2 + Backrest Compose

[![Compose checks](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml/badge.svg)](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml)

[English](README.md) | **简体中文** | [繁體中文](README.zh-TW.md)

这套 Docker Compose 模板适用于 Linux NAS 或服务器。它使用 [CloudDrive2](https://www.clouddrive2.com/) 通过 FUSE 挂载云存储，并由 [Backrest](https://github.com/garethgeorge/backrest) 管理和调度 Restic 备份任务。

停止 CloudDrive2 后，共享的 FUSE 挂载点有时会残留，导致 Docker 在下次部署时启动失败。这套模板旨在解决这一常见问题。

> 本模板由社区独立维护，与 CloudDrive2 和 Backrest 官方项目无隶属关系。

## 快速开始

在 Linux 主机上确认满足[环境要求](#环境要求)。部署只需 [compose.yaml](compose.yaml) 和本地 `.env` 文件。

- **新建仓库** — 复制 [.env.example](.env.example)，设置主机路径，按[首次部署](#首次部署)的步骤先启动 CloudDrive2，挂载云盘后再创建仓库。
- **已有仓库** — 保持 `REQUIRE_EXISTING_REPO=true`，按[迁移指南](#迁移现有的-clouddrive2--backrest-部署)操作。

## 设计背景

如果直接将动态 FUSE 挂载点绑定到容器，用户空间文件系统断开连接后，Docker 可能会报错。

```text
Error response from daemon: invalid mount config for type "bind":
stat /path/to/mount/CloudDrive: transport endpoint is not connected
```

健康检查无法修复已断开的文件系统，按依赖顺序启动服务也无法避免所有绑定挂载错误。因此，模板将稳定的父目录绑定到容器，再通过挂载传播让容器访问其下的 FUSE 子挂载点。

## 架构

```mermaid
flowchart TD
    INIT["mount-init · 一次性初始化"] -->|成功完成| CD["CloudDrive2 · 提供 FUSE 挂载"]
    CD -->|健康检查通过| BR["Backrest · 调度 Restic 任务"]
    CD <-->|rshared| HOST["宿主机上稳定的挂载目录"]
    HOST -->|rslave| BR
    INIT --> ALIAS["备份目录别名 · 相对符号链接"]
    INIT --> GUARD["Restic 防护脚本 · 命名卷"]
    GUARD -->|只读| BR
```

- **稳定的绑定挂载**。Backrest 绑定云存储 FUSE 挂载点的父目录。
- **安全处理失效的挂载点**。只有预期的 CloudFS 挂载点明确报出传输端点已断开的错误时，一次性初始化服务才会尝试正常卸载。遇到未知或正在使用的挂载点时，服务会停止并报错，避免强制卸载。
- **固定的仓库路径**。初始化服务自动创建相对符号链接，保留配置的仓库 URI，无需手动创建链接或修改上游镜像的入口程序。
- **验证实际挂载状态**。健康检查和 Restic 防护脚本会确认指定目录已挂载 CloudFS 且可写。
- **检查失败时阻止操作**。Backrest 通过自动生成的防护脚本调用 Restic。每次执行前，脚本都会检查挂载点和指定的仓库。首次初始化时，脚本会检查云端备份目录。
- **便于迁移的配置**。宿主机路径和云端目录名都在环境变量文件中设置。请勿将备份数据或应用密码提交到 Git。

## 环境要求

- 在 Linux 上运行 Docker Engine，使用 Docker Standalone 模式。此模板不适用于 Swarm。Docker Compose 需支持绑定挂载的长语法、挂载传播，以及按健康状态和完成状态设置服务依赖条件。
- Linux 宿主机需兼容 CloudDrive2，并提供可用的 `/dev/fuse` 设备。
- 在宿主机上，为稳定挂载目录所在的文件系统启用共享挂载传播。各发行版的配置方式不同，需在宿主机上单独设置。请参阅 [CloudDrive2 Docker 部署指南](https://www.clouddrive2.com/en/docker.html)和 [Docker 绑定挂载文档](https://docs.docker.com/engine/storage/bind-mounts/)。
- 准备好本地备份源，并为 CloudDrive2 缓存预留足够的存储空间。根据宿主机环境设置权限并选择合适的镜像架构。
- 使用可信的 Docker 宿主机。CloudDrive2 和短时运行的初始化服务需要较高权限。初始化服务禁用网络，仅挂载初始化所需的目录和防护脚本卷。请勿授予不可信的镜像这些权限。

不同版本的 Linux 内核对递归只读挂载的处理方式有所不同。模板**不依赖**只读父目录下的子挂载点仍可写这一行为。

## 配置

请以 `.env.example` 为模板，部署前编辑 `.env`。

```bash
test -e .env || cp .env.example .env
```

| 变量 | 用途 |
|---|---|
| `DOCKER_DATA` | 宿主机上用于持久化存储 CloudDrive2 和 Backrest 数据的目录 |
| `CACHE_DATA` | 宿主机上存放 CloudDrive2 临时文件和缓冲文件的目录 |
| `SOURCE_DATA` | 已有的本地备份源，以只读方式挂载 |
| `SOURCE_CONTAINER_PATH` | 容器内的备份源路径，迁移时应保留现有备份计划使用的路径 |
| `CLOUD_MOUNT_NAME` | CloudDrive2 在 `/CloudNAS` 下的 FUSE 挂载目录名 |
| `CLOUD_BACKUP_DIR` | 云存储挂载点内已有或新建的备份目录名 |
| `BACKUP_ALIAS` | 在 `/userdata/backup_destination` 下使用的固定备份目录别名 |
| `RESTIC_REPO_DIR` | 备份目录别名下的 Restic 仓库目录名 |
| `REQUIRE_EXISTING_REPO` | 日常使用和迁移时设为 `true`，仅在首次设置时临时设为 `false` |
| `BIND_IP` | 本地监听地址，默认使用回环地址以限制访问 |
| `CLOUDDRIVE_IMAGE`, `BACKREST_IMAGE` | 要使用的镜像标签或摘要 |

采用示例中的默认值时，Backrest 使用以下仓库 URI。

```text
/userdata/backup_destination/backup/restic-repository
```

初始化服务会在挂载目录中创建名为 `backup` 的符号链接，指向 `CloudDrive/backup`。请勿手动创建该链接或更改其目标。

挂载目录和所有配置的绑定挂载源都必须事先存在。`create_host_path: false` 可防止 Docker 自动创建空的数据目录。迁移现有部署时，请保留或迁移应用配置、Backrest 数据、缓存和备份源的路径映射。示例使用 `clouddrive2/temp` 和 `clouddrive2/file_buffer_cache` 作为缓存子目录，请根据现有目录结构调整。

云端备份目录和仓库需使用真实目录，`config` 需为普通文件。两个服务都会拒绝这些位置的符号链接，并检查挂载点和文件系统的读写标志。初始化服务仍会自动创建 `BACKUP_ALIAS` 符号链接。

## 首次部署

1. 在 `.env` 中设置宿主机路径。全新部署时，请以合适的宿主机用户身份创建所需的配置、数据、挂载和缓存目录。

   ```bash
   # 以下路径仅供参考，请按实际配置调整，并使用已有的备份源。
   mkdir -p /srv/docker-data/clouddrive2/{mount,config} \
     /srv/docker-data/backrest/{config,data} \
     /srv/backup-cache/clouddrive2/{temp,file_buffer_cache}
   ```

2. 临时设置 `REQUIRE_EXISTING_REPO=false`。验证 Compose 解析后的配置，然后仅启动 CloudDrive2 及其依赖服务。

   ```bash
   docker compose config --quiet
   docker compose up -d clouddrive2
   ```

3. 打开 CloudDrive2 管理界面，将选定的云存储挂载到 `/CloudNAS` 下配置的目录。如果云端尚无指定的备份目录，请在云存储中创建。请勿在尚未挂载的 FUSE 路径下创建本地备用目录。云端目录可用之前，CloudDrive2 可能显示为 `unhealthy`。

4. 启动全部服务并查看状态。

   ```bash
   docker compose up -d
   docker compose ps -a
   ```

5. 在 Backrest 中使用配置的 URI 创建仓库，切勿另选本地路径。设置仓库密码并执行一次小规模测试备份。初始化成功后，停止所有正在运行的备份任务，等待云端写入全部完成，再将 `REQUIRE_EXISTING_REPO` 改为 `true` 并重新部署。此后，防护脚本会要求已有的 Restic 仓库配置文件可读。

默认情况下，CloudDrive2 和 Backrest 的管理界面分别监听宿主机回环地址的 19798 和 9898 端口。请通过 SSH 隧道或带身份验证的反向代理访问，也可以显式配置可信的局域网地址。请勿将任一管理界面直接暴露到公网。

## 迁移现有的 CloudDrive2 / Backrest 部署

1. 备份当前的 Compose 文件、环境变量设置和应用配置。停止正在运行的备份、检查、清理（prune）或恢复操作，等待 CloudDrive2 的上传和写入队列清空。
2. 停止原有服务，保留宿主机数据和命名卷。
3. 按照现有部署设置宿主机路径、挂载名称、备份目录、别名和仓库目录。沿用现有仓库的 URI 和容器内的备份源路径。保持 `REQUIRE_EXISTING_REPO=true`。
4. 沿用已验证的镜像版本，迁移期间避免拉取新镜像。先运行 `docker compose config --quiet` 验证配置，再运行 `docker compose up -d`。
5. 核对仓库 ID 和已知快照，确认无误后再安排新的备份任务。

使用 **Portainer** 时，打开现有 Docker Standalone 堆栈的 Editor，粘贴 `compose.yaml` 的内容，在 Environment variables 中导入自己的 `.env` 文件。迁移时更新堆栈，请关闭重新拉取镜像的选项。详见 [Portainer 堆栈编辑文档](https://docs.portainer.io/user/docker/stacks/edit)。

## 验证与日常维护

运行 `docker compose ps -a` 后，各服务应处于以下状态。

| 服务 | 状态 |
|---|---|
| mount-init | Exited (0) |
| clouddrive2 | Running / healthy |
| backrest | Running / healthy |

再次备份前，请执行以下检查。

```bash
docker compose logs mount-init
docker compose exec backrest /guard/restic-guard --verify-mount
docker compose exec backrest printenv BACKREST_RESTIC_COMMAND
docker compose logs --tail 50 backrest
```

Restic 命令路径应为 `/guard/restic-guard`。请在 Backrest 管理界面和实际任务中确认当前版本确实调用了该脚本。仅查看环境变量无法确认这一点。

以下命令以只读方式查询最近一次快照。如果更改了示例中的目录名，请相应替换 URI。

```bash
docker compose exec backrest /guard/restic-guard \
  -r /userdata/backup_destination/backup/restic-repository \
  snapshots --no-lock --latest 1
```

按照提示输入仓库密码。成功列出快照可以验证仓库访问权限和解密能力。要进一步验证备份完整性，请实际执行一次小规模备份和恢复，并安排适当的定期仓库检查。云端上传期间请保持 CloudDrive2 运行，避免延误上传。

如果只需重启 Backrest，请先确认没有任务在运行，再执行以下命令。

```bash
docker compose restart backrest
```

要测试全部服务的停止和重新启动，请等待备份任务和待处理的云端写入全部完成。停止所有服务后，使用 `docker compose up -d` 或 Portainer 的堆栈控件重新启动。检查初始化日志、两个应用的健康状态、挂载传播和快照访问情况，并尝试恢复少量数据。**切勿使用重要数据的唯一副本测试故障处理。**

## 单文件恢复演练

从已知快照中选择一个内容未变的小文件。将下方的快照 ID、仓库 URI 和文件路径替换为实际值。请使用快照记录的绝对路径，可以在 Backrest 中运行 `restic ls` 查询。在 Compose 目录执行以下命令，并按提示输入仓库密码。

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

比较两行校验值。两者相同表示恢复的文件与当前源文件一致。恢复副本保存在上面打印的容器临时目录中，直到手动删除或重建容器。为便于灾难恢复，请在 NAS 之外妥善保存仓库 URI、密码和 Backrest 配置副本。

## 故障排除

### `Transport endpoint is not connected`

当预期的 CloudFS 挂载点返回上述错误时，初始化服务会尝试正常卸载。如果初始化服务无法启动或正常卸载失败，请按以下步骤处理。

1. 停止备份操作和两个应用容器，确认没有其他服务使用受影响的云存储挂载点。
2. 检查宿主机的挂载记录和具体挂载点。请勿对异常挂载点执行递归删除操作。

   ```bash
   grep -F '/your/configured/mount/path' /proc/self/mountinfo
   ls -ld /your/configured/mount/path/CloudDrive
   ```

3. 只有确认该 FUSE 挂载点确已断开且没有进程正在写入后，才可尝试正常卸载该挂载点。

   ```bash
   sudo umount /your/configured/mount/path/CloudDrive
   ```

4. 确认失效的挂载点已移除后再重新部署。如果卸载失败，请排查原因，切勿强制卸载或删除仓库数据。

### Backrest 显示为 `unhealthy`

检查 CloudDrive2 管理界面、初始化服务的输出、云端连接、符号链接和仓库健康检查结果。即使目录可以访问，也需确认云存储已实际挂载。如果 Restic 防护脚本检查失败，应将本次备份视为失败，切勿绕过检查。

### 已存在本地备用目录或符号链接指向异常

如果已有路径与配置不符，初始化服务会停止并保留该路径。修改前，请先确认其中是否包含写入本地的备份或其他数据。

## 适用范围与限制

- 原始架构已在一台 Linux NAS 上验证。容器通过绑定父目录访问了正常运行的 FUSE 子挂载点，初始化服务成功退出，两个应用均通过健康检查，防护脚本也成功打开了已有仓库并列出了已知快照。公开模板在此基础上增加了可配置参数，测试范围有限，尚未覆盖所有 NAS、内核、Docker 版本和镜像构建。
- Compose 启动一次性服务时会执行初始化。如果 CloudDrive2 崩溃后由 Docker 自动重启，初始化步骤可能不会再次执行。初始化失败或挂载点无响应时，可能仍需管理员介入。
- 防护脚本在调用 Restic 前检查挂载点。它无法保证整个操作期间云存储持续可用，也无法清空待写入队列或避免所有竞态条件。脚本仅检查指定的单个仓库是否存在，不提供通用的命令沙箱。
- 模板仅适用于**一个通过 FUSE 挂载、以本地路径访问的 Restic 仓库**。其他仓库、其他备份引擎以及直接调用 `/bin/restic` 的操作均不会自动受到该脚本的保护。
- 健康检查用于确认挂载点是否就绪，无法全面验证应用可用性或远端数据持久性。即使状态变为 `unhealthy`，Docker 也不会自动停止所有应用操作。
- 为方便使用，默认镜像标签为 `latest`。生产部署请固定使用经过测试的标签或镜像摘要。升级时，应用可能会迁移已持久化的数据库。
- 请勿提交凭据、实际路径、运行日志或个人备份记录。

## 开发检查

在 Linux 开发机上运行离线配置测试。

```bash
python3 -m pip install PyYAML
python3 test_config.py -v
docker compose --env-file .env.example config --quiet
REQUIRE_EXISTING_REPO=false docker compose --env-file .env.example config --quiet
```

测试涵盖 YAML 解析、环境变量覆盖情况、Shell 语法和模拟的 mountinfo 场景，包括挂载点缺失、错误、重复或只读，别名无效，以及仓库首次初始化模式。测试不会实际挂载 FUSE 或访问真实仓库。

## 参与贡献

欢迎报告问题或提出建议。请提供脱敏后的版本信息、挂载传播设置、复现步骤和相关日志。请勿公开密码、令牌、个人文件名、仓库密钥或完整的私有配置。

## 许可证

本项目采用 MIT 许可证。CloudDrive2、Backrest 和 Restic 各自遵循其上游项目的许可条款。
