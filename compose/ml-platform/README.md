# MLflow の設定

実験を記録する端末では、接続先に `http://192.168.0.8:5000` を指定します。パラメータや指標は PostgreSQL に、モデルやファイル（artifact）は SeaweedFS に保存します。どちらも MLflow が読み書きするので、実験用のコードには保存先の認証情報が要りません。

## チームで実験ファイルを共有する

学習端末から共有フォルダに保存した評価結果やモデルは、ほかのメンバーが run ID とファイル名で取得できます。[Python と CLI の使い方・Google アカウントの設定](../../docs/google-drive-artifacts.md)

## 設定ファイル

| 変えたいもの | 編集するファイル |
| --- | --- |
| 接続を許可するホスト名、ブラウザーからの接続を許可するオリジン、評価の並列数 | [mlflow.env](mlflow.env) |
| バージョン、公開ポート、メモリの上限、データの保存先 | [compose.yml](compose.yml) |
| データベース名と認証情報、S3 の鍵とバケット名 | このディレクトリの `.env`。項目は [.env.example](.env.example) を参照 |
| イメージのビルド手順と追加する Python パッケージ | [Dockerfile](Dockerfile) と [requirements.lock](requirements.lock) |

`.env` は所有者だけが読める権限（0600）で VM に置きます。現在のバケット名は `mlflow-artifacts` です。MLflow は自宅 LAN 向けの HTTP サービスで、ユーザー認証と TLS は設定していません。

## 設定を反映する

```bash
cd /home/mdy/homelab/compose/ml-platform
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 420
```

起動状態は `docker compose ps`、MLflow のログは `docker compose logs --tail=100 -f mlflow` で確認できます。この構成をまとめて停止するコマンドは `docker compose stop` です。

## 実験を記録する例

```python
import mlflow

mlflow.set_tracking_uri("http://192.168.0.8:5000")
mlflow.set_experiment("my-experiment")
with mlflow.start_run():
    mlflow.log_param("learning_rate", 0.01)
    mlflow.log_metric("accuracy", 0.95)
    mlflow.log_text("hello", "hello.txt")
```

[サーバーの構成と設定の理由](../../docs/architecture.md) · [検証記録](../../docs/validation.md)
