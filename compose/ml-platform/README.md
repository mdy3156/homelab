# MLflow の設定

実験を記録する端末では、接続先に `http://192.168.0.8:5000` を指定します。パラメータや指標は PostgreSQL に、モデルやファイル（artifact）は SeaweedFS に保存します。どちらも MLflow が読み書きするので、実験用のコードには保存先の認証情報が要りません。

## 重みを Google Drive に保存する

学習端末から共有フォルダにチェックポイントを送り、既存の run にファイルの参照を記録できます。アップロードには書き込みが完了したファイルを使います。

### 各端末での初回設定

1. 学習端末に rclone（1.70.3 でコマンドを確認）を用意します。Python 環境に MLflow がないときは `python -m pip install mlflow-skinny==3.16.1` でクライアントを入れます。
2. Drive で重み用のフォルダを共有し、アップロードするアカウントに編集権限を付けます。
3. 学習端末で `rclone config` を実行し、名前が `gdrive`、種類が `drive` の接続先を作ります。既存の共有フォルダを使うため、スコープは `drive` を選びます。ブラウザーで手順2のアカウントを認証します。このスコープは、そのアカウントがアクセスできるほかのファイルの読み書きも許可します。[rclone の Google Drive 設定](https://rclone.org/drive/)

### 実験ごとのアップロード

リポジトリのルートで次を実行します。フォルダ ID は Drive のフォルダ URL の `/folders/` に続く文字列です。run ID は MLflow の実験画面で確認できます。

```bash
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
export WEIGHTS_DRIVE_FOLDER_ID='共有フォルダのID'
python scripts/upload_weights.py '対象のrun ID' checkpoints/best.safetensors
```

Drive の保存先は `共有フォルダ/run ID/SHA-256/ファイル名` です。アップロード後にサイズと SHA-256 を照合し、run の **Tags** に `weights.drive.<ファイルID>` を記録します。タグの JSON には閲覧用 URL、ファイル ID、元の名前、バイト数、SHA-256 が入ります。URL を開くときは共有フォルダの閲覧権限があるアカウントを使います。

同じファイル名でも内容が変われば別の重みとして残ります。Drive への保存後にタグの記録が途切れたときは、同じファイルと run ID で再実行できます。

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
