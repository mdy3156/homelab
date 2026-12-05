# 運用手順

## 初期構築

対象は Ubuntu 26.04 の VM `ubuntu-infra` です。`mdy` ユーザーと LAN アドレス `192.168.0.8/24` を用意し、リポジトリのルートで実行します。

```bash
sudo bash scripts/provision-host.sh
```

`provision-host.sh` は Docker と Compose を導入し、データディレクトリを作成します。Docker は指定の LAN アドレスが付いてから起動します。`mdy` に追加した docker グループの権限を反映するため、SSH でログインし直してください。このグループはホスト上で root 相当の権限を持ちます。

新しいホストでは次のコマンドで設定ファイルを作り、すべての項目に値を入れます。パスワードと鍵には乱数を使い、`MLFLOW_ARTIFACT_BUCKET` には `mlflow-artifacts` を指定します。既存ホストの設定はそのまま使います。

```bash
cd /home/mdy/homelab
(umask 077; cp -n compose/ml-platform/.env.example compose/ml-platform/.env)
```

設定を記入したら `./scripts/start.sh` で起動し、`./scripts/smoke-test.sh` で検証用の run と artifact を保存します。

## 拡張からVMへの反映まで

### 1. 作業用のリポジトリで変更する

作業を始める前に、リポジトリのルートで `main` を最新にします。

```bash
git switch main
git pull --ff-only origin main
```

既存サービスの設定は、そのサービスの Compose ディレクトリで編集します。独立したサービスを追加するときは `compose/<サービス名>/compose.yml` を作り、次のファイルにも変更を反映します。

| 対象 | 変更内容 |
| --- | --- |
| [起動処理](../scripts/common.sh)・[起動コマンド](../scripts/start.sh) | 新しい Compose プロジェクトを定義し、設定の検査と起動の対象に加える |
| [稼働確認](../scripts/healthcheck.sh)・[ネットワーク検査](../scripts/check-container-network.py) | サービスの応答を確認し、想定する公開ポートと接続先を登録する |
| [ホストの準備](../scripts/provision-host.sh)・[バックアップ](../scripts/backup.sh) | 永続データを持つサービスの保存先、所有者、バックアップ・復元方法を追加する |
| [README](../README.md) | 普段使うサービスの名前と接続先を載せる。内部構成は各サービスの README に書く |

変更した Compose ディレクトリで `docker compose config --quiet` を実行します。必要な環境変数は手元で設定し、Git には変数名を記した `.env.example` を含めます。実際の認証情報は各ホストの `.env` で管理します。

### 2. main にプッシュする

リポジトリのルートで `git status --short` を確認し、今回変更したファイルを `git add` で指定します。新しく作ったファイルも含めます。

```bash
git diff --cached
git commit -m "変更内容を記入"
git push origin main
```

### 3. ubuntu-infra に反映する

VM に SSH で入り、更新前の状態をバックアップしてから設定を取り込みます。`backup.sh` の実行中はサービスが一時停止します。

```bash
cd /home/mdy/homelab
git switch main && ./scripts/backup.sh && git pull --ff-only origin main
```

変更で追加した環境変数を VM の `.env` に記入し、新しいデータディレクトリを指定の所有者・権限で用意します。その後、次を実行します。

```bash
./scripts/start.sh
```

`start.sh` は登録済みの Compose プロジェクトを起動し、稼働確認まで実行します。追加したサービスは README の接続先から開いて動作を確認します。MLflow の保存処理を変更したときは `./scripts/smoke-test.sh` で run と artifact の読み書きも確認します。

## 日常の確認

`./scripts/healthcheck.sh` で各サービスの稼働状態と公開ポートを確認します。CPU とメモリの使用量は `docker stats --no-stream`、ディスクの空き容量は `df -h / /srv/homelab` で確認できます。

個別の停止やログの表示には各サービスの Compose ディレクトリを使います。手動で停止したサービスは VM を再起動しても停止したままです。`./scripts/start.sh` で再開します。[MLflow の操作](../compose/ml-platform/README.md)・[Uptime Kuma の操作](../compose/monitoring/README.md)

## バックアップ

`./scripts/backup.sh` は MLflow、SeaweedFS、Uptime Kuma を一時停止します。書き込みが止まった状態で PostgreSQL のダンプ、SeaweedFS と Kuma のデータ、設定一式を保存してからサービスを再開します。

初期保存先の `/srv/homelab/backups` は実データと同じ SSD 上にあります。別のディスクに保存するには、先にマウント先と空き容量を確認し、保存先を指定します。

```bash
BACKUP_DIR=/mnt/backup/homelab ./scripts/backup.sh
```

出力されたディレクトリで `test -f COMPLETE && sha256sum -c SHA256SUMS` を実行します。設定のアーカイブには認証情報を含む `.env` が入ります。所有者だけが読める権限を保ち、VM の外へコピーするときは暗号化します。定期実行と古い世代の削除は手動で管理します。

## バックアップから復元する

復元先の VM に同じ設定とバージョンの Docker イメージを用意します。MLflow のイメージは保存した設定から再ビルドします。

1. バックアップのチェックサムを確認し、設定のアーカイブを展開します。`.env` の権限は 0600 にします。
2. 両方の Compose プロジェクトを停止します。既存のデータディレクトリを別名で退避してから、元の場所に空のディレクトリを作ります。
3. `tar -tzf` でアーカイブの中身を確認します。管理者権限で `seaweedfs.tar.gz` を `/srv/homelab/seaweedfs/data` に、`uptime-kuma.tar.gz` を `/srv/homelab/uptime-kuma/data` に展開します。所有者は UID 1000 とし、所有者だけがアクセスできる権限を保ちます。
4. PostgreSQL 用に空の `/srv/homelab/postgres/data/18/docker` を UID 999、権限 0700 で用意します。`.env` には元と同じデータベース名とユーザー名を設定します。
5. リポジトリのルートで PostgreSQL を起動し、正常になったらダンプを読み込みます。`/path/to/snapshot` はバックアップのディレクトリに置き換えます。

```bash
docker compose -f compose/ml-platform/compose.yml up -d --wait postgres
docker compose -f compose/ml-platform/compose.yml exec -T postgres sh -c \
  'pg_restore --exit-on-error --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < /path/to/snapshot/postgres.dump
```

復元後は `./scripts/start.sh` を実行します。`./scripts/smoke-test.sh --verify <保存済みRUN_ID>` で実験記録とファイルを照合し、Kuma の画面で監視設定を確認します。独立したストレージからの完全な復元は、[構築時の検証](validation.md)では未実施です。

## 再起動後の確認

再起動前に `./scripts/smoke-test.sh` で検証用の run を作り、ID を控えます。VM の再起動で SSH が切れるので、接続し直してから次を実行します。

```bash
./scripts/wait-healthy.sh
./scripts/smoke-test.sh --verify <再起動前RUN_ID>
```

自動復旧を確かめる間は `start.sh` を使わず、コンテナが自力で起動するのを待ちます。Kuma の監視設定も確認します。構築時に使った [verify-restart-and-reboot.sh](../scripts/verify-restart-and-reboot.sh) は、記録済みの `.runtime/restart-baseline.json` と照合し、Docker の再起動試験に成功すると VM を再起動します。

## バージョンと認証情報の更新

更新前に独立したストレージへバックアップを取り、リリースノートで互換性を確認します。Compose 設定ではタグとダイジェストを一緒に更新します。MLflow の追加パッケージを変えるときは PyPI のハッシュと照合します。

```bash
docker compose -f compose/ml-platform/compose.yml pull postgres seaweedfs
docker compose -f compose/monitoring/compose.yml pull
./scripts/start.sh
./scripts/smoke-test.sh
```

PostgreSQL のメジャーバージョン更新にはデータの移行が必要です。MLflow や Kuma の更新でデータベースの構造を変更した後に元へ戻すには、更新前のバックアップを使います。

PostgreSQL のパスワードはデータベース内で変更し、接続に使う `.env` を更新して MLflow を再作成します。SeaweedFS の鍵は使用中のバージョンの手順に従って更新し、古い鍵でアクセスできないことを確認します。認証情報は Git、ログ、シェルの履歴に残さず管理します。
