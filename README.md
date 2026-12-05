# ubuntu-infra 自宅サーバー

自宅 LAN の Ubuntu VM で機械学習の実験を記録しています。MLflow がパラメータや指標を PostgreSQL に、モデルなどの artifact を SeaweedFS に保存します。実験を行う端末では、接続先に `MLFLOW_TRACKING_URI=http://192.168.0.8:5000` を指定します。

| サービス | 接続先 | 用途 |
| --- | --- | --- |
| MLflow | <http://192.168.0.8:5000> | 実験結果の閲覧、run と artifact の読み書き |
| Uptime Kuma | <http://192.168.0.8:3001> | 稼働監視。初回はここで管理者を登録 |
| SeaweedFS | `http://192.168.0.8:8333` | S3 API に直接接続する場合に使用。署名が必要 |
| PostgreSQL | `postgres:5432` | MLflow が使う内部データベース |

## 起動と確認

初めて構築する場合は、先に[初期構築の手順](docs/operations.md#初期構築)で Docker と認証情報を用意してください。構築済みの VM では、リポジトリのルートで次のコマンドを使います。

```bash
./scripts/start.sh        # MLflow と監視を起動
./scripts/healthcheck.sh  # 状態、接続先、公開ポートを確認
./scripts/smoke-test.sh   # 検証用の run を作り、artifact の読み書きを確認
```

ログの確認や個別の停止は [MLflow](compose/ml-platform/README.md) と [Uptime Kuma](compose/monitoring/README.md) の手順を参照してください。

## 設定を変える場所

| 変更したいもの | ファイル |
| --- | --- |
| MLflow・PostgreSQL・SeaweedFS のイメージ、ポート、メモリ、保存先 | [ML 基盤の Compose 設定](compose/ml-platform/compose.yml) |
| MLflow に許可するホスト名とオリジン、評価ワーカー数 | [MLflow の実行設定](compose/ml-platform/mlflow.env) |
| DB・S3 の認証情報、artifact のバケット名 | `compose/ml-platform/.env`（[設定例](compose/ml-platform/.env.example)、Git 管理外） |
| Uptime Kuma のイメージ、ポート、保存先 | [監視の Compose 設定](compose/monitoring/compose.yml) |
| Docker が LAN アドレスを待つ起動条件 | [systemd の設定](systemd/docker.service.d/20-homelab-lan-ip.conf) |

実データは VM の `/srv/homelab/` 以下にあります。バックアップの初期保存先も同じ SSD 上の `/srv/homelab/backups` です。ディスク故障に備えるには、認証情報を含むバックアップを暗号化し、独立したストレージに保管してください。

## 運用資料

- [運用手順](docs/operations.md) — バックアップと復元、更新、再起動、障害時の確認
- [スクリプト一覧](scripts/README.md) — 各コマンドの用途と必要な権限
- [構成と採用バージョン](docs/architecture.md)・[ネットワーク構成](docs/networking.md)
- [検証記録](docs/validation.md) — VM 再起動後のデータ照合、過去の障害と対策
