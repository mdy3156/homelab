# Google Drive に重みを保存する

学習端末の `ubuntu-dev`（192.168.0.13）から Google Drive に重みを送り、`ubuntu-infra`（192.168.0.8）の MLflow に参照を記録します。rclone の設定とアップロードは学習端末で行います。Google にログインするときは手元の PC でブラウザーを開きます。

## 初回の準備

1. 手元のブラウザーで重み用の Drive フォルダを開きます。アップロードに使う Google アカウントに編集権限を付け、URL の `/folders/` に続くフォルダ ID を控えます。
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
| scope | `drive`。既存の共有フォルダを読み書きするために使う |
| service_account_file / advanced config | ファイルは空欄、詳細設定は `n` |
| ブラウザーで自動認証するか | `y` |

SSH の画面に表示された **`http://127.0.0.1:53682/auth?state=...` の URL 全体**を、手元の PC のブラウザーで開きます。共有フォルダを編集できるアカウントを選び、Google の許可画面でアクセス範囲を確認します。`drive` スコープは、そのアカウントがアクセスできる他のファイルにも適用されます。

ブラウザーに成功と表示されたら SSH の画面に戻ります。マイドライブの共有フォルダなら Shared Drive の質問には `n`、組織の「共有ドライブ」内なら `y` を選んで該当ドライブを指定します。設定を保存して `q` で終了します。認証トークンは学習端末に置き、チャットや Git には貼り付けません。[SSH トンネルによる認証](https://rclone.org/remote_setup/#configuring-using-ssh-tunnel)・[Drive の権限](https://rclone.org/drive/#scopes)

学習端末で接続先を設定し、共有フォルダを開けることを確認します。空のフォルダでは一覧に何も表示されません。

```bash
export WEIGHTS_DRIVE_FOLDER_ID='控えたフォルダID'
export MLFLOW_TRACKING_URI=http://192.168.0.8:5000
rclone lsf "gdrive,root_folder_id=$WEIGHTS_DRIVE_FOLDER_ID:" --max-depth 1
curl -fsS "$MLFLOW_TRACKING_URI/health"
```

## 小さなファイルで試す

学習端末のリポジトリを更新し、クライアント用の Python 環境を用意します。`python3 -m venv` には Ubuntu の `python3-venv` パッケージを使います。

```bash
cd /home/mdy/homelab
git pull --ff-only origin main
python3 -m venv "$HOME/.local/share/homelab-weights-venv"
source "$HOME/.local/share/homelab-weights-venv/bin/activate"
python -m pip install 'mlflow-skinny==3.16.1'
```

次の例では MLflow に検証用の run を作り、16バイトのファイルを共有フォルダに保存します。run 名には毎回別の名前を使います。

```bash
work_dir=$(mktemp -d)
python -c 'import struct, sys; open(sys.argv[1], "wb").write(struct.pack("<4f", 1, 2, 3, 4))' "$work_dir/weights.bin"
run_id=$(python - <<'PY'
import mlflow
from uuid import uuid4

mlflow.set_experiment("drive-upload-test")
with mlflow.start_run(run_name=f"smoke-{uuid4().hex[:8]}") as run:
    print(run.info.run_id)
PY
)
python scripts/upload_weights.py "$run_id" "$work_dir/weights.bin"
```

MLflow でこの run を開き、**Tags** の `weights.drive.<ファイルID>` にある `url` からファイルを開きます。タグの `path` と Drive の保存場所、`size_bytes` と元のファイルサイズが一致することを確認します。

## 学習済みの重みを保存する

Drive の階層には MLflow の **experiment 名 / run 名 / ファイル名** を使います。たとえば experiment を `NameThatLLM`、run を `run0001` として学習した場合、保存先は次のようになります。

```text
NameThatLLM/
└── run0001/
    ├── epoch-003.safetensors
    └── best.safetensors
```

学習端末で書き込みが完了したチェックポイントを指定します。experiment 名と run 名は run ID から自動で取得します。同じ experiment 内では、実験ごとに異なる run 名を付けてください。

```bash
python scripts/upload_weights.py '既存のrun ID' checkpoints/best.safetensors
```

同じ場所に同名のファイルがあれば、内容が同じでもコマンドはエラーで終了します。複数のチェックポイントを残すときは、ファイル名に epoch や step を含めます。この上書き禁止はアップロードコマンドのルールです。Drive の編集権限は従来どおりです。

アップロード後は Drive のファイル ID とサイズを確認し、MLflow に URL、ファイル ID、相対パス、名前、バイト数を記録します。タグの保存だけが失敗したときは、同じコマンドに `--register-id 表示されたファイルID` を付けると参照だけを登録できます。旧形式で登録したファイルは、既存の run の URL から引き続き開けます。

## 実機での確認結果

旧形式の検証では2026年12月6日、`ubuntu-dev` から上記の共有フォルダに 16 バイトの `weights.bin` を送りました。`ubuntu-infra` の MLflow からタグを読み返し、そのファイル ID で Drive から取得した内容が元の 16 バイトと一致することを確認しました。検証 run は `drive-upload-test` の `ubuntu-dev-drive-smoke-test` です。

階層を変更した後は `drive-upload-test/write-once-5c9a4957/best.bin` で上書き禁止を検証しました。内容を変えて同じ名前で再送するとコマンドはエラーで終了し、最初に記録したファイル ID から元の内容を取得できました。
