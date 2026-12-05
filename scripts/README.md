# 運用スクリプト

コマンド例はリポジトリのルートで実行します。日常の操作には `mdy` ユーザーの docker グループ権限を使います。

| 操作 | コマンド | 実行するとどうなるか |
| --- | --- | --- |
| 起動 | `./scripts/start.sh` | MLflow をビルドして両方の Compose プロジェクトを起動し、稼働状態を確認する |
| 稼働確認 | `./scripts/healthcheck.sh` | VM から各サービスに接続し、HTTP 応答、公開ポート、コンテナの権限を調べる |
| 保存の確認 | `./scripts/smoke-test.sh` | 検証用の run とファイルを作り、SQL と S3 に保存した内容を照合する |
| 既存データの確認 | `./scripts/smoke-test.sh --verify <RUN_ID>` | 指定した run の記録とファイルを照合する |
| 自動復旧の確認 | `./scripts/wait-healthy.sh` | 起動操作をせず、サービスが正常に戻るのを待つ |
| バックアップ | `./scripts/backup.sh` | サービスを一時停止してデータと設定を保存し、再開する |

保存の検証に使った run ID は画面と `.runtime/last-smoke.json` に出力します。バックアップ先の指定と復元方法は[運用手順](../docs/operations.md)にまとめています。

## ホストの構築と再起動

- [provision-host.sh](provision-host.sh) は Docker の導入、グループ設定、保存先の作成を行います。初期構築時に sudo で実行します。
- [install-boot-readiness.sh](install-boot-readiness.sh) は [wait-lan-ip.sh](wait-lan-ip.sh) と systemd の設定を sudo で導入します。Docker は起動時に LAN アドレスを最大120秒待ちます。
- [verify-restart-and-reboot.sh](verify-restart-and-reboot.sh) は Docker を再起動して既存の run を照合し、成功すると **VM を再起動します**。実行には sudo と事前に記録した `.runtime/restart-baseline.json` が必要です。

## スクリプトを変更するとき

Compose の呼び出しと起動処理は [common.sh](common.sh) にあります。[check-container-network.py](check-container-network.py) は稼働確認でポートとネットワークを照合します。[smoke-test.py](smoke-test.py) は保存を検証する本体で、`smoke-test.sh` が MLflow コンテナ内で実行します。
