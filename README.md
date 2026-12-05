# ubuntu-infra 自宅サーバー

| サービス | 用途 | 接続先 |
| --- | --- | --- |
| MLflow | 機械学習の実験記録 | <http://192.168.0.8:5000> |
| Uptime Kuma | 稼働監視 | <http://192.168.0.8:3001> |

実験を記録する端末で、MLflow の接続先を指定します。

```bash
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
```

## VM でサービスを起動する

```bash
./scripts/start.sh
./scripts/healthcheck.sh
```

## 設定と運用

- [MLflow の設定](compose/ml-platform/README.md)
- [Uptime Kuma の設定](compose/monitoring/README.md)
- [サービスを追加して VM に反映する手順](docs/operations.md#拡張からvmへの反映まで)
- [初期構築・バックアップ・復元](docs/operations.md)
