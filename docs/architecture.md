# サーバーの構成

MLflow は実験の記録を PostgreSQL に、モデルなどのファイルを SeaweedFS に保存します。Uptime Kuma は独立した Compose プロジェクトで動かし、LAN に公開したサービスを HTTP で監視します。

```mermaid
flowchart LR
    LAN[LAN clients] -->|192.168.0.8:5000 HTTP| ML[MLflow]
    LAN -->|192.168.0.8:8333 signed S3| SW[SeaweedFS weed mini]
    LAN -->|192.168.0.8:3001 HTTP| UK[Uptime Kuma]
    ML -->|postgres:5432 metadata| PG[PostgreSQL]
    ML -->|seaweedfs:8333 artifacts| SW
    PG --> PD[/srv/homelab/postgres/data]
    SW --> SD[/srv/homelab/seaweedfs/data]
    UK --> KD[/srv/homelab/uptime-kuma/data]
```

コンテナ間の接続には Docker のサービス名を使います。データベース用ネットワークには MLflow と PostgreSQL だけが接続します。ファイル転送用ネットワークには MLflow と SeaweedFS が接続します。サブネットは Docker が割り当てます。

## イメージと依存パッケージ

2026年10月3日の構築時に、各バージョンが正式リリースで、Linux amd64 用イメージがあることを確認しました。タグとダイジェストは Compose 設定と Dockerfile に記録しています。

| サービス | イメージ | 公式情報 |
| --- | --- | --- |
| PostgreSQL | `postgres:18.6-bookworm` | [versioning](https://www.postgresql.org/support/versioning/)、[公式Docker image](https://hub.docker.com/_/postgres) |
| SeaweedFS | `chrislusf/seaweedfs:4.48` | [4.48 release](https://github.com/seaweedfs/seaweedfs/releases/tag/4.48)、[公式README](https://github.com/seaweedfs/seaweedfs) |
| MLflow のベース | `ghcr.io/mlflow/mlflow:v3.16.1` | [3.16.1 release](https://github.com/mlflow/mlflow/releases/tag/v3.16.1)、[公式image](https://mlflow.org/docs/2.22.0/docker) |
| Uptime Kuma | `louislam/uptime-kuma:2.5.5` | [2.5.5 release](https://github.com/louislam/uptime-kuma/releases/tag/2.5.5)、[install](https://github.com/louislam/uptime-kuma/wiki/%F0%9F%94%A7-How-to-Install) |

MLflow 用のイメージは `homelab/mlflow:3.16.1-r4` です。追加する PostgreSQL ドライバーと S3 クライアントのバージョン、依存パッケージ、配布ファイルのハッシュを [requirements.lock](../compose/ml-platform/requirements.lock) に記録しています。ビルド時に `pip check` で依存関係を確認します。

## ファイルの保存経路

実験用のコードは MLflow にファイルを送ります。MLflow は `MLFLOW_S3_ENDPOINT_URL` で指定した SeaweedFS に転送します。大きなファイルもこの経路を通るので、クライアントには S3 の鍵が要りません。[MLflow の保存先設定](https://mlflow.org/docs/latest/self-hosting/architecture/artifact-store/)

SeaweedFS は `weed mini` で起動します。S3 の鍵を環境変数から読み、`S3_BUCKET` で指定したバケットを作ります。ファイル本体と管理情報はどちらもコンテナの `/data` に保存します。[SeaweedFS の mini 構成](https://github.com/seaweedfs/seaweedfs/wiki/Quick-Start-with-weed-mini)

Start Demo でサーバー内部の SDK がファイルを扱うときは、[専用プラグイン](../compose/ml-platform/artifact-proxy/homelab_artifact_proxy.py) が MLflow の URI を S3 の保存先に変換します。対象は同じサーバーの保存先だけです。HTTP クライアントは MLflow 標準の転送処理を使います。イメージのビルド時に両方の経路を含む6件の回帰テストを実行します。

## 再起動時の動作

1. systemd が Docker を起動する前に `192.168.0.8` を待ちます。120秒でアドレスが付かなければ、その起動は失敗し、systemd が再試行します。
2. Docker は `unless-stopped` の設定に従い、停止操作をしていないコンテナを起動します。
3. MLflow は起動のたびに PostgreSQL に接続し、S3 のバケットを読み取れることを確かめてから HTTP リクエストの受付を始めます。

稼働確認の失敗はコンテナの状態に記録されます。それだけで Docker がコンテナを再起動することはありません。

## VM の容量とコンテナの上限

VM は 4 vCPU、メモリ約 5.2 GiB、ディスク 128 GB です。次の値は各コンテナが使える上限です。

| サービス | CPU | メモリ |
| --- | ---: | ---: |
| PostgreSQL | 1 | 768 MiB |
| SeaweedFS | 1 | 768 MiB |
| MLflow | 1.5 | 1024 MiB |
| Uptime Kuma | 0.5 | 384 MiB |

MLflow は HTTP ワーカーを1つ使います。標準の GenAI ジョブを動かすとメモリ使用量が 1 GiB に達し、スワップが発生したため、非同期ジョブを無効にしました。Start Demo の評価は並列数を2に抑えています。評価中にモジュールの読み込みが止まったため、テレメトリーも無効にしました。[検証時の記録](validation.md)

PostgreSQL は UID 999、ほかのコンテナは UID 1000 で実行します。全コンテナで Linux の追加権限を外し、権限昇格を禁止しています。ログは各コンテナにつき最大 10 MB を3ファイルまで保存します。すべて同じ VM と SSD 上で動くため、ディスク故障に備えたバックアップは別のストレージに保管します。
