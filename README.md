# ubuntu-infra 自宅サーバー

| サービス | 用途 | 接続先 |
| --- | --- | --- |
| MLflow | 機械学習の実験記録 | <http://192.168.0.8:5000> |
| Uptime Kuma | 稼働監視 | <http://192.168.0.8:3001> |

実験を実行する端末では、MLflow の接続先を設定します。

```bash
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
```

## サーバーの起動と確認

```bash
./scripts/start.sh
./scripts/healthcheck.sh
```

[MLflow の設定](compose/ml-platform/README.md) · [Uptime Kuma の設定](compose/monitoring/README.md) · [拡張からVMへの反映まで](docs/operations.md#拡張からvmへの反映まで) · [運用手順](docs/operations.md)
