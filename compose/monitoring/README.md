# Uptime Kuma の設定

管理画面は <http://192.168.0.8:3001> です。初回はここで管理者アカウントを作ります。

## 監視先を登録する

管理画面で HTTP モニターを追加します。登録例は次のとおりです。

| 監視先 | URL | 正常とする HTTP ステータス |
| --- | --- | --- |
| MLflow | `http://192.168.0.8:5000/health` | 200 |
| SeaweedFS | `http://192.168.0.8:8333/` | 403 |
| Uptime Kuma | `http://192.168.0.8:3001/` | 200 |

SeaweedFS は署名のないリクエストを拒否するので、403 が返れば監視は成功です。認証後の読み書きは [smoke-test.sh](../../scripts/smoke-test.sh) で確認できます。

## サーバーの設定を変える

バージョン、ポート、保存先は [compose.yml](compose.yml) で指定します。管理者アカウントと監視設定は VM の `/srv/homelab/uptime-kuma/data` に保存します。データベースは SQLite、ディレクトリの所有者は `1000:1000`、権限は 0700 です。

```bash
cd /home/mdy/homelab/compose/monitoring
docker compose up -d --wait --wait-timeout 240
```

起動状態は `docker compose ps`、ログは `docker compose logs --tail=100 -f` で確認できます。停止するときは `docker compose stop` を実行します。
