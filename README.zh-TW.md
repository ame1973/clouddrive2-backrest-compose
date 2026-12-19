# CloudDrive2 + Backrest Compose

[![Compose checks](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml/badge.svg)](https://github.com/ame1973/clouddrive2-backrest-compose/actions/workflows/ci.yml)

[English](README.md) | [简体中文](README.zh-CN.md) | **繁體中文**

這套 Docker Compose 範本適用於 Linux NAS 或伺服器。它使用 [CloudDrive2](https://www.clouddrive2.com/) 透過 FUSE 掛載雲端儲存空間，並由 [Backrest](https://github.com/garethgeorge/backrest) 管理及排程 Restic 備份工作。

停止 CloudDrive2 後，共用的 FUSE 掛載點有時會殘留，導致 Docker 在下次部署時啟動失敗。這套範本旨在解決這個常見問題。

> 本範本由社群獨立維護，與 CloudDrive2 和 Backrest 官方專案無隸屬關係。

## 快速開始

在 Linux 主機上確認符合[環境需求](#環境需求)。部署只需 [compose.yaml](compose.yaml) 和本機 `.env` 檔案。

- **新建儲存庫** — 複製 [.env.example](.env.example)，設定主機路徑，依照[首次部署](#首次部署)的步驟先啟動 CloudDrive2，掛載雲端儲存空間後再建立儲存庫。
- **現有儲存庫** — 維持 `REQUIRE_EXISTING_REPO=true`，依照[移轉指南](#移轉現有的-clouddrive2--backrest-部署)操作。

## 設計背景

如果直接將動態 FUSE 掛載點繫結至容器，使用者空間的檔案系統中斷連線後，Docker 可能會顯示以下錯誤。

```text
Error response from daemon: invalid mount config for type "bind":
stat /path/to/mount/CloudDrive: transport endpoint is not connected
```

健康檢查無法修復已中斷連線的檔案系統，依相依順序啟動服務也無法避免所有繫結掛載錯誤。因此，範本將穩定的父目錄繫結至容器，再透過掛載傳播讓容器存取其下的 FUSE 子掛載點。

## 架構

```mermaid
flowchart TD
    INIT["mount-init · 一次性初始化"] -->|成功完成| CD["CloudDrive2 · 提供 FUSE 掛載"]
    CD -->|通過健康檢查| BR["Backrest · 排程 Restic 工作"]
    CD <-->|rshared| HOST["主機上穩定的掛載目錄"]
    HOST -->|rslave| BR
    INIT --> ALIAS["備份目錄別名 · 相對符號連結"]
    INIT --> GUARD["Restic 防護指令碼 · 具名磁碟區"]
    GUARD -->|唯讀| BR
```

- **穩定的繫結掛載**。Backrest 繫結至雲端儲存空間 FUSE 掛載點的父目錄。
- **安全處理失效的掛載點**。只有預期的 CloudFS 掛載點明確回報傳輸端點已中斷連線時，一次性初始化服務才會嘗試正常卸載。遇到未知或使用中的掛載點時，服務會停止並回報錯誤，避免強制卸載。
- **固定的儲存庫路徑**。初始化服務會自動建立相對符號連結，保留設定的儲存庫 URI，無需手動建立連結或修改上游映像檔的進入點。
- **驗證實際掛載狀態**。健康檢查和 Restic 防護指令碼會確認指定目錄已掛載 CloudFS 且可寫入。
- **檢查失敗時阻止操作**。Backrest 透過自動產生的防護指令碼呼叫 Restic。每次執行前，指令碼都會檢查掛載點和指定的儲存庫。首次初始化時，指令碼會檢查雲端備份目錄。
- **便於移轉的設定**。主機路徑和雲端目錄名稱都在環境變數檔中設定。請勿將備份資料或應用程式密碼提交至 Git。

## 環境需求

- 在 Linux 上執行 Docker Engine，使用 Docker Standalone 模式。此範本不適用於 Swarm。Docker Compose 需支援繫結掛載的長格式語法、掛載傳播，以及依健康狀態和完成狀態設定服務相依條件。
- Linux 主機需與 CloudDrive2 相容，並提供可用的 `/dev/fuse` 裝置。
- 在主機上，為穩定掛載目錄所在的檔案系統啟用共用掛載傳播。各發行版的設定方式不同，需在主機上另外設定。請參閱 [CloudDrive2 Docker 部署指南](https://www.clouddrive2.com/en/docker.html)與 [Docker 繫結掛載文件](https://docs.docker.com/engine/storage/bind-mounts/)。
- 備妥本機備份來源，並為 CloudDrive2 快取預留足夠的儲存空間。請依主機環境設定權限並選擇合適的映像檔架構。
- 使用可信任的 Docker 主機。CloudDrive2 和短暫執行的初始化服務需要較高的權限。初始化服務停用網路，僅掛載初始化所需的目錄和防護指令碼磁碟區。請勿授予不受信任的映像檔這些權限。

不同版本的 Linux 核心對遞迴唯讀掛載的處理方式有所不同。範本**不依賴**唯讀父目錄下的子掛載點仍可寫入這項行為。

## 設定

請以 `.env.example` 為範本，部署前編輯 `.env`。

```bash
test -e .env || cp .env.example .env
```

| 變數 | 用途 |
|---|---|
| `DOCKER_DATA` | 主機上用來持久儲存 CloudDrive2 和 Backrest 資料的目錄 |
| `CACHE_DATA` | 主機上存放 CloudDrive2 暫存檔和緩衝檔案的目錄 |
| `SOURCE_DATA` | 現有的本機備份來源，以唯讀方式掛載 |
| `SOURCE_CONTAINER_PATH` | 容器內的備份來源路徑，移轉時應保留現有備份計畫使用的路徑 |
| `CLOUD_MOUNT_NAME` | CloudDrive2 在 `/CloudNAS` 下的 FUSE 掛載目錄名稱 |
| `CLOUD_BACKUP_DIR` | 雲端掛載點內現有或新建的備份目錄名稱 |
| `BACKUP_ALIAS` | 在 `/userdata/backup_destination` 下使用的固定備份目錄別名 |
| `RESTIC_REPO_DIR` | 備份目錄別名下的 Restic 儲存庫目錄名稱 |
| `REQUIRE_EXISTING_REPO` | 日常使用和移轉時設為 `true`，僅在首次設定時暫時設為 `false` |
| `BIND_IP` | 本機監聽位址，預設使用回送位址以限制存取 |
| `CLOUDDRIVE_IMAGE`, `BACKREST_IMAGE` | 要使用的映像檔標籤或摘要 |

採用範例中的預設值時，Backrest 使用以下儲存庫 URI。

```text
/userdata/backup_destination/backup/restic-repository
```

初始化服務會在掛載目錄中建立名為 `backup` 的符號連結，指向 `CloudDrive/backup`。請勿手動建立此連結或變更其目標。

掛載目錄和所有設定的繫結掛載來源都必須事先存在。`create_host_path: false` 可防止 Docker 自動建立空的資料目錄。移轉現有部署時，請保留或移轉應用程式設定、Backrest 資料、快取和備份來源的路徑對應。範例使用 `clouddrive2/temp` 和 `clouddrive2/file_buffer_cache` 作為快取子目錄，請依現有目錄結構調整。

雲端備份目錄和儲存庫需使用實際目錄，`config` 需為一般檔案。兩個服務都會拒絕這些位置的符號連結，並檢查掛載點和檔案系統的讀寫旗標。初始化服務仍會自動建立 `BACKUP_ALIAS` 符號連結。

## 首次部署

1. 在 `.env` 中設定主機路徑。全新部署時，請以適當的主機使用者身分建立所需的設定、資料、掛載和快取目錄。

   ```bash
   # 以下路徑僅供參考，請依實際設定調整，並使用現有的備份來源。
   mkdir -p /srv/docker-data/clouddrive2/{mount,config} \
     /srv/docker-data/backrest/{config,data} \
     /srv/backup-cache/clouddrive2/{temp,file_buffer_cache}
   ```

2. 暫時設定 `REQUIRE_EXISTING_REPO=false`。驗證 Compose 解析後的設定，接著僅啟動 CloudDrive2 及其相依服務。

   ```bash
   docker compose config --quiet
   docker compose up -d clouddrive2
   ```

3. 開啟 CloudDrive2 管理介面，將選定的雲端儲存空間掛載至 `/CloudNAS` 下設定的目錄。如果雲端尚無指定的備份目錄，請在雲端儲存空間中建立。請勿在尚未掛載的 FUSE 路徑下建立本機備用目錄。雲端目錄可用之前，CloudDrive2 可能顯示為 `unhealthy`。

4. 啟動所有服務並查看狀態。

   ```bash
   docker compose up -d
   docker compose ps -a
   ```

5. 在 Backrest 中使用設定的 URI 建立儲存庫，切勿另選本機路徑。設定儲存庫密碼並執行一次小規模測試備份。初始化成功後，停止所有執行中的備份工作，等候雲端寫入全部完成，再將 `REQUIRE_EXISTING_REPO` 改為 `true` 並重新部署。此後，防護指令碼會要求現有的 Restic 儲存庫設定檔可供讀取。

依預設，CloudDrive2 和 Backrest 的管理介面分別監聽主機回送位址的 19798 和 9898 連接埠。請透過 SSH 通道或具備身分驗證的反向代理伺服器存取，也可以明確指定可信任的區域網路位址。請勿將任一管理介面直接開放至網際網路。

## 移轉現有的 CloudDrive2 / Backrest 部署

1. 備份目前的 Compose 檔案、環境變數設定和應用程式設定。停止執行中的備份、檢查、清理（prune）或還原作業，等候 CloudDrive2 的上傳和寫入佇列清空。
2. 停止原有服務，保留主機資料和具名磁碟區。
3. 依現有部署設定主機路徑、掛載名稱、備份目錄、別名和儲存庫目錄。沿用現有儲存庫的 URI 和容器內的備份來源路徑。維持 `REQUIRE_EXISTING_REPO=true`。
4. 沿用已驗證的映像檔版本，移轉期間避免下載新映像檔。先執行 `docker compose config --quiet` 驗證設定，再執行 `docker compose up -d`。
5. 核對儲存庫 ID 和已知快照，確認無誤後再為新的備份工作排程。

使用 **Portainer** 時，開啟現有 Docker Standalone 堆疊的 Editor，貼上 `compose.yaml` 的內容，在 Environment variables 中匯入自己的 `.env` 檔案。移轉時更新堆疊，請關閉重新下載映像檔的選項。詳見 [Portainer 堆疊編輯文件](https://docs.portainer.io/user/docker/stacks/edit)。

## 驗證與日常維護

執行 `docker compose ps -a` 後，各服務應處於以下狀態。

| 服務 | 狀態 |
|---|---|
| mount-init | Exited (0) |
| clouddrive2 | Running / healthy |
| backrest | Running / healthy |

再次備份前，請執行以下檢查。

```bash
docker compose logs mount-init
docker compose exec backrest /guard/restic-guard --verify-mount
docker compose exec backrest printenv BACKREST_RESTIC_COMMAND
docker compose logs --tail 50 backrest
```

Restic 指令路徑應為 `/guard/restic-guard`。請在 Backrest 管理介面和實際工作流程中確認目前版本確實呼叫了該指令碼。僅查看環境變數無法確認這一點。

以下指令以唯讀方式查詢最近一次快照。如果變更了範例中的目錄名稱，請一併替換 URI。

```bash
docker compose exec backrest /guard/restic-guard \
  -r /userdata/backup_destination/backup/restic-repository \
  snapshots --no-lock --latest 1
```

依提示輸入儲存庫密碼。成功列出快照可以驗證儲存庫存取權限和解密能力。若要進一步驗證備份完整性，請實際執行一次小規模備份和還原，並安排適當的定期儲存庫檢查。雲端上傳期間請讓 CloudDrive2 持續執行，避免延誤上傳。

如果只需重新啟動 Backrest，請先確認沒有工作正在執行，再執行以下指令。

```bash
docker compose restart backrest
```

若要測試所有服務的停止和重新啟動，請等候備份工作和待處理的雲端寫入全部完成。停止所有服務後，使用 `docker compose up -d` 或 Portainer 的堆疊控制項重新啟動。檢查初始化記錄、兩個應用程式的健康狀態、掛載傳播和快照存取情況，並嘗試還原少量資料。**切勿使用重要資料的唯一副本測試故障處理。**

## 單一檔案還原演練

從已知快照中選擇一個內容未變的小檔案。將下方的快照 ID、儲存庫 URI 和檔案路徑替換成實際值。請使用快照記錄的絕對路徑，可以在 Backrest 中執行 `restic ls` 查詢。在 Compose 目錄執行下列指令，並依提示輸入儲存庫密碼。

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

比較兩行校驗值。兩者相同表示還原的檔案與目前的來源檔案一致。還原副本會保留在上方顯示的容器暫存目錄中，直到手動刪除或重建容器。為了方便災難復原，請在 NAS 以外的地方妥善保存儲存庫 URI、密碼和 Backrest 設定檔副本。

## 疑難排解

### `Transport endpoint is not connected`

當預期的 CloudFS 掛載點回報上述錯誤時，初始化服務會嘗試正常卸載。如果初始化服務無法啟動或正常卸載失敗，請依下列步驟處理。

1. 停止備份作業和兩個應用程式容器，確認沒有其他服務正在使用受影響的雲端掛載點。
2. 檢查主機的掛載記錄和該掛載點。請勿對異常的掛載點執行遞迴刪除操作。

   ```bash
   grep -F '/your/configured/mount/path' /proc/self/mountinfo
   ls -ld /your/configured/mount/path/CloudDrive
   ```

3. 只有確認該 FUSE 掛載點確實已中斷連線，且沒有程序正在寫入後，才可嘗試正常卸載該掛載點。

   ```bash
   sudo umount /your/configured/mount/path/CloudDrive
   ```

4. 確認失效的掛載點已移除後再重新部署。如果卸載失敗，請查明原因，切勿強制卸載或刪除儲存庫資料。

### Backrest 顯示為 `unhealthy`

檢查 CloudDrive2 管理介面、初始化服務的輸出、雲端連線、符號連結和儲存庫健康檢查結果。即使目錄可以存取，也需確認雲端儲存空間已實際掛載。如果 Restic 防護指令碼檢查失敗，應將這次備份視為失敗，切勿略過檢查。

### 已有本機備用目錄或符號連結指向異常

如果現有路徑與設定不符，初始化服務會停止並保留該路徑。修改前，請先確認其中是否包含寫入本機的備份或其他資料。

## 適用範圍與限制

- 原始架構已在一台 Linux NAS 上驗證。容器透過繫結父目錄存取了正常運作的 FUSE 子掛載點，初始化服務成功結束，兩個應用程式均通過健康檢查，防護指令碼也成功開啟了現有儲存庫並列出已知快照。公開範本在此基礎上加入可調整的參數，測試範圍有限，尚未涵蓋所有 NAS、核心、Docker 版本和映像檔組建。
- Compose 啟動一次性服務時會執行初始化。如果 CloudDrive2 當機後由 Docker 自動重新啟動，初始化步驟可能不會再次執行。初始化失敗或掛載點沒有回應時，可能仍需管理員介入。
- 防護指令碼在呼叫 Restic 前檢查掛載點。它無法保證整個作業期間雲端儲存空間持續可用，也無法清空待寫入佇列或避免所有競爭條件。指令碼僅檢查指定的單一儲存庫是否存在，不提供通用的指令沙箱。
- 範本僅適用於**一個透過 FUSE 掛載、以本機路徑存取的 Restic 儲存庫**。其他儲存庫、其他備份引擎及直接呼叫 `/bin/restic` 的操作均不會自動受到此指令碼的保護。
- 健康檢查用於確認掛載點是否就緒，無法全面驗證應用程式可用性或遠端資料持久性。即使狀態變為 `unhealthy`，Docker 也不會自動停止所有應用程式作業。
- 為方便使用，預設映像檔標籤為 `latest`。正式環境請固定使用經過測試的標籤或映像檔摘要。升級時，應用程式可能會移轉已儲存的資料庫。
- 請勿提交認證資訊、實際路徑、執行記錄或個人備份記錄。

## 開發檢查

在 Linux 開發機器上執行離線設定測試。

```bash
python3 -m pip install PyYAML
python3 test_config.py -v
docker compose --env-file .env.example config --quiet
REQUIRE_EXISTING_REPO=false docker compose --env-file .env.example config --quiet
```

測試涵蓋 YAML 解析、環境變數涵蓋範圍、Shell 語法和模擬的 mountinfo 情境，包括掛載點缺失、錯誤、重複或唯讀，別名無效，以及儲存庫首次初始化模式。測試不會實際掛載 FUSE 或存取真實的儲存庫。

## 參與貢獻

歡迎回報問題或提出建議。請提供已移除敏感資訊的版本資訊、掛載傳播設定、重現步驟和相關記錄。請勿公開密碼、權杖、個人檔名、儲存庫金鑰或完整的私人設定。

## 授權條款

本專案採用 MIT 授權條款。CloudDrive2、Backrest 和 Restic 各自遵循其上游專案的授權條款。
