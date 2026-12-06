# チームで実験ファイルを保存・取得する

共有に使うのは **MLflow の run ID とファイル名**です。モデル、評価結果、画像などを Google Drive に保存し、チームのメンバーが自分の端末で取得できます。各自の端末から MLflow に接続できることと、各自の Google アカウントに Drive の権限があることが前提です。保存には編集権限、取得には閲覧・ダウンロード権限が必要です。

## 学習環境へのインストール

Python 3.10 以降の学習環境で次を実行します。MLflow クライアントも一緒に入ります。rclone は各端末で別途設定します。

```bash
python -m pip install 'git+https://github.com/mdy3156/homelab.git@main'
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
```

チームで同じ版を使うには、`@main` を Git のコミット ID に置き換えます。保存する端末では共有フォルダの ID を `ARTIFACT_DRIVE_FOLDER_ID` に設定します。取得するときは run に記録した Drive のファイル ID を使います。

旧版から更新する人は、共有フォルダの ID を新しい環境変数 `ARTIFACT_DRIVE_FOLDER_ID` に設定し、学習コードの import と関数名を以下の例に合わせます。既存の run タグは新しいクライアントで読み取れるので、ファイルの再登録は不要です。

## Python で使う

```python
from homelab_artifacts import save_artifact, fetch_artifact

# 学習した端末で、既存の run に登録する
reference = save_artifact(run_id, "results/metrics.json")

# 使う人の端末で、共有された run ID とファイル名を指定する
path = fetch_artifact(run_id, "metrics.json", into="downloads")
```

`save_artifact` の戻り値は Drive の URL とファイル ID などを含む辞書、`fetch_artifact` の戻り値は取得したファイルの `pathlib.Path` です。ローカルの保存先は自動で作成します。転送が完了してサイズが一致したファイルだけを指定の名前で保存します。公開には同じファイルシステム内のハードリンクを使います。保存先に同名ファイルがあれば上書きせず終了します。

## CLI で使う

```bash
homelab-artifacts save "$RUN_ID" results/metrics.json
homelab-artifacts fetch "$RUN_ID" metrics.json --into downloads
```

`RUN_ID` は MLflow の実験画面にある run ID です。旧形式のタグも読み取れます。同じ run に同名の古い参照が複数あるときは、取得時に `--file-id`（Python では `file_id=`）で選びます。リポジトリからは `python scripts/upload_artifact.py` でも保存できます。

## 初回の準備

以下は学習端末 `ubuntu-dev` に SSH で接続する例です。手元の PC 自体で学習する人は、その PC で rclone を設定します。

1. 手元のブラウザーでファイルの保存先にする Drive フォルダを開きます。保存するメンバーには編集権限、取得するメンバーにはダウンロード可能な閲覧権限を付け、URL の `/folders/` に続くフォルダ ID を控えます。
2. 手元の PC で次を実行し、この SSH 接続を認証が終わるまで開いておきます。普段 SSH に `-i` で鍵を指定している場合は、同じ鍵を使います。

   ```bash
   ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:53682:127.0.0.1:53682 mdy@192.168.0.13
   ```

3. 学習端末で `rclone version` を確認します。以下は rclone 1.70.3 と Linux amd64 を前提にしています。初回は次のコマンドで、検証に使った版を自分のホームディレクトリに用意できます。

   ```bash
   (
     set -eu
     cd "$(mktemp -d)"
     base=https://downloads.rclone.org/v1.70.3
     archive=rclone-v1.70.3-linux-amd64.zip
     curl -fSLO "$base/$archive"
     curl -fSLO "$base/SHA256SUMS"
     grep -F "$archive" SHA256SUMS | sha256sum -c -
     unzip -q "$archive"
     install -Dm755 rclone-v1.70.3-linux-amd64/rclone "$HOME/.local/bin/rclone"
   )
   export PATH="$HOME/.local/bin:$PATH"
   rclone version
   ```

## Google アカウントで認証する

学習端末で `rclone config` を実行し、次の順に入力します。設定は SSH でログインしたユーザーに保存されるので、sudo は使いません。

| 質問 | 入力 |
| --- | --- |
| 新しい接続先 | `n` を選び、名前に `gdrive` を入力 |
| Storage | `drive`（Google Drive） |
| client_id / client_secret | 自分の OAuth クライアントを使わなければ、どちらも Enter |
| scope | 保存する人は `drive`、取得だけの人は `drive.readonly` |
| service_account_file / advanced config | ファイルは空欄、詳細設定は `n` |
| ブラウザーで自動認証するか | `y` |

SSH の画面に表示された **`http://127.0.0.1:53682/auth?state=...` の URL 全体**を、手元の PC のブラウザーで開きます。共有フォルダの権限を持つ自分のアカウントを選び、Google の許可画面でアクセス範囲を確認します。`drive` スコープは、そのアカウントがアクセスできる他のファイルにも適用されます。

ブラウザーに成功と表示されたら SSH の画面に戻ります。マイドライブの共有フォルダなら Shared Drive の質問には `n`、組織の「共有ドライブ」内なら `y` を選んで該当ドライブを指定します。設定を保存して `q` で終了します。認証トークンは学習端末に置き、チャットや Git には貼り付けません。[SSH トンネルによる認証](https://rclone.org/remote_setup/#configuring-using-ssh-tunnel)・[Drive の権限](https://rclone.org/drive/#scopes)

学習端末で接続先を設定し、共有フォルダを開けることを確認します。空のフォルダでは一覧に何も表示されません。

```bash
export ARTIFACT_DRIVE_FOLDER_ID='控えたフォルダID'
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
rclone lsf "gdrive,root_folder_id=$ARTIFACT_DRIVE_FOLDER_ID:" --max-depth 1
curl -fsS "$MLFLOW_TRACKING_URI/health"
```

## 小さなファイルで試す

次の例では MLflow に検証用の run を作り、小さな JSON ファイルを共有フォルダに保存します。run 名には毎回別の名前を使います。

```bash
work_dir=$(mktemp -d)
printf '%s\n' '{"score": 0.95}' > "$work_dir/metrics.json"
run_id=$(python - <<'PY'
import mlflow
from uuid import uuid4

mlflow.set_experiment("drive-upload-test")
with mlflow.start_run(run_name=f"smoke-{uuid4().hex[:8]}") as run:
    print(run.info.run_id)
PY
)
homelab-artifacts save "$run_id" "$work_dir/metrics.json"
homelab-artifacts fetch "$run_id" metrics.json --into "$work_dir/received"
cmp "$work_dir/metrics.json" "$work_dir/received/metrics.json"
```

MLflow でこの run を開き、**Tags** の `artifacts.drive.<ファイルID>` にある `url` からファイルを開きます。タグの `path` と Drive の保存場所、`size_bytes` と元のファイルサイズが一致することを確認します。

## Drive の保存先とファイル名

Drive の階層には MLflow の **experiment 名 / run 名 / ファイル名** を使います。たとえば experiment を `NameThatLLM`、run を `run0001` として記録した場合、保存先は次のようになります。

```text
NameThatLLM/
└── run0001/
    ├── metrics.json
    ├── confusion-matrix.png
    └── best.safetensors
```

保存するファイルの書き込みが完了してからコマンドを実行します。experiment 名と run 名は run ID から自動で取得します。同じ experiment 内では、実験ごとに異なる run 名を付けてください。

```bash
homelab-artifacts save '既存のrun ID' results/metrics.json
```

同じ場所に同名のファイルがあれば、内容が同じでもコマンドはエラーで終了します。途中経過を複数残すときは、ファイル名に版やステップ番号を含めます。この上書き禁止はアップロードコマンドのルールです。Drive の編集権限は従来どおりです。

アップロード後は Drive のファイル ID とサイズを確認し、MLflow に URL、ファイル ID、相対パス、名前、バイト数を記録します。タグの保存だけが失敗したときは、同じコマンドに `--register-id 表示されたファイルID` を付けると参照だけを登録できます。旧形式で登録したファイルは、既存の run の URL から引き続き開けます。

## 実機での確認結果

旧形式の検証では2026年12月6日、`ubuntu-dev` から上記の共有フォルダに 16 バイトの `weights.bin` を送りました。`ubuntu-infra` の MLflow からタグを読み返し、そのファイル ID で Drive から取得した内容が元の 16 バイトと一致することを確認しました。検証 run は `drive-upload-test` の `ubuntu-dev-drive-smoke-test` です。

階層を変更した後は `drive-upload-test/write-once-5c9a4957/best.bin` で上書き禁止を検証しました。内容を変えて同じ名前で再送するとコマンドはエラーで終了し、最初に記録したファイル ID から元の内容を取得できました。

チーム用クライアントでは、インストールした Python パッケージから `team.bin` を保存し、別プロセスの CLI で取得しました。`cmp` で内容の一致を確認しました。検証 run は `drive-upload-test` の `team-client-8ddf63ef` です。
